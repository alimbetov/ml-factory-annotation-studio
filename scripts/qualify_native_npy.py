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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--exploratory', action='store_true')
    args = parser.parse_args()
    if not args.exploratory:
        require(sys.version_info[:2] == (3,12) and np.__version__ == '1.26.4', 'target environment')
        sha = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
        require(sha == os.environ.get('GITHUB_SHA'), 'exact checkout SHA')
    else:
        sha = None
    result = {'scope': 'SYNTHETIC_DESIGN_PROBE_ONLY', 'target_environment': not args.exploratory,
              'sha': sha, 'python': platform.python_version(), 'numpy': np.__version__,
              'platform': platform.platform(), 'result': probe()}
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
