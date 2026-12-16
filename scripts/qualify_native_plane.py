"""TZ.RQ.1/2 isolated contract proof, not runtime or real medical authority."""
import argparse
import copy
from decimal import Decimal, localcontext
import hashlib
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys

import jsonschema
import numpy as np
from scripts.qualify_native_npy import encode, read, require

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
GOLD_SHA = '66a46caeeb85996557bce30103294da9bd443022c86591344a0c67aeb2ff2441'
VALUES = [-32768, -1024, -1, 0, 1024, 32767]
# Fixed source format, decoder policy and stored domain by dtype.
DTYPE_POLICY = {
    '<i2': ('SYNTHETIC_I16_LE', 'synthetic-i16-le', 2, -32768, 32767),
    '|u1': ('SYNTHETIC_U8', 'synthetic-u8', 1, 0, 255),
    '<u2': ('SYNTHETIC_U16_LE', 'synthetic-u16-le', 2, 0, 65535),
}
EXTRA_GOLD = (
    ('u8', '|u1', 'B', [0,1,254,255,16,127],
     '330c11b8f1726f683b681813c1545cd646e37d58d901f4de6f11f6e62660d90c'),
    ('u16-le', '<u2', 'H', [0,1,256,4095,32768,65535],
     '30b8cd9e58ccd96f63b7b26b7441fd5339ada115625aa7a287fc33d700984bd4'),
)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def fail(_):
    raise ValueError('numeric token or constant')


def integer(token):
    require(token != '-0' and len(token) <= 17, 'integer token')
    return int(token)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate key')
        result[key] = value
    return result


def parse(raw, validator):
    # This narrow ASCII-token subset has no escaped strings. Reject them instead
    # of silently normalizing. Bound nesting before invoking the JSON parser.
    require(type(raw) is bytes and 0 < len(raw) <= 16384, 'manifest size')
    require(all(32 <= x <= 126 for x in raw) and b'\\' not in raw, 'ASCII subset')
    depth, quoted = 0, False
    for c in raw:
        if c == 34:
            quoted = not quoted
        elif not quoted:
            if c in (123, 91):
                depth += 1
                require(depth <= 8, 'nesting')
            elif c in (125, 93):
                depth -= 1
                require(depth >= 0, 'nesting')
    require(depth == 0 and not quoted, 'syntax')
    value = json.loads(raw.decode('ascii'), object_pairs_hook=unique,
                       parse_int=integer, parse_float=fail, parse_constant=fail)
    # JSON Schema const 0/1 can otherwise interact with Python bool equality.
    def no_bool(node):
        require(type(node) is not bool, 'boolean forbidden')
        if isinstance(node, dict):
            for child in node.values():
                no_bool(child)
        elif isinstance(node, list):
            for child in node:
                no_bool(child)
    no_bool(value)
    require(validator.is_valid(value), 'schema')
    require(canonical(value) == raw, 'noncanonical bytes')
    return value


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def validate(raw, source, plane, trusted, validator):
    m = parse(raw, validator)
    src, sam, sel = m['source'], m['samples'], m['selection']
    require(src['sha256'] == digest(source) and src['sizeBytes'] == len(source), 'source bytes')
    require(sam['sha256'] == digest(plane) and sam['sizeBytes'] == len(plane), 'plane bytes')
    a, offset = read(plane)
    h, w = sam['height'], sam['width']
    require(a.dtype.str == sam['dtype'] and a.shape == (h, w, 1), 'plane shape/dtype')
    require(sel['parentGrid'] == {'height': h, 'width': w}
            and sel['roi'] == {'x':0, 'y':0, 'height':h, 'width':w}, 'full grid only')
    fmt, decoder, itemsize, lower, upper = DTYPE_POLICY[sam['dtype']]
    require(len(source) == h*w*itemsize and source == plane[offset:], 'synthetic source decode')
    require(src['format'] == fmt and m['decoding']['decoderId'] == decoder
            and m['decoding']['policySha256'] == digest((decoder+'-v1').encode('ascii')),
            'decoder policy')
    g, q = m['geometry'], m['quantitative']
    with localcontext() as ctx:
        ctx.prec = 160
        if g['state'] == 'VERIFIED':
            u, v = (tuple(map(Decimal, g[k])) for k in ('columnVector', 'rowVector'))
            require(dot(cross(u, v), cross(u, v)) > 0, 'degenerate geometry')
        rule = q['validity']
        if rule['kind'] == 'INVALID_STORED_INTERVAL':
            require(lower <= rule['lower'] <= rule['upper'] <= upper, 'validity interval')
        if q['state'] == 'VERIFIED':
            require(rule['kind'] != 'UNKNOWN', 'unknown validity')
            if q['transform'] == 'AFFINE':
                require(Decimal(q['slope']) != 0, 'zero slope')
    # Synthetic independently frozen trust context only, NOT a LIVE signature,
    # identity or privacy implementation. Rehashed metadata cannot authorize.
    for key in ('source','selection','decoding','geometry','quantitative'):
        require(m[key] == trusted[key], 'trusted fixture binding')
    return m, a


