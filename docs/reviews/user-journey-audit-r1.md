# User journey audit R1 — 2026-12-13
Baseline dc41218ac157fc4c37c090e09a8dfcf95d24af59. Feature freeze; test-only isolated branch. No release admission.

## Evidence
Desktop CI 49132610450 completed on 3 OS, 1069 tests passed, 17 optional skips, 78 subtests, 96 offscreen visual checks. Existing tests cover LOCAL_IMAGE, LOCAL_VIDEO, SERVER_IMAGE, SERVER_VIDEO domain round trips, FFmpeg and COCO consumer, lost commit/retry/lease/review; test_client_shell directly stages/sends through backend, not full GUI. LIVE transport tests are fixture APIs; no deployed server claim.

## Findings
- UJ-01 P0 LIVE: DemoEntry only opens connection probe, live_intake has no Studio import mapping/frame identities, no LIVE package builder/editor integration. v1.8 already acknowledges this external contract gate; not a standalone defect.
- UJ-02 P0 LIVE: exchange_outbox.stage_submission checks inventory, hashes, context and image but not semantic COCO/annotation/QC equivalence; test_submission_file_exchange accepts images=[] and annotations=[] while declaring an embedded image. Transport-only fixture, do not admit as production.
- UJ-03 P0 LIVE reliability: exchange_download publishes two separate hard links; interruption after data link before mapping leaves a permanent incomplete cache rejection on retry. Characterization test recreates persisted state (not kill process).
- UJ-04 P0 LIVE reliability: exchange_outbox._stage renames directory before SQL commit; orphan directory blocks same immutable operation indefinitely. Characterization test recreates persisted state (not kill process). Need explicit journal reconciliation without silent adoption.
- UJ-05 P1 desktop UX: import_fixture/import_local_batch/retry_intake use cancellable=False; batch does not propagate JobControl.checkpoint. User cannot cancel multi-source import from those routes. Existing single-video limits remain.
- UJ-06 P1 LIVE scalability: single PUT, 512 MiB operation, video import 256 MiB/600 s/300 selected frames, no multipart/resume or explicit URL expiry refresh contract. Constraints, not incorrect behavior within declared profile.
- UJ-07 P1 evidence: complete actual Qt journey missing; add hybrid four-origin test for real import/register/stage/send/retry buttons, backend preparation/annotation, independent pycocotools and receipt/review. Not physical UAT and not full click-only editor automation.

## Acceptance
The two fault characterization tests are expected to demonstrate the currently blocking state; their PASS does not close defects. Run hybrid cases on Linux/macOS/Windows with FFmpeg; inspect test output and then decide recovery scope. No changes to canonical source or CI configuration. Real LIVE acceptance needs owner-provided server contract, credentials through secure means, staging storage and review authority.
