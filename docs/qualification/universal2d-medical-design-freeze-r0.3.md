# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL-DESIGN-FREEZE-FINAL — Encoding Evidence and Admission R0.3
Date: 2026-12-16. Branch: main. Inspected baseline: 899b3736ba790739a36e7ddf8e8401358b38fd2d.
Status: NPY DESIGN PREFERRED / ISOLATED SYNTHETIC PROBE PASS / INDEPENDENT REVIEW OPEN / IMPLEMENTATION HOLD.
Refines [R0.2](universal2d-medical-design-freeze-r0.2.md). Product Direction v1.3, bounded 2D scope, historical contracts, Data Factory priority and Feature Freeze unchanged. No new runtime dependency, code, schema, wire activation or CI waiver.

## DF.F1/F2 — baseline and human evidence
At inspection runtime baseline 90ee5175ef927d58c0ca7a4781aa46d91c2f0d39: 13/14 push workflows successful, Desktop Mock tests 49742165383 in progress; active ONNX assisted 49742165487 completed successfully. Documentation baseline 899b3736ba790739a36e7ddf8e8401358b38fd2d: 2/9 successful (hygiene, SARA), 3 running, 4 queued, zero completed failures. Counts are workflow observations, not all mandatory jobs or final seal; no cross-SHA inheritance. Historical autonomous quality FAIL retained. No physical UAT or actual independent 100-material assisted pilot acceptance supplied/reviewed in this increment; header-only templates do not establish evidence. Required checks/ruleset verification, physical packages/UAT/pilot and owner release acceptance remain open. DF.F1/F2 OPEN.

## DF.F3 — prefer standard NPY, not custom NP1
Existing backend/requirements.txt pins numpy==1.26.4. Prefer a restricted NumPy NPY format 1.0 for first native 2D stored plane proof, subject to target-version/independent review. NP1 retained as historical alternative and oracle vectors; no custom binary codec required if standard format suffices. See https://numpy.org/neps/nep-0001-npy-format.html and https://numpy.org/doc/1.26/reference/generated/numpy.load.html.
Initial proof admits scalar HWC shape (H,W,1), C-contiguous, exact dtype descriptors |u1, <u2, <i2; file version 1.0; no object/structured/float/other dtype, Fortran order, trailing bytes, NPZ/ZIP/pickle, extra/duplicate header keys or nonpositive/out-of-bound dimensions. Scope is synthetic proof only; RGB TIFF and other admitted dtype/codec combinations remain to qualify, not silently dropped from v1.3. Native source byte order preserved in raw source; normalized LE representation only after exact value-preserving decode. Geometry/calibration/validity/quantitative transform/selection belong to strict plane manifest, not implicit NPY header. No public medical format support claimed.
Provisional limits from R0.2: max H/W 4096, decoded plane <=64 MiB, header <=1024 bytes in proof; validate magic/version/length and exact allowlisted descriptor/shape/order before allocating or invoking reader, checked exact file length, bounded parser, reject ambiguous/malformed input. allow_pickle=False always. Strict integer types (not bool); no arbitrary dtype constructor or eval. Bound ZIP/member/package before extraction in future exchange. Producer uses pinned np.lib.format.write_array(...,version=(1,0),allow_pickle=False), normalized C order and explicit little endian. Byte digest covers exact emitted NPY; don't assert writer bytes identical across NumPy versions until measured. Separate native sample/plane manifest identity from encoding-specific digest; original source bytes unchanged. Unknown or changed geometry/selection creates new identity/review; display does not. Freeze exact deterministic manifest serialization/float handling separately. NP1's 19-byte header versus observed NPY 128-byte overhead is insignificant relative to large plane. No custom decoder in Desktop; independent bounded oracle for qualification is not a second product decoder.

