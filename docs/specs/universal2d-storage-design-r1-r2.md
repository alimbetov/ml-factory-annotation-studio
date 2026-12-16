# MLF-AS-GAZ-STORAGE-ARCHITECTURE — ST.R1–R2 Design Candidate

Date: 2026-12-16. Branch: main.
Inspected HEAD: 2775b14969d920751cf2f0e6414ebe1983345672
Normative requirements: [Storage architecture R1.2](universal2d-storage-architecture-r1-r12.md).
Status: PARTIAL STATIC INVENTORY / DESIGN CANDIDATE / OWNER APPROVAL AND COMPLETE INVENTORY OPEN.
No runtime, database, decoder, wire schema or dependency changes. No implementation admission.

## 1. Findings from exact-SHA source inspection

SQLite v7 is still authoritative for large media and archives. WorkspaceContent.mirror covers assets source/canonical only; journal content_publications is keyed by digest, not by business operation. The source_sha on VIDEO_FRAME is the parent video digest, not an available raw photo. Derived rows also deliberately omit source_blob. Replacing every NULL source_blob with a CAS lookup by source_sha would break lineage semantics.

A shared MOCK authority DB separately stores original images/videos, accepted archives, frozen dataset ZIP/summary and TRAIN candidate images. Moving only Studio assets cannot satisfy storage separation or reviewer recovery. LIVE exchange foundations already stage files in separate scoped directories; these are not SQLite BLOB migration targets, but must be included in the reference/ownership contract. No server implementation implied.

The source review used exact-SHA file retrieval on 35 distinct runtime modules and three existing test/script files in the recorded inspection batches. The repository-wide exhaustive scan, all indirect SQL callers, dynamic SQL, remaining tests/scripts, fixture/migration databases and actual workspace measurements are still OPEN. The initial larger retrieval hit connector call limits; do not label this inventory complete.

## 2. Binary role inventory and candidate mapping

All references below identify tables/columns observed in source, not a live DB row count. Size columns and new encoding/manifest fields are logical candidates subject to ST.R2 approval; no DDL is approved here.

| Scope | Table / role | Current byte/hash fields | CAS Primary proposal |
|---|---|---|---|
| Desktop | assets / photo source | source_blob / source_sha | Exact source object only for materialized source role, existing sha, candidate source_size; nullable for nonlocal/raw-absent lineage |
| Desktop | assets / canonical | canonical_blob NOT NULL / canonical_sha | Required canonical object, candidate canonical_size; legacy PNG bytes unchanged |
| Desktop | video_sources | source_blob NOT NULL / source_sha / size_bytes | One verified video object; reuse existing size_bytes |
| Desktop | video_frames | frame_blob NOT NULL / frame_sha | Exact raw frame object, candidate frame_size; retain asset_id, video_id, decoded_index, metadata_json |
| Desktop | mock_submissions | archive / snapshot_hash | Separate archive digest/size candidate; snapshot_hash is NOT archive SHA; preserve historic receipt semantics |
| Desktop | semantic_outbox | archive / archive_sha / manifest_sha | Frozen exact archive, candidate archive_size; keep operation ID and states |
| Desktop | project_taxonomy_snapshots | payload / sha / size | Retain bounded structured immutable payload in SQLite |
| MOCK authority | team_sources | raw / sha / size | Project-scoped Team Lead originals; retain source/task, assignee, revision and state |
| MOCK authority | mock_local_images | raw / sha / size | Project-scoped verified source object; preserve per-user registration and task identity |
| MOCK authority | mock_local_videos | raw / sha / size | Project-scoped verified video object; preserve mapping and authorization |
| MOCK authority | semantic_mock_receipts | archive / archive_sha / manifest_sha | Exact received archive in authority-owned project scope; receipt remains immutable |
| MOCK authority | mock_dataset_versions | manifest / manifest_sha | Retain bounded structured snapshot manifest; measure size before exception approval |
| MOCK authority | mock_dataset_delivery | archive + summary / archive_sha + summary_sha | ZIP in CAS; exact summary retained as bounded structured exception or CAS if measured requirement; verify both as a single delivery |
| MOCK authority | mock_train_candidates | image / image_sha; metadata / metadata_sha | Candidate image in CAS; structured metadata retained if bounded |
| MOCK authority | authority_taxonomy_versions | payload / sha | Retain bounded taxonomy bytes; no reserialization |
| LIVE foundation | exchange.sqlite3 + scoped files | request_json, state, remote_id, receipt_json | Preserve existing file-based staging/verification until separately agreed integration; no duplicate staging backend |
| All | managed backups/exports, cache, model packs | Existing managed paths, digests, retention | Existing ownership boundaries; no automatic relocation or GC; model weights outside CAS migration |