def decode_word(word, allocated, stored, high, signed):
    require(type(signed) is bool and allocated in (8,16)
            and 1 <= stored <= allocated and high == stored-1
            and 0 <= word < (1 << allocated), 'bit policy')
    u = word & ((1 << stored)-1)
    return u-(1 << stored) if signed and u >= 1 << (stored-1) else u


def probe():
    schema = json.loads((FIXTURES/'native-plane-synthetic.schema.json').read_text(encoding='utf-8'))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    raw = (FIXTURES/'native-plane-synthetic.golden.json').read_bytes()
    require(digest(raw) == GOLD_SHA, 'pinned golden bytes')
    trusted = json.loads(raw)
    source = struct.pack('<6h', *VALUES)
    plane = encode(np.array(VALUES, dtype='<i2').reshape(2,3,1))
    m, a = validate(raw, source, plane, trusted, validator)
    require(a.ravel().tolist() == VALUES, 'stored sample oracle')
    cases = {}
    def positive(name, changed):
        candidate = canonical(changed)
        validate(candidate, source, plane, changed, validator)
        cases[name] = digest(candidate)
        require(cases[name] != GOLD_SHA, 'identity did not change')
    variant = copy.deepcopy(m)
    variant['source']['sourceId'] = 'source-b'
    positive('same_pixels_other_source', variant)
    variant = copy.deepcopy(m)
    variant['geometry'] = {'state':'UNKNOWN'}
    variant['quantitative'] = {'state':'UNKNOWN','validity':{'kind':'UNKNOWN'}}
    positive('unknown_geometry_quantitative', variant)
    require(canonical(m) == raw, 'display independent plane identity')
    # Explicit external display settings are not part of the manifest.
    for display in ((40,400),(-600,1500)):
        require(digest(canonical(m)) == GOLD_SHA and len(display)==2, 'plane identity')
    negatives = {}
    def reject(name, candidate, src=source, npy=plane):
        try:
            validate(candidate, src, npy, trusted, validator)
        except (ValueError, UnicodeError) as exc:
            negatives[name] = str(exc)
        else:
            raise AssertionError('accepted '+name)
    reject('duplicate_root', b'{"encoding":"NATIVE_PLANE_1",'+raw[1:])
    reject('duplicate_nested', raw.replace(b'"channel":0',b'"channel":0,"channel":0'))
    reject('whitespace', raw+b' ')
    reject('bom', b'\xef\xbb\xbf'+raw)
    reject('nonascii', raw.replace(b'source-a', b'\xc3\xa9'))
    reject('escape', raw.replace(b'source-a', b'source-\\u0061'))
    reject('float', raw.replace(b'"plane":0',b'"plane":0.0'))
    reject('negative_zero', raw.replace(b'"plane":0',b'"plane":-0'))
    reject('bool', raw.replace(b'"channels":1',b'"channels":true'))
    reject('deep', b'['*9+b'0'+b']'*9)
    reject('oversize', b' '*16385)
    reject('source_corrupt', raw, source[:-1]+b'x')
    reject('plane_corrupt', raw, source, plane[:-1]+b'x')
    def mutate(name, path, value=None, delete=False):
        changed = copy.deepcopy(m)
        node = changed
        for key in path[:-1]:
            node = node[key]
        if delete:
            del node[path[-1]]
        else:
            node[path[-1]] = value
        reject(name, canonical(changed))
    for name, path, value in [
        ('unknown_root',['extra'],1), ('unknown_nested',['samples','extra'],1),
        ('null',['geometry'],None), ('wrong_encoding',['encoding'],'OTHER'),
        ('wrong_dtype',['samples','dtype'],'<u2'), ('wrong_shape',['samples','width'],2),
        ('wrong_size',['samples','sizeBytes'],139), ('wrong_digest',['samples','sha256'],'0'*64),
        ('wrong_project',['source','projectId'],'foreign'), ('stale_source',['source','sourceVersion'],2),
        ('prepared_not_admitted',['source','origin'],'PREPARED'), ('wrong_axis',['selection','axes','plane'],1),
        ('bad_roi',['selection','roi','width'],2), ('wrong_policy',['decoding','policySha256'],'0'*64),
        ('changed_geometry',['geometry','origin'],['11','20','30']),
        ('collinear',['geometry','rowVector'],['1','0','0']),
        ('unknown_with_vectors',['geometry','state'],'UNKNOWN'),
        ('wrong_unit',['quantitative','unit'],'HU'), ('zero_slope',['quantitative','slope'],'0'),
        ('decimal_exponent',['quantitative','slope'],'5e-1'),
        ('decimal_trailing_zero',['quantitative','slope'],'0.50'),
        ('decimal_negative_zero',['quantitative','intercept'],'-0'),
        ('invalid_interval',['quantitative','validity','lower'],0),
        ('unknown_validity',['quantitative','validity'],{'kind':'UNKNOWN'}),
    ]:
        mutate(name,path,value)
    mutate('missing_nested',['samples','dtype'],delete=True)
    require(len(negatives)==38, 'negative inventory')
    # Independent expected numbers authored in the specification.
    with localcontext() as ctx:
        ctx.prec=160
        u,v,p = [tuple(map(Decimal,m['geometry'][k])) for k in
                 ('columnVector','rowVector','origin')]
        edge = [p[i]-(u[i]+v[i])/2 for i in range(3)]
        delta = [4*u[i]+3*v[i] for i in range(3)]
        require(edge == list(map(Decimal,['9.75','19','30'])), 'edge oracle')
        require(dot(delta,delta)==40 and dot(cross(u,v),cross(u,v))==1, 'metric oracle')
        require([p[i]+4*u[i]+3*v[i] for i in range(3)]==[12,26,30], 'ROI origin')
        q=m['quantitative']
        valid=[x for x in VALUES if not q['validity']['lower'] <= x <= q['validity']['upper']]
        quantitative=[Decimal(x)*Decimal(q['slope'])+Decimal(q['intercept']) for x in valid]
        require(quantitative==list(map(Decimal,['-16394','-10.5','-10','502','16373.5'])), 'affine oracle')
        require(-1024 not in valid and VALUES[1]==-1024, 'padding oracle')
        rotated=[4*x+3*y for x,y in zip(map(Decimal,['0','0.5','0']),map(Decimal,['-2','0','0']))]
        require(rotated==[-6,2,0] and dot(rotated,rotated)==40, 'rotated oracle')
    bits=[(0x07ff,12,True,2047),(0x0800,12,True,-2048),(0x0fff,12,True,-1),
          (0xf800,12,True,-2048),(0x0fff,12,False,4095),(0xffff,16,True,-1)]
    for word,n,sign,expected in bits:
        require(decode_word(word,16,n,n-1,sign)==expected,'bit oracle')
    for args in [(0,16,12,15,True),(65536,16,16,15,False),(0,16,0,-1,False)]:
        try:
            decode_word(*args)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid bit policy')
    golden_cases = {'i16-le': {'manifestSha256':GOLD_SHA,'nativeSha256':digest(plane),
                                'sourceSha256':digest(source)}}
    expanded_negatives = []
    for tag, dtype, fmt, values, expected_sha in EXTRA_GOLD:
        fixture = (FIXTURES/f'native-plane-synthetic.{tag}.golden.json').read_bytes()
        require(digest(fixture)==expected_sha, 'pinned expanded golden')
        context = json.loads(fixture)
        src = struct.pack('<6'+fmt,*values)
        npy = encode(np.array(values,dtype=dtype).reshape(2,3,1))
        _, arr = validate(fixture,src,npy,context,validator)
        require(arr.ravel().tolist()==values, 'expanded stored values')
        golden_cases[tag]={'manifestSha256':expected_sha,'nativeSha256':digest(npy),
                           'sourceSha256':digest(src)}
        def deny(label, candidate, trust, expected_reason, native=npy, source_bytes=src):
            try:
                validate(canonical(candidate),source_bytes,native,trust,validator)
            except ValueError as exc:
                require(str(exc)==expected_reason, 'wrong rejection layer: '+label)
                expanded_negatives.append(tag+':'+label)
            else:
                raise AssertionError('accepted '+label)
        changed=copy.deepcopy(context)
        changed['source']['format']='SYNTHETIC_I16_LE'
        deny('format_dtype_mismatch',changed,changed,'decoder policy')
        changed=copy.deepcopy(context)
        changed['decoding']['decoderId']='synthetic-i16-le'
        changed['decoding']['policySha256']=digest(b'synthetic-i16-le-v1')
        deny('decoder_dtype_mismatch',changed,changed,'decoder policy')
        changed=copy.deepcopy(context)
        changed['quantitative']['validity']={'kind':'INVALID_STORED_INTERVAL','lower':-1,'upper':0}
        deny('negative_unsigned_padding',changed,changed,'validity interval')
        if dtype=='|u1':
            changed=copy.deepcopy(context)
            changed['quantitative']['validity']={'kind':'INVALID_STORED_INTERVAL','lower':255,'upper':256}
            deny('u8_padding_overflow',changed,changed,'validity interval')
        changed=copy.deepcopy(context)
        changed['geometry']['origin']=['11','20','30']
        deny('rehashed_geometry',changed,context,'trusted fixture binding')
        altered=src[:-1]+bytes([src[-1]^1])
        changed=copy.deepcopy(context)
        changed['source']['sha256']=digest(altered)
        deny('rehashed_source_decode',changed,changed,'synthetic source decode',source_bytes=altered)
    require(len(expanded_negatives)==11, 'expanded negative inventory')
    changed=copy.deepcopy(m)
    changed['quantitative']['validity']={'kind':'INVALID_STORED_INTERVAL','lower':32767,'upper':32768}
    try:
        validate(canonical(changed),source,plane,changed,validator)
    except ValueError as exc:
        require(str(exc)=='validity interval','signed rejection layer')
        expanded_negatives.append('i16-le:padding_overflow')
    else:
        raise AssertionError('signed padding overflow')
    return {'scope':'SYNTHETIC_LOCAL_SCALAR_CONTRACT_ONLY','goldenCases':golden_cases,
            'expandedNegativeRejections':sorted(expanded_negatives),'manifestSha256':GOLD_SHA,
            'nativeSha256':digest(plane),'sourceSha256':digest(source),
            'positiveVariants':cases,'negativeRejections':sorted(negatives),
            'geometryOracles':['edge','lengthSquared','areaSquared','roiOrigin','rotated'],
            'quantitativeOracles':['affine','padding'],'bitPositive':len(bits),'bitNegative':3,
            'medicalRuntimeAdmission':'HOLD','authorityAdmission':'OPEN'}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--exploratory',action='store_true')
    args=parser.parse_args()
    sha=None
    if not args.exploratory:
        require(sys.version_info[:2]==(3,12) and np.__version__=='1.26.4','target environment')
        sha=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
        require(sha==os.environ.get('GITHUB_SHA'),'exact checkout SHA')
    report={'sha':sha,'python':platform.python_version(),'numpy':np.__version__,
            'result':probe(),'status':'PASS'}
    with args.output.open('x',encoding='utf-8') as f:
        f.write(json.dumps(report,sort_keys=True)+'\n')
    print(json.dumps(report,sort_keys=True))


if __name__=='__main__':
    main()
