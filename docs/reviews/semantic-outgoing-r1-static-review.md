# MLF-AS-GAZ-TAX-RQ / CLIENT-R1C.2 — static review and qualification boundary

Date: 2026-12-13. Reviewed starting SHA 04ca609014013e9664e22cac5b85dec9c932eedf. Implementation through 9d3f8b1f738b98fe1c036c16b7afde89d1aebb50. Static review only; no runtime PASS is claimed. Baseline: annotation-studio-v1.7.md and project-classification-v1.7.1.md.

## Delivered subset
- mock_submission.py: one direct acquired SERVER_IMAGE, one latest locally approved revision, authorised fixed MOCK taxonomy, nonempty material labels, embedded canonical PNG, annotation schema v1 and manifest v2, proposed MOCK metadata overlay, COCO and QC, exact checksums. No raw upload; original already in synthetic catalog.
- Revalidation of ZIP allowlist, stored entries, bounded archive, checksums, manifest, exact taxonomy and source derivation, image identity, independently reconstructed COCO using shared geometry implementation. Not independent consumer qualification or complete hostile-input validation.
- mock_outbox.py: exact archive bytes and manifest digest frozen in local SQLite, stable operation ID, separate MOCK authority SQLite receipt ledger, scoped idempotency, current semantic identity check under local write lock, lease check under authority write lock, recovery after ambiguous commit. Cancellation only before attempted commit. No network.
- Desktop Outgoing -> Stage -> Outbox -> explicit Send/reconcile -> History. User can inspect size/digest and revision, not full package-content preview yet. Local semantic export remains distinct.
- Tests authored for generated manifest/annotation JSON Schema, mixed categories, rehashed semantic tamper, lease expiry, stale revision, cancel, scope isolation, repeat and interruption after authority commit.

## Static findings / remaining gates
| Area | Finding and required action | Status |
|---|---|---|
| Semantic identity | Fixed MOCK snapshot, explicit binding, revision checks and exact COCO mapping exist. | IMPLEMENTED / runtime OPEN |
| Classification policy | Typed attributes, required fields, cardinality, taxonomy compatibility and negative images not implemented. New outgoing subset refuses empty material labels. | P0 OPEN |
| Taxonomy lifecycle | Donor import preview-only, no activation, explicit version diff/rebind/migration, no independent LOCAL/LIVE authority. | P0 OPEN |
| Intake semantics | Manual binding after import; automatic task/source binding and four-origin end-to-end not proven. | P0 OPEN |
| Preparation / video | Direct original image only in v2 submission subset; need provenance/profile qualification, video and derived canonical exchange. | P0 OPEN |
| Augmentation / split | Local augmentation exists; group split authority and TRAIN-only publication not qualified. v2 pilot rejects augmented images rather than falsely assigning TRAIN. | P0 OPEN |
| Schema | Existing manifest/annotation schemas unchanged; generated payload schema tests authored, not executed. Metadata overlay is not approved wire schema. | P0 OPEN |
| Package preview | List shows selected revision, size and hashes; full content preview and independent consumer import needed. | PARTIAL |
| Retry / cancel | Local exact-byte reconciliation implemented; known rejection currently conservatively remains COMMIT_UNKNOWN, requiring improved error states. Cancelled same revision cannot be restaged. No HTTP resume/backoff/parts. | PARTIAL |
| Authority | Synthetic local ledger; no independent Reviewer role or rework decision. PENDING_REVIEW is a marker with reviewImplemented=false. | P0 OPEN |
| Security | MOCK is not an authentication boundary; no OIDC, TLS, token protection, server storage ACL or hostile payload security assurance. | LIVE BLOCKED |
| Platform | Real Qt desktop visual, CPU model, FFmpeg, installer and performance qualification still required. | OPEN |
| CI | Current exact-SHA checks were queued at observation; no local repo clone (DNS failure), PySide6 and pycocotools missing. | NOT QUALIFIED |

## Gate decision
TAX acceptance 13 mandatory gates remain unclosed until actual evidence and full policy functionality; CLS gates optional and not in scope. CUA-18–23 only partially implemented in bounded MOCK; CUA-24–27 open. No percentage of full project completion claimed. No release/merge admission. Existing v1.6/v1.7/v1.7.1 unchanged.

Next: exact-SHA CI and independent package consumer, correct outbox error classification and detailed preview, complete typed attributes and taxonomy version transitions, extend source/provenance contracts across all four origins, independent MOCK Reviewer/rework, full technical review with executed evidence. LIVE requires actual server and formal metadata schema.