Logical image/source identities and binary roles must stay separate. No source object may be inferred from a non-null digest alone. A project-scoped authority CAS root is a proposed boundary (derive safe scope key using existing authority identity); no cross-project dedup or access by digest alone. Workspaces for Annotator and Reviewer remain separate. All legacy byte-preservation claims require actual migration evidence.

## 3. Exact-source consumer inventory (initial register)

Line ranges below refer to inspected SHA, not current line numbers after future implementation. R = content read/verify, W = publish/write, M = metadata/reference, A = authority. Multiple listed methods in a module must be migrated together.

| File under backend/studio unless noted | Methods / inspected lines | Impact |
|---|---|---|
| db.py | initialize 85–101,134–149,169–186,228,238–239 | W/M: schema, triggers, demo seed; legacy migration |
| service.py | _asset/_current 109–120; get_image 270–283 | R/M: checked accessor; avoid loading BLOB from generic row |
| service.py | import_file 284–311; import_video 312–390 | W: original+canonical; video+all frames single business commit |
| service.py | prepare_image 523–539; prepare_tiles 554–597 | R/W: exact ROI/tiles |
| service.py | segmentation_input 608–612; accept_proposal 633,645 | R: model input and acceptance binding |
| service.py | augment_parameterized 762–786; _rotation_plan 807; preview_rotation_sample 833; augment_rotation_profile 864–878; augment_batch 910–929 | R/W: geometry, source lineage, legacy operations |
| service.py | mock_submit 1019,1022; backup_workspace | R/W: legacy archive, backup boundary |
| workspace_content.py | _state 22; mirror 52,65; incomplete 78 | W/M: journal/mirror; distinguish object vs operation |
| source_preparation.py | collect 42,54–66 | R: BLOB presence is used as semantic role predicate; replace explicitly, not NULL heuristic |
| source_video.py | resolve 16,27–29 | R: exact original video and frame provenance |
| source_local.py | lookup 21; raw_bytes 32; register 63–85 | R/W/A: original registration |
| source_local_video.py | lookup 26; raw_bytes 37–42; resolve 52; register 74–92 | R/W/A: original video registration |
| team_lead.py | initialize, register, change, rows | R/W/A: managed original bytes, assignment, membership and source revision |
| mock_catalog.py | workspace_for 50–60; __init__ 95–108; _task 194; source_bytes 248 | A/R/W: shared authority, project/user scope |
| mock_intake.py | mapping/intake jobs 23–28 | M: intake transaction/mapping, indirect byte access |
| mock_submission.py | build 105,170,179 | R: freeze exact package |
| cv2d_submission.py | build_from_db 96 | R: CV2D package |
| cv2d_source_provenance.py | collect_extended 84,94 | R: source/parent replay |
| cv2d_video_preview.py | read_frame 59 | R: source/frame preview; preserve experimental gate |
| coco_import_transaction.py | prepare 24–25 | R: canonical verification |
| semantic_export.py | export_semantic_revision 62,76 | R: semantic package |
| export.py | video_lineage 50–73; collect_snapshot 95–175; add 215,247 | R: approved snapshot, exact export content |
| augmentation_dedup.py | duplicate 131 | R: actual byte/pixel dedup; not CAS hash alone |
| mock_qc.py | image_check 42; lineage_check 107–110 | R: QC/provenance |
| mock_outbox.py | __init__ 44–57; jobs 85; _stage 106,119; preview 134–143; reopen 161–163; _existing 176–183; reconcile_receipt 192–201; _send 236–344 | R/W/A: frozen local package, authority receipt; preserve idempotency |
| mock_review.py | __init__ 19–32; _available 42; queue 50; _verified 61–69; package_is_cv2d 77; own_package_is_cv2d 83; preview 89; _require_current 98; decide 152; rework 168–214 | R/A: exact accepted revision, review/rework |
| mock_dataset.py | schema 31–39; _assert_current_approved 60–62 | R/A: dataset manifest/review |
| mock_dataset_export.py | add 74 | R: independently approved archive extraction |
| mock_dataset_delivery.py | schema 72–83; stage 95–105; preview 115–123; send 133–135 | R/W/A: immutable two-file delivery |
| mock_train_augmentation.py | schema 32–38; _render 80; submit_batch 121; preview 141 | R/W/A: candidate image/metadata |
| cv2d_dataset_recipe.py | policies 44; _prepare 182 | R/M: policy and authority references; preserve existing recipe HOLD gates |
| project_taxonomy.py | __init__ 207–209,332–336; store 220–227; load 235–242; _verified 364–366; activate 437–438 | R/W/A: bounded structured exception |
| semantic_binding.py | snapshot_for 24–29; bind_material 69; rebind_material 188 | R/M: immutable taxonomy binding |
| storage_inventory.py | reference_graph 53; authority_inventory 82 | M: full binary roles, not just asset/video SHA columns |
| retention.py | _authoritative_duplicate 156; fail_scan 209–211 | R/M: current scratch safety depends on actual SQLite BLOB; requalify before CAS-only; no GC |
| workspace_restore.py | BLOBS 13–14; verify_database 21–43; restore_workspace 92–97 | R/M: v7 byte verification and restore, additional archive/snapshot roles |
| restore_provenance.py | indirect verification | R/M: inspect full call graph before cutover |
| desktop/exchange_outbox.py | init 63–72; stage_raw 74; stage_submission 92; _stage 152 | R/W: already file-based, preserve identity and reconciliation |
| desktop/exchange_download.py | bounded_image_bytes/file_digest/probe_video/SourceRef.parse 1–70 | R/W: verified scoped download, JPEG/PNG/video-only admission |
| desktop/live_intake.py, desktop/live_workspace.py | scoped integration foundation | M: inspect actual file lifecycle, no LIVE activation |

