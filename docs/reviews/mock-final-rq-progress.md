# MOCK MVP qualification progress — 2026-12-13

## Executed evidence
- Baseline 951c4df0095c2d0b90e47461655103314027e530, Desktop Linux run 49072116473 job 150947850729: 120 passed, 2 failed, 3 skipped, 26 subtests passed. Both failures were stale v6 expectations after additive v7 schema. Existing data/revision assertions passed before version assertion.
- Recovery 2827ee744dbfdad3c69978b14a683840145ab3fd, Desktop Linux run 49072237708 job 150948237055: 122 passed, 3 skipped, 26 subtests passed in 18.32s. Tests now drop the v7 tables to simulate pre-v7 state and verify their recreation and foreign key integrity. Classical CPU Ubuntu/Windows succeeded at this SHA; macOS and Windows Desktop not yet concluded at observation. Skips are cv2 unavailable; not counted as PASS.
- Newer code is not admitted by older SHA evidence.

## Delivered after recovery
- R1C.2B: read-only frozen ZIP preview validates stored archive/manifest digests and shows PNG, all six JSON documents and checksums. No geometry overlay yet. Consumer test reads the generated COCO using pycocotools.COCO and annToMask.
- R1C.2C: known lease/stale rejection rechecks absence of authority receipt under locks, then records STAGED with persistent LEASE_REQUIRED or STALE_REVISION. Actual uncertain commit remains COMMIT_UNKNOWN. Explicit reopen of CANCELLED uses identical key/bytes and checks current locally approved revision. Other validation/IO errors still need classification; no HTTP resume.
- R1C.3A/B: separate synthetic reviewer identities scoped to one project; a distinct reviewer entry and queue, verified accepted package and immutable decision ledger, comments required for CHANGES_REQUESTED. No real authentication; reviewers see PNG and annotation/metadata JSON, not full overlay. Review decision is separate from original immutable technical receipt. Historical reviewImplemented=false receipts remain unchanged; new receipts advertise capability. Rework creates a new DRAFT and a durable operation mapping in one transaction, rejects stale returned revision, repeats open current work without duplicating draft. New submission creates a separate receipt. Domain tests authored; new GUI and runtime evidence remain OPEN.
- Source subset unchanged: direct acquired SERVER_IMAGE only. No actual server integration.

## Remaining P0
TAX-R3E typed attributes/material rules; TAX-R3F classifier activation/version conflict; R1C.2D/E/F video, local registration and prepared provenance; R1C.3C group/split; full 4-origin E2E; complete 13 TAX gates and all applicable v1.6/v1.7 CUA gates; actual platform UAT. No dataset READY/training publication. No release or merge admission. Prioritize new Exact-SHA recovery before more features. Metadata remains proposed MOCK overlay, not agreed LIVE contract.