## Actual isolated synthetic probe (executed outside repository runtime)
Environment Python 3.13.5, NumPy 2.3.5, Linux x86_64, SQLite 3.46.1; product target Python 3.12 and NumPy 1.26.4 not exercised. No medical sources, no product runtime/DB, no PyTorch, no new dependencies installed. Actual 3/3 exact array round trips, matching dtype/shape, independent stdlib struct sample oracle and repeated byte equality within this environment. Recomputed NP1 hashes match R0.2 all three.
| dtype / shape | values | NPY bytes | NPY SHA-256 |
|---|---|---|---|
| uint8 2x3x1 | 0,1,254,255,16,127 | 134 | ddb818d4fa31e73b884728bc882286109ca58455b20fe6222c103ad8df3ecb5c |
| uint16 2x3x1 | 0,1,256,4095,32768,65535 | 140 | b47d4ab85dd3b75c14138893a7ea449dea5d24005016d12d4955790c16218f92 |
| int16 2x3x1 | -32768,-1024,-1,0,1024,32767 | 140 | c94923975104c028627e9129661141a7b7367869190d17d473509edb2bd7b67e |
14/14 malformed probes rejected by isolated bounded parser: truncated/trailing payload, wrong version, oversized header, object dtype, big-endian canonical descriptor, Fortran layout, oversized shape, negative dimension, bool dimension, unexpected channels, structured dtype, float dtype, bad magic. This does not prove production parser security, nor disallow valid big-endian source file decoding into normalized LE values.
Large plane np.arange(4096*4096,dtype=np.uint16).astype('<u2',copy=False).reshape(4096,4096,1): 33,554,432 sample bytes, 33,554,560 NPY bytes; SHA-256 527c635cae1085e5699f80fdd6ac87b4e08aaf31e9c90f3240173682efafbe7f. Exact equality and five independently checked sample indices PASS. One in-memory write 28.71 ms, parse+load 10.90 ms, entire process peak RSS 210560 KiB (~205.6 MiB); not incremental RSS, not replicated latency, not disk/SQLite/decoder/Qt/AI or production benchmark.
Reproduce positive vector and large plane checks (illustrative minimal reproduction, not the full executed adversarial validator):
```python
import io, struct, hashlib, numpy as np
from numpy.lib import format as fmt
for dtype, code, values in [
    ('|u1','B',[0,1,254,255,16,127]),
    ('<u2','H',[0,1,256,4095,32768,65535]),
    ('<i2','h',[-32768,-1024,-1,0,1024,32767]),
]:
    a=np.array(values,dtype=dtype).reshape(2,3,1)
    f=io.BytesIO()
    fmt.write_array(f,a,version=(1,0),allow_pickle=False)
    raw=f.getvalue()
    assert raw[:8]==b'\x93NUMPY\x01\x00'
    n=struct.unpack_from('<H',raw,8)[0]
    assert list(struct.unpack('<6'+code,raw[10+n:]))==values
    b=np.load(io.BytesIO(raw),allow_pickle=False,max_header_size=1024)
    assert b.dtype==a.dtype and b.shape==a.shape and np.array_equal(a,b)
    print(len(raw),hashlib.sha256(raw).hexdigest())
```
Adversarial oracle design: read 10-byte prefix; bound uint16 header length; ASCII literal dictionary with exactly three distinct keys descr/fortran_order/shape; allowed descriptor, exact False, exact positive integer tuple H/W/1; checked payload byte count and exact total length before load. The executed scratch script used stdlib ast/struct for this oracle; no source file added to product. Repeat under pinned NumPy 1.26.4, all three OS, independent consumer and full negative corpus before TR.R2 admission; formal security review, budget and cross-version identity OPEN.

## DF.F4 — minimal SQLite migration candidate
Prefer R0.2 candidate A: assets retained; existing canonical_blob/canonical_sha byte contract; explicit encoding discriminator and immutable plane manifest for new rows, one native pixel master, derived display transient. No global migration of JPEG/PNG bytes or annotation revisions, no mandatory additional BLOB copies, no new storage service. Candidate workspace version 8 only if necessary, exact columns/constraints not approved. A fresh isolated proof workspace first; upgrade requires transactional version fencing, backup/restore, old supported executable rejection before mutation (initialize guard alone insufficient because connect can bypass), concurrent access exclusion, full reference/retention/restore inventory, failed migration rollback, source and manifest integrity. No unsupported old client opens new native workspace. Do not claim a migration has run. Current limits and resource measurements for new decoding/storage remain provisional; one array probe cannot prove worker memory/disk budgets. Reuse current sqlite_write_budget and free space policy; measure actual decode/temporary/SQLite WAL, check before write, preserve annotations on ingest rejection. Multipage/frame parent reuse must be qualified before such paths, no original volume per slice.

## DF.F5 — versioned medical exchange candidate
Do not assign a public version unilaterally. Draft logical native payload uses restricted NPY plus manifest and existing annotation/taxonomy/task evidence, exact source reference and authority. Explicit supported-version dispatcher rejects unknown versions (no legacy fallback); v2/v3.0/v3.1 unchanged, exact existing two-file dataset contract retained. Strict new schema, entry names/limits, manifest serialization and version number require Data Factory consumer agreement and independent proof. Legacy canonical PNG readers must never receive an NPY payload. No fabricated authority/grouping, no PHI or unsafe pickle. MOCK trainingEligible=false. SEG remains independent exact-grid binary exchange; no fake source refs. New API/DDL not created.

## DF.F6/F7 and TR.R1 admission
DF.F3 preferred design + synthetic evidence, not target runtime or independent acceptance. DF.F4/F5 refined candidates only. DF.F6 independent architecture acceptance OPEN (this is self-review); DF.F7 owner freeze OPEN; MED.R1/TR.R0, physical/pilot evidence and exact mandatory CI OPEN. TR.R1 BLOCKED until baseline and detailed architecture admission. Continue existing Final Seal recovery and explicit owner/independent design review; no more feature expansion or automatic lifting of Feature Freeze. When admitted, TR.R1 preserves historical importer/replay and PNG consumers before native transition, not new TIFF/DICOM activation. LiteMedSAM remains sole medical research candidate; INT8 retired; heavy formats/3D and visual retrieval deferred. No runtime code, test suite, migration, new dependency, live inference or deployment changed by this record.
