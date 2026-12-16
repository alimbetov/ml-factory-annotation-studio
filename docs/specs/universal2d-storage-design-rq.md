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

## PKG.02 — first semantic consumer review slice (RQ.F2)
Reviewed exact source baseline 65c6895dd8324c244a2c3992a3f1ff9d2cbcb875. Existing Storage R1.3 remains normative. The actual historical inventory at 2cc237b: 382 Python/SQL files, 278 candidate files, 2577 candidate lines; photo and photo/video MOCK exchange baseline PASS, semanticClosure OPEN. These counts are not current SHA or closed consumers. This slice records confirmed direct/indirect paths; dispositions are candidates for approval, not permission to edit DDL or switch storage.

| Existing source / symbol (backend/studio/) | Role and invariant | Proposed disposition / required regression |
|---|---|---|
| db.py initialize, connect | schema v7, mandatory canonical BLOB; opens existing database, initializes demo and jobs | RETAIN v7; ADAPT only approved migration with old executable fence before any write; no fake BLOB |
| service.py get_image, import_file, prepare_image, prepare_tiles | source and canonical exact bytes, material identity, derived source may be absent | ADAPT shared role reader/writer after plan; JPEG/PNG original/canonical, no source invented, duplicate material identity |
| service.py import_video | video source blobopen, frames and canonical asset publication; parent video SHA is not frame source bytes | ADAPT operation-set planning; exact original/PTS/frame hashes, canceled/crashed import atomicity |
| service.py segmentation_input, accept_proposal | canonical image bytes plus SHA, proposal ROI replay | ADAPT read boundary; stale image/revision/ROI refusal, exact AI input parity |
| service.py augment_parameterized, _rotation_plan, preview_rotation_sample, augment_rotation_profile, augment_batch | legacy canonical replay/derived outputs | RETAIN admitted behavior; ADAPT read/write only where existing policy permits; no new augmentation admission |
| standardization.py require_original; sara.py context | original/source/canonical/parent replay, exact ROI and approval semantics | ADAPT role resolution; missing parent/tamper denial, SARA approved TRAIN only |
| source_local.py register | local original byte registration, rechecks original at commit | ADAPT scope-bound streaming/reference; exact original, stale source denied |
| source_local_video.py raw_bytes, resolve, register; source_video.py resolve | authority video BLOB and frame mapping, verified frame/canonical replay | ADAPT roles independently; source SHA and frame SHA remain distinct, project isolation |
| mock_catalog.py source_bytes, _check_task_access | team source bytes and assignment authority | ADAPT only scoped authority plan; same SHA cannot bypass access, revoked assignment denied |
| cv2d_source_provenance.py collect_extended; mock_submission.py build; cv2d_submission.py build_from_db | replay source, canonical PNG and exact wire package | RETAIN public schemas; ADAPT byte resolution only; independent archive byte/semantic parity |
| service.py mock_submit | historical snapshot hash vs actual archive bytes; archive blobopen | ADAPT separate archive digest/size candidate, keep legacy idempotency and receipt |
| mock_outbox.py _stage, preview, reopen, _existing, reconcile_receipt, _send | frozen exact archive, retry/COMMIT_UNKNOWN and scoped receipt | ADAPT protected archive role; same retry identity, no mutable package, crash after authority commit |
| mock_review.py _verified, decide, rework | independent authority receipt/archive verification, canonical rework | ADAPT scoped review reader; no direct Annotator private CAS, stale/revoked/tampered decision denied |
| mock_dataset.py _assert_current_approved; mock_dataset_export.py add | approved revision/decision identity and candidate image lineage | ADAPT only approved snapshot roles; train/val/test group locks and independent consumer parity |
| mock_dataset_delivery.py stage, preview, send | exact ZIP + summary and separate digests, frozen delivery/idempotency | ADAPT complete pair atomicity; no incomplete delivery, exact summary bytes |
| export.py video_lineage, collect_snapshot, add; semantic_export.py export_semantic_revision | direct BLOB streaming, canonical images/frames/archives | ADAPT bounded reader; existing package bytes/coordinate and digest parity; no wire change |
| workspace_content.py mirror, publish | source/canonical mirror, per-digest journal, SQLite authoritative | RETAIN until approved ST.R5; not business-operation atomicity |
| retention.py _authoritative_duplicate, report, recover | actual SQLite duplicate prerequisite and protected scratch only | RETAIN legacy policy, BLOCK CAS-primary purge semantics until independent design; no automatic GC |
| storage_inventory.py authority_inventory; service.py backup_workspace | scoped logical BLOB accounting and existing SQLite backup | ADAPT inventory/backup only with complete object set and verified fresh-root restore |

Confirmed first slice: 19 grouped review rows (multiple concrete symbols, not 19 complete consumers). Outstanding: enumerate all indirect GUI/worker/CLI/direct SQL readers and writers, dynamic SQL/implicit row fields, backup/restore implementation, authority schema initializers and actual locks, all six task profiles and dataset candidate storage, video temp staging, failure/cancel paths and test fixtures. Every actual source candidate must get symbol/role/authority/disposition/regression with exact code identity; independent semantic reviewer and owner approval OPEN. No new registry or entity created. RQ.F3 numerical budgets, RQ.F4 version fence and minimal physical schema, RQ.F5 operation set/journal, RQ.F6 actual OS/FS compatibility, RQ.F7 migration/restore remain OPEN. PKG.03 and ST.R5 LOCKED. No claim of real user disk recovery, LIVE integration or physical UAT.
