# DEF-R1-FINAL-RQ — restored project payload integrity

Parent 7c1fdef8b9bad1382112209f685f018dcea59588. The recovery coordinator previously verified asset and video BLOBs only. Add SHA verification of project taxonomy snapshots and frozen semantic outbox archive bytes, stored size checks for taxonomy/video, and explicit accounting of legacy archives without independent stored digest. Preserve historical outbox states, do not replay them or certify remote receipts. New project fixture tests verify successful restore and rejection of taxonomy/archive tampering even when the caller supplies the changed database SHA. No destructive changes or Data Server work.

Recovery scope remains SQLite-only. Published CAS may be rebuilt from authoritative image BLOBs; actual files (managed exports/backups, quarantine) are not restored. Shared MOCK authority is not restored and its state must be independently reconciled. Historical legacy archive lacks separate stored checksum and is not independently verified here. No guarantee of full filesystem disaster recovery. No release admission on this change until fresh evidence.

Large workspace qualification: 1 GiB is already triggered on parent Desktop workflow; 10/25 GiB remain explicit Linux commands (3x target+2 GiB free minimum). Do not represent authored tests, CI in progress or previous SHA as current PASS.
