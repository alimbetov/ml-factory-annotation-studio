"""IA.03 isolated synthetic design probe; not a Desktop decoder or release gate."""
import argparse
import ast
import hashlib
import io
import json
import os
import platform
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

MAGIC = b'\x93NUMPY\x01\x00'
DTYPES = {'|u1': (1, 'B'), '<u2': (2, 'H'), '<i2': (2, 'h')}
MAX_HEADER = 1024
MAX_SIDE = 4096
MAX_BYTES = 64 * 1024 * 1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def bounded_header(raw):
    require(type(raw) is bytes and 10 <= len(raw) <= MAX_BYTES + MAX_HEADER + 10, 'size')
    require(raw[:8] == MAGIC, 'magic/version')
    n = struct.unpack_from('<H', raw, 8)[0]
    require(0 < n <= MAX_HEADER and 10 + n <= len(raw), 'header size')
    h = raw[10:10+n]
    require(h.endswith(b'\n'), 'header terminator')
    try:
        node = ast.parse(h.decode('ascii').strip(), mode='eval').body
        require(isinstance(node, ast.Dict) and len(node.keys) == 3, 'dictionary')
        keys = [ast.literal_eval(k) for k in node.keys]
        require(all(type(k) is str for k in keys) and set(keys) == {'descr', 'fortran_order', 'shape'}, 'keys')
        meta = {k: ast.literal_eval(v) for k, v in zip(keys, node.values)}
    except (SyntaxError, TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError('invalid header') from exc
    d, shape = meta['descr'], meta['shape']
    require(type(d) is str and d in DTYPES, 'dtype')
    require(meta['fortran_order'] is False, 'order')
    require(type(shape) is tuple and len(shape) == 3 and all(type(v) is int for v in shape), 'shape')
    y, x, c = shape
    require(0 < y <= MAX_SIDE and 0 < x <= MAX_SIDE and c == 1, 'bounds')
    size = y * x * c * DTYPES[d][0]
    require(size <= MAX_BYTES and len(raw) == 10 + n + size, 'payload size')
    return d, shape, 10+n


def encode(a):
    out = io.BytesIO()
    np.lib.format.write_array(out, a, version=(1, 0), allow_pickle=False)
    return out.getvalue()


def read(raw):
    d, shape, offset = bounded_header(raw)
    a = np.load(io.BytesIO(raw), allow_pickle=False, max_header_size=MAX_HEADER)
    require(a.dtype.str == d and a.shape == shape and a.flags.c_contiguous, 'decoded identity')
    return a, offset


def crafted(header, payload=b'\x00'):
    h = header.encode('ascii') + b'\n'
    return MAGIC + struct.pack('<H', len(h)) + h + payload


def probe():
    positives = []
    for d, values in [('|u1', [0,1,254,255,16,127]), ('<u2', [0,1,256,4095,32768,65535]), ('<i2', [-32768,-1024,-1,0,1024,32767])]:
        a = np.array(values, dtype=d).reshape(2,3,1)
        raw = encode(a)
        b, offset = read(raw)
        require(np.array_equal(a, b) and encode(a) == raw, 'round trip')
        require(list(struct.unpack('<6' + DTYPES[d][1], raw[offset:])) == values, 'independent oracle')
        positives.append({'dtype': d, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    good = encode(np.zeros((1,1,1), dtype='|u1'))
    base = "{'descr': '|u1', 'fortran_order': False, 'shape': (1,1,1)}"
    negatives = {
        'truncated': good[:-1], 'trailing': good+b'x', 'magic': b'X'+good[1:],
        'version': good[:6]+b'\x02\x00'+good[8:], 'header_bound': MAGIC+struct.pack('<H', 1025)+b'x'*1025,
        'header_truncated': good[:11], 'no_newline': crafted(base)[:-2]+b'xx',
        'object': crafted(base.replace("'|u1'", "'|O'")), 'float': crafted(base.replace("'|u1'", "'<f4'")),
        'big_endian': crafted(base.replace("'|u1'", "'>u2'")), 'structured': crafted(base.replace("'|u1'", "[('x','|u1')]")),
        'fortran': crafted(base.replace('False', 'True')), 'order_integer': crafted(base.replace('False', '0')),
        'oversize': crafted(base.replace('(1,1,1)', '(4097,1,1)')), 'negative': crafted(base.replace('(1,1,1)', '(-1,1,1)')),
        'zero': crafted(base.replace('(1,1,1)', '(0,1,1)')), 'bool': crafted(base.replace('(1,1,1)', '(True,1,1)')),
        'rank': crafted(base.replace('(1,1,1)', '(1,1)')), 'channels': crafted(base.replace('(1,1,1)', '(1,1,3)')),
        'duplicate': crafted(base[:-1]+", 'shape': (1,1,1)}"), 'extra': crafted(base[:-1]+", 'extra': 1}"),
        'missing': crafted("{'descr': '|u1', 'shape': (1,1,1)}"), 'not_literal': crafted(base.replace('(1,1,1)', 'tuple([1,1,1])')),
        'invalid_ascii': MAGIC+struct.pack('<H',2)+b'\xff\n',
    }
    rejected = []
    for name, raw in negatives.items():
        try:
            read(raw)
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError('accepted invalid case: '+name)
    a = np.arange(4096*4096, dtype=np.uint16).astype('<u2', copy=False).reshape(4096,4096,1)
    raw = encode(a)
    b, offset = read(raw)
    require(np.array_equal(a,b), 'large round trip')
    for i in (0,1,65535,65536,4096*4096-1):
        require(struct.unpack_from('<H',raw,offset+2*i)[0] == i % 65536, 'large oracle')
    return {'positive_vectors': positives, 'negative_rejections': rejected,
            'large_plane': {'shape': list(a.shape), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'exact_equal': True}}


STORAGE_SIDES = (512, 1024, 2048, 4096)


def probe_storage():
    """Actual ContentStore candidate, synthetic scalar planes, no runtime admission."""
    from backend.studio.content_store import ContentStore

    cases = []
    with tempfile.TemporaryDirectory(prefix='mlf-native-storage-') as tmp:
        root = Path(tmp).resolve()
        store = ContentStore(root/'objects')
        for d in DTYPES:
            for side in STORAGE_SIDES:
                count = side * side
                a = np.arange(count, dtype='<u2').astype(d).reshape(side, side, 1)
                raw = encode(a)
                descriptor, shape, offset = bounded_header(raw)
                require(descriptor == d and shape == (side, side, 1), 'source identity')
                sha = hashlib.sha256(raw).hexdigest()
                source = root/'source.npy'
                output = root/'restored.npy'
                source.write_bytes(raw)
                with source.open('rb') as stream:
                    digest, size = store.put_stream(stream, expected_sha=sha,
                                                    expected_size=len(raw))
                require((digest, size) == (sha, len(raw)), 'put identity')
                require(store.verify(sha, expected_size=size) == size, 'CAS identity')
                require(store.copy_verified(sha, output, expected_size=size) == size,
                        'copy identity')
                with output.open('rb') as stream:
                    require(hashlib.file_digest(stream, 'sha256').hexdigest() == sha,
                            'independent copied digest')
                restored = output.read_bytes()
                b, restored_offset = read(restored)
                require(restored == raw and restored_offset == offset, 'exact encoded bytes')
                require(b.dtype.str == d and b.shape == shape and np.array_equal(a, b),
                        'native sample identity')
                indices = sorted({0, 1, side-1, side, side+1, count//2, count-1})
                for i in indices:
                    expected = i % (256 if d == '|u1' else 65536)
                    if d == '<i2' and expected >= 32768:
                        expected -= 65536
                    require(struct.unpack_from('<'+DTYPES[d][1], restored,
                                                offset+i*DTYPES[d][0])[0] == expected,
                            'independent native value oracle')
                before = store.path_for(sha).stat()
                with source.open('rb') as stream:
                    require(store.put_stream(stream, expected_sha=sha,
                                             expected_size=size) == (sha, size),
                            'duplicate identity')
                after = store.path_for(sha).stat()
                require((before.st_ino, before.st_mtime_ns) ==
                        (after.st_ino, after.st_mtime_ns), 'duplicate replaced')
                cases.append({'dtype': d, 'shape': list(shape), 'bytes': size,
                              'sha256': sha, 'oracleSamples': len(indices),
                              'exactByteParity': True, 'exactValueParity': True,
                              'duplicatePreserved': True})
                source.unlink()
                output.unlink()
                del a, b, raw, restored
        # Storage is intentionally format-agnostic. A correctly hashed malformed
        # plane must remain rejected by the bounded native parser, not by CAS.
        malformed = encode(np.zeros((1,1,1), dtype='|u1')) + b'x'
        bad_sha, bad_size = store.put_stream(io.BytesIO(malformed))
        invalid = root/'malformed.npy'
        store.copy_verified(bad_sha, invalid, expected_size=bad_size)
        require(invalid.read_bytes() == malformed, 'opaque storage changed bytes')
        try:
            read(invalid.read_bytes())
        except ValueError:
            pass
        else:
            raise AssertionError('malformed plane admitted')
        # Corruption is a separate storage integrity failure. No new destination
        # may be published and an existing bad CAS object must not be overwritten.
        valid = encode(np.zeros((2,2,1), dtype='<u2'))
        sha, size = store.put_stream(io.BytesIO(valid))
        corrupt = bytearray(valid)
        corrupt[-1] ^= 1
        store.path_for(sha).write_bytes(corrupt)
        destination = root/'corrupt-copy.npy'
        for operation in (
            lambda: store.copy_verified(sha, destination, expected_size=size),
            lambda: store.put_stream(io.BytesIO(valid), expected_sha=sha, expected_size=size),
        ):
            try:
                operation()
            except ValueError:
                pass
            else:
                raise AssertionError('corrupt CAS admitted')
        require(not destination.exists(), 'corrupt output published')
        require(store.path_for(sha).read_bytes() == corrupt, 'corrupt object overwritten')
    return {'scope': 'SYNTHETIC_NATIVE_CAS_ONLY', 'cases': cases,
            'negativeRejections': ['malformed_plane_after_exact_copy',
                                   'corrupt_cas_copy', 'corrupt_cas_duplicate']}


def verify_matrix(directory, sha):
    """Require all three exact-SHA artifacts and independent byte equality."""
    reports = [json.loads(p.read_text(encoding='utf-8'))
               for p in sorted(directory.glob('*/native-npy-evidence.json'))]
    require(len(reports) == 3, 'expected three OS artifacts')
    require({r['os'] for r in reports} == {'Linux', 'Darwin', 'Windows'}, 'OS matrix')
    expected = {(d, (side, side, 1)) for d in DTYPES for side in STORAGE_SIDES}
    required_negatives = {'malformed_plane_after_exact_copy',
                          'corrupt_cas_copy', 'corrupt_cas_duplicate'}
    canonical = None
    for report in reports:
        require(report['sha'] == sha and report['target_environment'] is True
                and report['python'].startswith('3.12.') and report['numpy'] == '1.26.4',
                'stale or wrong environment')
        probe_result = report['result']
        require(len(probe_result['positive_vectors']) == 3
                and len(probe_result['negative_rejections']) == 24
                and len(set(probe_result['negative_rejections'])) == 24
                and probe_result['large_plane']['exact_equal'] is True, 'legacy probe incomplete')
        storage = report['storage']
        require(storage['scope'] == 'SYNTHETIC_NATIVE_CAS_ONLY', 'storage scope')
        cases = storage['cases']
        require(len(cases) == len(expected)
                and {(c['dtype'], tuple(c['shape'])) for c in cases} == expected, 'case matrix')
        require(all(c['exactByteParity'] is True and c['exactValueParity'] is True
                    and c['duplicatePreserved'] is True and c['oracleSamples'] == 7
                    and len(c['sha256']) == 64 and all(x in '0123456789abcdef' for x in c['sha256'])
                    and c['bytes'] > c['shape'][0]*c['shape'][1]*DTYPES[c['dtype']][0]
                    and c['bytes'] <= c['shape'][0]*c['shape'][1]*DTYPES[c['dtype']][0]+MAX_HEADER+10
                    for c in cases), 'case evidence')
        require(len(storage['negativeRejections']) == 3
                and set(storage['negativeRejections']) == required_negatives, 'negative coverage')
        signature = {
            'cases': sorted((c['dtype'], tuple(c['shape']), c['bytes'], c['sha256']) for c in cases),
            'legacy': probe_result,
        }
        if canonical is None:
            canonical = signature
        else:
            require(signature == canonical, 'cross-platform native byte mismatch')
    return {'scope': 'SYNTHETIC_NATIVE_CAS_MATRIX_ONLY', 'sha': sha,
            'status': 'PASS', 'platforms': sorted(r['os'] for r in reports),
            'storageCases': len(expected)*3, 'storageNegativeCases': 3*3,
            'crossPlatformByteParity': True,
            'medicalRuntimeAdmission': 'HOLD', 'clinicalUse': False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--exploratory', action='store_true')
    parser.add_argument('--storage-probe', action='store_true')
    parser.add_argument('--verify-matrix', type=Path)
    args = parser.parse_args()
    if args.verify_matrix and (args.exploratory or args.storage_probe):
        parser.error('matrix verification requires exact target environment')
    if not args.exploratory:
        require(sys.version_info[:2] == (3,12) and np.__version__ == '1.26.4', 'target environment')
        sha = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
        require(sha == os.environ.get('GITHUB_SHA'), 'exact checkout SHA')
    else:
        sha = None
    if args.verify_matrix:
        result = verify_matrix(args.verify_matrix, sha)
    else:
        result = {'scope': 'SYNTHETIC_DESIGN_PROBE_ONLY', 'target_environment': not args.exploratory,
                  'sha': sha, 'python': platform.python_version(), 'numpy': np.__version__,
                  'platform': platform.platform(), 'os': platform.system(), 'result': probe()}
        if args.storage_probe:
            result['storage'] = probe_storage()
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True)+'\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
