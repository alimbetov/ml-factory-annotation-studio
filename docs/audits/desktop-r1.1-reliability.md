# Desktop reliability R1.1 — implementation increment

Baseline ff1d120fa07ea77f57aceafd1cf5c192eb52c070; draft PR #2. This is implementation evidence, not release acceptance.

- AUD-03: UI retries now use an immutable snapshot-derived key; explicit keys retain conflict behavior.
- AUD-04: exports/backups reject internal workspace paths and direct symlink destinations. External overwrite uses atomic replacement, as before; hostile local filesystem race hardening is not qualified.
- AUD-07: new exact source duplicates inherit an existing group. Existing groups, near duplicates, patient/video grouping and split policy remain open.
- AUD-09: list and counts no longer load image BLOBs; streaming archive creation and bounded memory still open.
- AUD-06: consistent SQLite backup and separate-workspace restore regression added. Crash/power-loss qualification, migration and automatic restore remain open.
- AUD-12: outdated WebView wording corrected.

R1.2 background workers, R1.3 file storage/journal/recovery, R1.4 polygon editing, R1.5 exact mask overlay and full editor remain open. No scope expansion to SAM/FFmpeg/LIVE. All new acceptance results require CI for this commit.

Follow-up editor increment: cursor-anchored zoom/pan/reset, bounded undo/redo for add/delete and exact selected-instance COCO raster visualization (polygon/mask/combined). R1.4/R1.5 remain partial; no vertex/brush editor or actual desktop qualification. Mask preview runs synchronously pending R1.2.