Initial test references: tests/desktop/test_workspace_r13.py (dedup/corruption, interrupted mirror, schema guards), tests/desktop/test_storage_retention_r1c.py (managed backup/restore, legacy raw BLOB query, disk guard), scripts/qualify_workspace_scale.py (scale entrypoint; complete case mapping OPEN). Direct SQL in tests must remain for v7 compatibility fixtures; do not simply replace assertions with weaker checks. Complete ST.R1 must enumerate all runtime and test/script readers/writers, schema initialization paths and indirect package consumers. Use exact checkout, recursive search of BLOB/bytes/SQL/row indexes, call graph and independent review. Save machine-readable inventory with SHA and coverage; no PASS until no unresolved heavy-byte consumer.

## 4. Minimal design proposal (no approved DDL)

Prefer existing ContentStore + WorkspaceContent + service/transaction boundaries. No separate generic object registry or storage engine by default. Reuse exact existing digest columns and sizes wherever present; add only missing mandatory size/digest fields and explicit canonical encoding/manifest binding when native medical increment is approved. For final CAS Primary, heavy byte columns are removed or retired by a qualified schema migration (not left as fake non-null zeroblobs). Preserve actual row identity, foreign keys, revision history, discarded records, source mappings, triggers and business uniqueness constraints. Legacy v7 BLOB reader remains available for migration/restore, not normal fallback in CAS-only.

Candidate alternatives for descriptor consistency:
A (preferred for initial design): use existing per-role digest/size and derive path from digest; minimal change to existing publication journal and existing operation boundaries.
B: introduce one scoped object descriptor registry only if ST.R1 proves repeated descriptor consistency or reference constraints cannot be reliably enforced with A. Do not implement B or count it as an approved entity.

No new schema version number assigned. Native encoding and immutable manifest are explicit future candidate fields, not a migration of existing PNG bytes. Med implementation remains HOLD. For vNext use version-aware opening at every DB entrypoint, not only initialize; older executables may bypass current initialize guard via connect/transaction. Prefer distinct new workspace during cutover with explicit selected-root marker and old workspace protected; prove old clients cannot mutate new schema before admission.

Accessor responsibilities (logical, naming not public API): resolve authorized business reference; validate role/scope/revision and expected size/hash; stream/verify or bounded read; publish staged bytes; return descriptor; commit metadata as existing transaction. No GUI direct path opens or raw hash authorization. Avoid passing SQLite write transaction across long streaming/network work. For multiple objects use existing operation identity, stage/verify all then one metadata transaction. Existing desktop_jobs records status but not full object set; current content_publications keyed only by SHA. ST.R2 must prove existing operation metadata suffices to reconcile or justify minimal journal extension. Do not claim per-object COMMITTED is whole import completion.

### Recovery example

Photo: stage exact source and canonical; verify both; publish both; one SQLite commit for asset/mapping/revision-related metadata. A failure before commit creates no new visible material. After commit retry uses existing operation/result identity where available; if current local import has no such identity, design an explicit retry/recovery boundary rather than treating equal SHA as same business asset. Video: same principle for one source plus all raw/canonical frame objects; use exact PTS and frame role. Submission: freeze archive once, keep exact bytes and existing identity through COMMIT_UNKNOWN, reconcile against authority. Independent review receives exact receipt-bound revision into its own scoped storage; cannot read annotator private workspace or approve an altered package.

