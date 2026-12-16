# ST.R1–R2-RQ — Inventory evidence and minimal schema admission

Baseline: e0055dbf755af18da220d08c081add34c188a2f3. Status: DESIGN CANDIDATE / SCAN AND MEASUREMENT EVIDENCE OPEN / OWNER APPROVAL OPEN.

This supplements [R1–R2](universal2d-storage-design-r1-r2.md) and [R1.2](universal2d-storage-architecture-r1-r12.md). No runtime changes, new database tables or medical admission.

## RQ.1–RQ.3 evidence collection

Use `python -m scripts.qualify_storage_design --fixture --output storage-design-evidence.json` from exact clean checkout. The isolated workflow scans all committed Python/SQL blobs, identifies candidate line/function references (including tests/scripts), then imports 32 synthetic photos (16 different RGB 512×512 sources, each twice) with the real existing Studio and measures its closed SQLite backup. The scanner's PASS means scan completion only. Broad lexical/AST matching is not semantic completeness: review dynamic SQL, implicit row accesses, package readers, other file types and indirect call chains manually. Report counts, exact SHA, blob IDs, candidates, failures. No source excerpts or operator content. No claim of existing real user DB measurement, video/authority scale, native UAT or CAS savings.

For an explicitly authorized closed standalone SQLite backup copy: `python -m scripts.qualify_storage_design --db-copy /path/to/copy.sqlite3 --output local-storage-evidence.json`. Do not run on active workspace DB or shared authority; obtain a consistent closed backup first. Sidecars rejected; immutable read-only query; integrity/FK check, BLOB count/bytes/max by declared column, size/page/freelist, input byte parity. BLOB totals are logical and contained within DB size. Unknown typed columns and semantic exceptions remain for review. Do not commit local report, workspace paths, database or media.

## RQ.4 minimal schema proposal

Keep existing tables and role-bound hashes, no object registry by default. Candidate columns only:
- assets: canonical_size required; source_size nullable only for absent materialized source, not inferred from source_sha. Explicit native encoding/manifest binding reserved for separately admitted MED transition; no public DDL/enum now.
- video_sources: reuse size_bytes; video_frames: frame_size required.
- semantic_outbox/semantic_mock_receipts: archive_size; preserve archive_sha and manifest_sha independently.
- mock_submissions: archive_sha and archive_size derived from exact stored archive; snapshot_hash is not archive hash. Historical receipt remains unchanged.
- mock_local_images/videos: reuse sha,size.
- mock_dataset_delivery: archive_size, retain exact bounded summary bytes if admitted; if summary migrated, summary_size and existing summary_sha; one complete delivery.
- mock_train_candidates: image_size; retain bounded metadata bytes/digest.
- taxonomy and dataset manifests: retain structured payloads after bounds measured. No silent reserialization.

Physical schema version, table rebuilds, indexes/triggers/FK copy, constraints and mixed legacy mode require owner approval. Existing v7 reads preserved. Source presence must be explicit role semantics (photo source vs derived vs VIDEO_FRAME parent). Proposed required size is positive and checked before read/write; old metadata cannot claim file verified solely by length/hash. Every table entrypoint, not just initialize(), needs qualified version fencing. Migration uses distinct candidate workspace; no old executable mutates it. No zeroblob sentinels.

## RQ.5 scoped authority CAS

Annotator and Reviewer: existing scope-specific workspace/objects. Shared MOCK authority: proposed authority-owned project-scoped objects (safe deterministic key derived from existing project scope); independent authorization on registration, download, claim, review, rework, dataset export. No direct Reviewer read of Annotator private directory, no cross-project dedup, no new authority service. LIVE scoped file-based exchange retained and separately qualified; no new server entities/tenant fields. Existing review and receipt bind exact version/hash.

## RQ.6 native plane

One native canonical object in CAS; independent exact source/plane/manifest digests. Restricted NPY 1.0 proof per IA R0.4, uint8/uint16/int16, HWC scalar, bounds before allocation, no pickle. Geometry, quantitative transform, calibration/validity and source selection in versioned immutable manifest; display/AI cache transient. Privacy before normal store, patient/specimen grouping from authority. No native decoder/runtime/DDL activation; MED/TR/PQ gates remain HOLD. Prepared external plane cannot claim replay of unavailable parent.

## RQ.7 business commit

Object verification is not business commitment. All objects needed for one photo/video/ZIP+summary operation published first, then one metadata transaction under existing workspace/authority concurrency boundary; no network/large streaming inside SQLite write transaction. Reconcile after exit before/after SQL commit using operation identity and complete mandatory reference set. Existing digest journal does not store business operation identity; inspect existing desktop_jobs/intake/outbox IDs and only propose minimal extension if insufficient. Do not deduplicate business rows based on identical bytes. Distinguish committed source/revision, protected orphan and corrupt reference. No automatic GC.

## RQ.8 migration and restore

G0–G5 as R1.2: inventory, verified copy, shadow, owner-approved CAS cutover, separate retirement approval, actual post-retirement seal. Preserve old copy; no silent downgrade after new work. Backup snapshot and object list derived from same transactionally consistent DB; copy all protected objects, exact size/hash and scope, restore to fresh root; legacy backup reader separate. Authority backup not implied by workspace backup. Actual v7 workspace data, dependency closure, migration/restore and three-OS evidence remain open. Quantitative latency/RAM/RTO budgets to agree after baseline, not fabricated.

## Admission status

RQ.1/2 scanner authored, actual CI scan and semantic review OPEN. RQ.3 measurement authored, actual fixture/authorized operator measurements OPEN. RQ.4–7 logical design candidate, not approved DDL. RQ.8 owner and independent approval OPEN. Start ST.R3 only after inventory closure and explicit architecture admission.
