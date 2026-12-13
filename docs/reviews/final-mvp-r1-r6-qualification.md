# FINAL-MVP R1–R6 — release qualification ledger
Date: 2026-12-13. Scope: v1.8 Desktop Exchange MVP; feature freeze. This ledger does not supersede v1.8 wire contracts or broaden scope. Baseline 75144d5a7113e7ea9fb7dacd5b7f4d990aaa39cc.

## R1 recovery
Observed push CI: 9 of 11 workflow runs successful, Desktop Mock tests failed on Ubuntu/macOS/Windows, large workspace qualification in progress at observation. Linux 344 passed, 9 failed, 5 skipped, 26 subtests passed. Run 49128524273, job 151125876192. Four retention modal worker actions fail with Workspace lock required; five CAS regressions fail the existing checksum diagnostic. Downstream visual evidence absent after test failure.
Candidate: make the existing owner-acquired FileLock context visible to worker threads (thread_local=False); workers do not acquire or release it. Retain exact RUNNING journal ownership checks and OS-level exclusion. Split size budget vs authoritative size mismatch, preserve checksum diagnostic on corruption without allocating or relaxing SHA-256. Add worker/exclusion/reopen and CAS diagnostic regressions. No tests waived. Authored only; new SHA must pass all gates.
  
| Gate | Evidence required | State at authoring |
|---|---|---|
| R1 | All required push workflows/jobs on identical SHA; expected optional skips separately justified; visual reports complete | BLOCKED on baseline |
| R2 | Current 1/10/25 GiB actual export, retention/backup/recovery regressions, explicit scope of recovery, bounded CAS and no false purge | OPEN |
| R3 | Actual CPU model and independent reviewed Golden Reference; mask IoU/quality and latency/resource report, negative prompts and refusal; no synthetic substitution | OPEN |
| R4 | Physical macOS and Windows clean-machine acceptance, actual import/annotation/AI/COCO/backup/reopen, 4h session; distinguish offscreen Qt evidence | OPEN |
| R5 | Standalone v0.9 immutable release candidate with native binaries, checksum/SBOM/license/signing and clean-machine UAT; MOCK/LOCAL only | HOLD |
| R6A | Real HTTPS root, OpenAPI, OIDC issuer/client/redirect, signed storage contract and test account supplied through secure channel; no secrets in repo | EXTERNAL BLOCKER |
| R6B | Authenticated four-origin image/video exchange; raw registration policy, source lineage, canonical/COCO/metadata upload, outbox restart and authoritative receipt/review; negative tests | HOLD |
| FINAL | v1.0 only after all required gates on exact release SHA | HOLD |

No production, LIVE, independent AI quality, physical UAT or complete disaster recovery claim. No new AI models, server implementation, dataset manager or feature expansion. Prior SHA results are historical only. R2/R3/R4 may prepare evidence in parallel but do not admit releases while R1 is red. R5 does not require live server; R6 does.