## 5. Migration and acceptance decisions

Follow R1.2 G0–G5. Before G3 freeze writes, backup v7, independently reconcile all mandatory role references and object bytes (including hidden assets, historic revisions and authority packages). G2 uses legacy-authoritative copy/shadow; G3 uses explicitly admitted CAS-primary candidate and no new heavy BLOB writes; G4 retirement only after owner approval; G5 rerun actual post-retirement checks. No in-place destructive migration or silent downgrade. Shared authority and Desktop workspaces may have different schema versions and independent migration gates; scope/receipt interoperability must be qualified before changing both. No partial switch that leaves one component silently interpreting legacy rows.

Backup manifest must derive reference list from the same SQLite snapshot, include exact object bytes and scope, verify before publish, and restore into a fresh root; distinguish local workspace vs shared authority. Legacy snapshots remain valid under their original contract. No automatic GC. Include reference graph of hidden/history, packages, dataset snapshots, candidate images and backup requirements before considering deletion. Current retention scratch duplicate check requires actual BLOB; disable only unsafe cleanup path pending requalification, do not weaken integrity policy. No changes in this document.

Performance/limits: current 256 MiB content/video cap and existing transfer budgets retained pending per-role inventory, not automatically raised. Different existing limits (e.g. transfer 512 MiB) require reconciliation, no silently reduced supported workload. Benchmark 1/10/25 GiB total, 10,000 materials, actual repeated/cold/warm runs, OS/FS/hardware, p50/p95, peak RSS, disk high water incl WAL/staging/backup. Numerical SLA/RAM/RTO thresholds OPEN until measured baseline. No fabricated storage or speed savings.

## 6. Native medical / scientific compatibility

Apply R1.2 §3.3 and existing Medical v1.2/Product Direction v1.3/IA R0.4. Keep one canonical material and one revision. Preserve source bytes of admitted deidentified source, separate native plane exact SHA and semantic manifest digest. Future restricted NPY 1.0 scalar HWC uint8/uint16/int16 proof, bounded parsing and no pickle; do not enable actual medical format until MED/TR admission. Geometry/calibration/validity/quantitative metadata are versioned and bound to native plane; display/AI projection is not a second pixel master. Server-prepared plane must have verified authority parent/selection/grid/group and never pretend local raw replay. No heavy volume replication or 3D. Privacy check before normal storage; synthetic/deidentified only; patient/specimen grouping and exact SEG references required where applicable; no PHI in logs/evidence. Native backup/restore must preserve manifest and exact referenced object, not only image hash. Legacy exchange versions unchanged; versioned medical DTO and independent consumer OPEN.

## 7. ST.R1–R2 gate status and required next action

| Deliverable | Status |
|---|---|
| ST.R1.1 Heavy binary role inventory | INITIAL CANDIDATE |
| ST.R1.2 Exact-source consumer register | PARTIAL — full repository/indirect/test coverage OPEN |
| ST.R1.3 Shared MOCK Authority inventory | INITIAL CANDIDATE — runtime DB inventory OPEN |
| ST.R1.4 Outbox/review inventory | INITIAL CANDIDATE |
| ST.R2.1 Object/access contract | DESIGN CANDIDATE A |
| ST.R2.2 Minimal schema delta | LOGICAL CANDIDATE — exact DDL/versions OPEN |
| ST.R2.3 Multi-object commit | DESIGN CANDIDATE — operation reconciliation design OPEN |
| ST.R2.4 Migration/rollback | G0–G5 design — executable proof OPEN |
| ST.R2.5 Backup/restore | DESIGN CANDIDATE — format and proof OPEN |
| ST.R2.6 OS/FS and resource budgets | OPEN |
| ST.R2.7 LIVE DTO gap analysis | PARTIAL — no server changes |
| ST.R2.8 Architecture approval | OPEN |

Next: complete exact-SHA repository-wide inventory and independent review, obtain read-only measurements from disposable/authorized local workspaces, resolve per-role size/encoding, operation journal and schema-version fence, agree minimal schema delta plus thresholds and migration/restore protocol. Owner approves ST.R2 before ST.R3 implementation. No runtime tests run for this document; no new medical/production/LIVE admission. Existing 28 BSR, 12 M-ST design/proof cases and 12 ST increments unchanged.
