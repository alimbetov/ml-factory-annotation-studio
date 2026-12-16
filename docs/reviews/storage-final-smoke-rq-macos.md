# Storage final smoke RQ — macOS

**Overall result: HOLD.** No product defect was confirmed; no product code, storage schema, admission policy, or user workspace was changed.

## Exact revision and host

- Repository: `alimbetov/ml-factory-annotation-studio`
- Branch: `main`
- Code SHA tested: `e6dfca38a540787f8e60cada24867a41965c317d`
- `origin/main` matched this SHA before testing; working tree was clean.
- OS: macOS 15.6 (24G84), APFS
- Python: 3.12.7; pytest: 9.2.0
- FFmpeg / ffprobe: 8.1
- APFS at check: total 245,107,195,904 B; used 225,336,688,640 B; free 19,770,507,264 B; used 91.93%.
- About 4,740,212,327 additional free bytes are needed to fall below the existing 90% admission threshold.

## Results

| Check | Result | Evidence |
|---|---|---|
| Remote SHA and clean tree | PASS | `origin/main` and `HEAD` were `e6dfca38a540787f8e60cada24867a41965c317d` before test execution. |
| Admission guard | PASS — retained | No guard change or bypass. New-material operations correctly refused at 91.93% used. |
| Backup/export/reopen | 3 BLOCKED | All three targeted `test_storage_retention_r1c.py` checks fail at `create_backup()` or `create_export()` with the guard's “Недостаточно места…” `ValueError`; backup/restore did not run. |
| Business smoke suite | 7 PASS, 9 BLOCKED | Team Lead and non-import checks passed. Intake, two-role, video, and dual-delivery scenarios stopped at the same guard before their end-to-end assertions. |
| ContentStore / workspace regression | 34 PASS | `test_content_stream_r3.py`: 32 passed; `test_workspace_r13.py`: 2 passed. |
| Revision / binding / receipt regression | 16 BLOCKED | In the 52-test integrity selection, 16 failed during fixture setup at the admission guard: revision drafts 6, semantic binding 1, mock outbox 7, manual registry 2. End-to-end receipt/revision identity is not qualified. |
| JPEG / PNG / MP4 API import | 3 BLOCKED | Generated valid JPEG and PNG files plus the supplied MP4 were passed to the normal `Studio.import_file` / `Studio.import_video` APIs in a disposable workspace. Each was refused by the guard before decode or publication. |
| Supplied MP4 integrity | PASS | SHA-256 `c50fa5565482b0cdd6333709b0b9af950022dd5bbc0dfbb8951eed5e201ba031`; H.264, 600×400, 6.000 s, 25 fps, 150 frames. |
| Delete-photo button | BLOCKED before click | The targeted native-Qt test initialized `QApplication`, then stopped in the fixture's photo import before the editor window or button was reached. Cancel/confirm, duplicate names, byte retention, and reopen persistence remain unqualified on this run. |
| Native GUI evidence | SKIP / not verified | `python -m desktop.app` was started with a separate `/private/tmp` workspace and native Qt platform. CUA could not attach to or enumerate the Python Qt window; no click or screenshot is claimed. The process was terminated after the attempt. |
| Two-role flow and independent review | BLOCKED | No complete Team Lead → Annotator → Submission → Reviewer → Rework → APPROVED run occurred. |
| Backup/Restore in isolated workspace | BLOCKED | Guard rejected backup/export before restore could be attempted. |

The refusal message was: `Недостаточно места для новых материалов. Освободите диск; сохранение разметки не заблокировано.` Tests used disposable pytest workspaces; the existing user database was not opened or modified.

## JUnit evidence

Local JUnit files were written outside the repository:

- `/private/tmp/mlf-storage-backup-export-junit.xml` — 3 tests, 3 failures at the guard.
- `/private/tmp/mlf-storage-business-junit.xml` — 16 tests, 7 passed, 9 failures at the guard.
- `/private/tmp/mlf-storage-delete-native-junit.xml` — 1 setup error before the GUI action.
- `/private/tmp/mlf-storage-integrity-junit.xml` — 52 tests, 36 passed, 16 fixture failures at the guard.

The direct three-format API attempt was recorded in command output, not JUnit.

## Exact-SHA Actions

At report time, the Desktop Mock suite for this code SHA was queued: [run 49823756801](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49823756801). Other completed CI jobs are visible under the same SHA; their results do not replace the blocked local imports or native GUI checks.

## Gate status and next action

This is not a full UAT PASS. Once APFS usage is below 90%, rerun the blocked test groups and actual imports, then exercise delete cancel/confirm, duplicate filenames, workspace restart, two-role rework/approval, Backup/Restore, and immutable receipt checks. ST.R5 remains LOCKED; no migration or CAS Primary activation was performed.
