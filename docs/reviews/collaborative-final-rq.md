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

