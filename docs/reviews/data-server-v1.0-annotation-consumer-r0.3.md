# Annotation Studio Consumer Contract Baseline — R0.3-CONSUMER

Date 2026-12-15. Exact source SHA f64feb2e0125126e25a52f28391f5597f451ecc2. Status CONSUMER BASELINE PINNED / TARGET LIVE FREEZE OPEN. [Machine-readable lock](../contracts/annotation-studio-consumer-baseline-r0.3.json). Source is the actual Python adapter and its embedded contract, not the proposed Data Server DTO. All 79 platform operations retained. No legacy insecure compatibility endpoint required.

## 1. Immutable inventory

27 adapter operations, 24 paths, 42 named schemas, 14 FIXTURE / 13 PROPOSED. Embedded _DOCUMENT in desktop/api_contract.py parsed and found semantically identical to docs/contracts/openapi-v1.json. All 27 method/path/operationId triples found in full platform candidate. 48 source/contract/test/example files pinned by exact Git blob SHA and source commit. Current fixtures are not actual server execution. Target 31 operations / 68 DTOs: 22 shared, 5 current-only in target comparison, 9 new design-only. Union 36 distinct operation IDs; NOT a new mandatory REST count. No deletion of five methods until owner/consumer disposition.

| Operation | Method | Path | Current request DTO | Current response DTO (200) | Target status |
|---|---|---|---|---|---|
| session | GET | `/v1/session` | — | Session | present |
| projects | GET | `/v1/projects` | — | ProjectPage | present |
| context | GET | `/v1/projects/{projectId}/context` | — | Context | present |
| tasks | GET | `/v1/projects/{projectId}/tasks` | — | TaskPage | present |
| task | GET | `/v1/tasks/{taskId}` | — | Task | present |
| claim | POST | `/v1/tasks/{taskId}/claim` | LeaseRequest | Task | present |
| renew | POST | `/v1/tasks/{taskId}/renew` | LeaseRequest | Task | present |
| release | POST | `/v1/tasks/{taskId}/release` | LeaseRequest | Task | present |
| assets | GET | `/v1/projects/{projectId}/assets` | — | AssetPage | present |
| registerAsset | POST | `/v1/projects/{projectId}/assets` | RegisterAsset | Reservation | present |
| asset | GET | `/v1/assets/{assetId}` | — | Asset | present |
| downloadUrl | POST | `/v1/assets/{assetId}/download-url` | DownloadRequest | DownloadGrant | present |
| assetUploadUrls | POST | `/v1/assets/{assetId}/upload-urls` | UploadRequest | UploadGrants | present |
| assetUploadStatus | GET | `/v1/assets/{assetId}/upload-status` | — | AssetStatus | present |
| completeAsset | POST | `/v1/assets/{assetId}/complete` | CompleteAsset | Reservation | present |
| annotations | GET | `/v1/images/{imageId}/annotations` | — | AnnotationPage | present |
| reserveSubmission | POST | `/v1/projects/{projectId}/submissions` | ReserveSubmission | Reservation | present |
| submissionHistory | GET | `/v1/projects/{projectId}/submissions` | — | SubmissionHistoryPage | present |
| submissionUploadUrls | POST | `/v1/submissions/{submissionId}/upload-urls` | UploadRequest | UploadGrants | present |
| submissionUploadStatus | GET | `/v1/submissions/{submissionId}/upload-status` | — | SubmissionStatus | present |
| completeSubmission | POST | `/v1/submissions/{submissionId}/complete` | CompleteSubmission | Reservation | present |
| submission | GET | `/v1/submissions/{submissionId}` | — | SubmissionStatus | present |
| review | POST | `/v1/submissions/{submissionId}/review` | ReviewRequest | ReviewResult | missing from subset; platform API-23 |
| datasets | GET | `/v1/projects/{projectId}/datasets` | — | DatasetPage | missing from subset; platform API-24 |
| createDataset | POST | `/v1/projects/{projectId}/datasets` | DatasetCreate | Dataset | missing from subset; platform API-25 |
| datasetVersion | GET | `/v1/datasets/{datasetId}/versions/{version}` | — | DatasetVersion | missing from subset; platform API-26 |
| validateDataset | POST | `/v1/datasets/{datasetId}/validate` | DatasetValidate | DatasetVersion | missing from subset; platform API-27 |

