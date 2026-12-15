# MLF-AS-GAZ-COLLABORATIVE-FINAL-RQ

Feature freeze: ACTIVE. Production admission: HOLD. Baseline: `68df44914db6af03ae818c6bf54c259368a86a42`.

- RQ.1: OPEN. Baseline COCO quality FAIL: 216/216 executed, technical integrity true, zero quality candidates. No threshold or CI gate changes.
- RQ.2/RQ.3/RQ.7: existing independent two-role MOCK smoke; exact-SHA three-platform evidence required.
- RQ.4/RQ.5: OPEN. Wire parity and independent same-project reviewer concurrency still require qualification.
- RQ.6: MOCK membership revocation now invalidates leases and unassigns sources atomically, increments revisions and records an audit event. Existing accepted archives remain immutable. New regression tests require execution. This is not LIVE credential/session revocation; already-delivered local bytes are not recalled.
- RQ.8: OPEN; real server HTTP round-trip required.
- RQ.9: OPEN; real-photo multi-object reviewer UAT, independent segmentation quality evidence.
- RQ.10: OPEN; actual native distribution install/run evidence.
- RQ.11: OPEN; two physical users, real devices, human quality judgment.
- RQ.12: HOLD until mandatory evidence is complete. No new MVP scope.

## RQ.4–RQ.7 qualification increment

- RQ.4A/B: existing taxonomy schema/parser and numeric wire tests promoted to explicit three-platform CI; reviewer round-trip compares frozen archive bytes and category code/title/COCO identity.
- RQ.5A/B: two independent same-project reviewer services, synchronized after real preview, race claim and conflicting decisions. The second reviewer is test-only. One winner, immutable decision, idempotency, cross-project rejection.
- RQ.6A/B: mandatory revoke regression plus deterministic revoke-before-commit and commit-before-revoke interleavings with a separate authority worker. A prior committed archive stays reviewable; a subsequent revoked submission must not commit.
- RQ.7A: two-role smoke checks returned revision denial and tampered receipt evidence in addition to pending/approved states.
- These are implemented test cases, not verified PASS. Exact-SHA evidence pending. No live or physical acceptance claims. COCO quality gate unchanged.


## AF-FINAL — owner direction (2026-12-15)

Functional development frozen; prioritise Java/Vaadin/PostgreSQL ML Data Factory. [Exact-SHA technical evidence and assisted pilot admission](../reviews/assisted-final-admission.md). Autonomous COCO gate remains FAIL; actual human/physical/LIVE qualification OPEN and production HOLD. No release exception approved.
