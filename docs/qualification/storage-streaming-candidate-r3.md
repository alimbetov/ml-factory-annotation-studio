# ST.R3 isolated streaming candidate — no operational admission

Base: 4fba7eb4059c2a624ea00d047c7f57fed4801ad6. Owner requested implementation. RQ.F2/F3/F4/F7 remain unclosed under R1.3. This is an isolated primitive candidate, not approved ST.R3 delivery or CAS cutover. No existing callers, SQLite schema, legacy put(), models or medical runtime changed.

- put_stream: bounded binary reads, exact digest/size, fsync staging, cumulative progress, cancellation before publication, no overwrite via hard-link create-if-absent. Existing max 256 MiB.
- copy_verified: reuse checked handle streaming, verify staged copy before atomic no-overwrite publication. Destination is caller-owned, no direct external export admission.
- Candidate publication lock serializes candidate writers; concurrent busy returns Timeout, caller may retry after reconciliation. Existing legacy put() does not participate: mixed writers are not admitted, existing workspace/authority write boundary required.
- Hard-link unsupported filesystems fail closed. A crash between link/unlink can leave two links; existing verifier rejects them. Reconciliation of that state and actual process-crash evidence are ST.R5 blockers, not claimed complete. No hostile same-user ancestor replacement guarantee, same as existing local trust boundary. No power-loss or business commit guarantee. Post-publication I/O error may leave a verified/unverified orphan; no automatic delete.
- Isolated regression includes bounded reads, bad digest/size, cancellation, corruption, duplicate and concurrent retry, native NPY exact bytes/values; three-OS CI required. NPY test is synthetic storage transparency, not a native decoder or medical admission.
- RQ remains the implementation admission gate. Do not integrate these methods into runtime before exact-SHA qualification, resource thresholds, schema and migration approval.