All 42 schema names and per-operation exact parameters stored in lock; schema definitions remain authoritative at pinned [consumer OpenAPI](https://github.com/alimbetov/ml-factory-annotation-studio/blob/f64feb2e0125126e25a52f28391f5597f451ecc2/docs/contracts/openapi-v1.json). No copied manually re-authored DTO. Existing test_connection_r3_contract.py exercises all 27 route wrappers using recorder, checks embedded document, DTO strictness and malformed responses; test not rerun in this review.

## 2. Target comparison and blocking gaps

| ID | Actual consumer evidence | Target correction before freeze |
|---|---|---|
| CC-01 | ContractTransport always selects responses["200"] regardless of actual 2xx; all current schemas define 200 | status-aware schema dispatch for 200/201/202; reject undocumented 2xx and never treat 202 as final receipt |
| CC-02 | RestTransport always requires bearer; GET/POST only; POST requires idempotency key | separate public login transport, explicit auth command semantics for logout/password change, negotiated version header |
| CC-03 | Current SessionCoordinator accepts verified OIDC grant and refresh, not local session | new explicit built-in session provider, expiry/re-login and safe remote logout; no OIDC fallback |
| CC-04 | Current X-Request-ID sent on every request; target omits header definition; client does not interpret server error body or Retry-After | document request/correlation echo and structured error mapping; bounded retry/ambiguity; preserve safe redaction |
| CC-05 | Context requires capability names SOURCE_DOWNLOAD, RAW_REGISTER, SUBMISSION_UPLOAD; target Permission enum contains none | separate effective capability registry from role policy; derive narrowly scoped capability from actual rights, no broad permission aliases |
| CC-06 | SourceRef checks version, sha256 and canDownload; download request uses version/sha256; target sourceVersion/sourceSha256 and new context | field-by-field migration of source/download DTO + exact identity verification; preserve version/hash and local byte limits |
| CC-07 | Task uses sourceIds and non-null lease {owner,revision,expires}; LeaseRequest expectedRevision; target sourceRefs, nullable Lease, leaseId/generation, UTC expiry | paired task/lease adapter migration, assignment vs lease CAS, no silent re-claim; explicit ETag semantics |
| CC-08 | RegisterAsset and ReserveSubmission carry full scope, kind, immutable files, operationId; target adds task/lease/canonical IDs, drops kind and some scope fields | new canonical reservation and durable scope/lease binding before freeze; never reuse old staged bytes with changed canonical identity |
| CC-09 | Current upload grants and verified files are flat descriptors, current storage PUT supports Content-Type/Length only | migrate nested descriptor and header contract; restrict signed headers/hosts; no API credential forwarded; no arbitrary header injection |
| CC-10 | Current outbox accepts STAGED then REGISTERED/ACCEPTED; receipt fields flat; immediately reads final status after complete | explicit durable VERIFYING polling, final nested receipt and review separation, ambiguous lost-response recovery, new terminal states |
| CC-11 | Five existing methods absent from 31-route subset: review, datasets, createDataset, datasetVersion, validateDataset; LiveDatasetRepository.version actually parses DatasetVersion | preserve all five in full contract, explicitly decide supported client roles/read/write and phase; dataset read consumer cannot be silently removed; no new reviewer rights |
| CC-12 | No current LiveApi methods for nine added auth/canonical/SARA/multipart operations | paired adapter implementation + tests; B features disabled until negotiated and qualified |
| CC-13 | Current outbox exact base-only package, EMBEDDED canonical, UNASSIGNED; raw stage only uploaded, not reference-only; no LIVE SARA | strict metadata version, source registration reference-only flow, SARA replay/coverage protocol and independent consumer before enablement |
| CC-14 | Current JSON transport max 4 MiB including complete encoded request/response; storage 512 MiB per file; image max 50 MiB / 60M pixels | aggregate JSON byte budget includes escaping/envelope; negotiate min limits, avoid oversized embedded profiles/taxonomy; B multipart and Range not implemented |
| CC-15 | Current project/task bounded pagination 100 pages/10k entries and cursor repeat rejection; new version needs exact context and authority | preserve bounds, stable scoped ordering and version-consistent paging; no silent truncation |
| CC-16 | Current DatasetVersion enum DRAFT/VALIDATING/VALIDATED/REJECTED; target adds BUILDING/READY/QUARANTINED and eligibility | explicit status migration; never equate legacy VALIDATED with READY training authorization |

Static expanded-schema comparison (ignores annotation-only keys, not a complete compatibility proof): 10/22 request differences, 22/22 HTTP 200 response differences (includes missing 200), 3/22 success status differences, 22/22 parameter differences. Detailed per-operation values in lock.

## 3. Runtime transport invariants to preserve

- HTTPS only configured origin and system trust, GET/POST current client, relative canonical /v1 paths, no redirects/retries in low-level transport, no network in MOCK. 15s default timeout (max 60s), JSON object only UTF-8, no duplicate keys/nonfinite constants, identity encoding, max 4 MiB wire bytes, no 204 on existing operations.
- Accept: application/json, Authorization Bearer, X-Request-ID, Accept-Encoding identity; POST Content-Type application/json plus stable Idempotency-Key; strong If-Match when contract requires. Query schema + bounded fields. Client error codes are currently status-derived; body untrusted. POST network failure/408/5xx/invalid success payload may be ambiguous.
- SignedStorage separate HTTPS allowlist, no bearer/cookie forwarding, no Range or arbitrary signed headers, stream and verify size/SHA-256, 512 MiB per file, 1 MiB chunks. Image import max 50 MiB and 60M pixels; video media probe required. Cache exact scope, source/version/hash, no persistent signed URLs.
- Current scope fields serverInstanceId/tenantId/userId/projectId/contextVersion checked against authenticated context. User ID from client request is comparison only, never authority. Exact taxonomy UTF-8 bytes/hash/size; no silent relabel. Current outbox frozen request and files, stable operation key, durable remoteId, reconcile after error; final receipt must match exact scope, operation, files and manifest digest. Current metadata BASE only, no MOCK or SARA, no training split assignment by client.

## 4. Package contracts

Pin current annotation-revision 1.0.0, manifest 1.0.0/2.0.0, augmentation-recipe 1.0.0, examples and semantic contract. Current outbox admits exactly annotation.json, instances.coco.json, metadata.json, taxonomy.json, qc-report.json, images/canonical.png, manifest.json, checksums.sha256; BASE, EMBEDDED, UNASSIGNED. Current 200-instance bound in semantic adapter; no SARA LIVE. Validate independent COCO geometry/RLE/dimensions/IDs/area/bbox, exact raw/canonical hashes, taxonomy and QC; new metadata schema and server-generated identity mapping OPEN. Do not modify existing package schema in place.

## 5. Integration admission

Consumer baseline pinned, not target LIVE freeze. All 27 old operations remain in 79 platform inventory, five missing from candidate subset require disposition. First freeze the actual target operation list, method/path, statuses, strict field types/nullability, nested DTO, headers, error and capability contracts; define explicit migration per CC-01..16. Derive Desktop projection from canonical platform contract with explicit channel overlays. Generate Java/Jackson and Python DTO/adapter from single approved version. Actual tests: every admitted operation positive and negative golden wire; old vs new rejection and no downgrade; real HTTPS, auth/revoke, four origins, PostgreSQL/RustFS, independent validator, interrupted upload/receipt, scope isolation; B separate SARA and multipart. Exact producer/consumer SHA and artifact evidence required. Existing fixture tests and current Desktop runtime are not changed. All runtime gates OPEN.
