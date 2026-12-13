# STORAGE-RETENTION-R1A — local workspace inventory and safe scratch quarantine

Default material retention 180 days after authoritative verified LIVE approval
and remote byte preservation (future; no material deletion in this version).
Import age is diagnostic only. Protect originals, frames, derived material,
annotations, taxonomy, receipts, outbox, exports, backups, models, published
CAS objects and unknown files. Existing SQLite BLOBs are authoritative and
mirrored CAS is non-destructive. No broad cleanup by extension or mtime.
No new Data Server, no API changes. No automatic deletion.

Implemented per-workspace policy, physical inventory by directory, logical BLOB
sizes (not additive to physical sizes), SQLite freelist, candidate dry run.
Only CAS .pending-* scratch file with elapsed temporary retention (default 1 day),
matching hash-prefix directory and actual verified authoritative SQLite BLOB
duplicate can be quarantined. Explicit CLI, existing Studio exclusive lock,
no running jobs, no symlinks/junctions/hardlinked scratch files. Minimum 7-day
quarantine; durable move/restore/purge intent and immutable audit events,
replay after interruption. Revalidate bytes and authoritative copy before
destructive steps. Fail closed on ambiguous paths. No user originals, shared
authority DB, external exports/backups, global temporary directories, other
workspaces, or model packs deleted. Report covers current Studio workspace
only, not the shared MOCK authority/root or OS temporary dirs.
No protection against a malicious process with same filesystem rights racing
path operations. New test cases use synthetic data and fault injection, not
power-loss qualification. Physical sizes are apparent bytes, not allocated
blocks or filesystem deduplication. SQLite explicit maintenance checks idle,
integrity, foreign keys, disk headroom and checkpoints; VACUUM opt-in only,
not forensic erasure. No schema rewrite of NOT NULL BLOBs; future archive /
rehydration must be independently qualified before actual material purge.
UI read-only storage report; policy and cleanup CLI. No automatic scheduling.

R1A.2 hardening: stream SQLite BLOB checksum in 1 MiB chunks using sqlite3.blobopen; reject mount points and symlink database; fail scan on traversal errors; expose recent 100 immutable audit events and total count. Added link and changed-authority negative tests. No new deletion classes. New CI pending.
