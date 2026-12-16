# GUI file removal smoke — macOS

**Result: HOLD — the GUI action was not reached.**

## Exact revision and environment

- Repository: `alimbetov/ml-factory-annotation-studio`
- Branch: `main`
- Code SHA under test: `2fde222450ded68188c96e2b7222773bfd342614`
- OS: macOS 15.6 (24G84), APFS
- Python: 3.12.7
- Qt mode: offscreen

## Attempt

Command:

```text
QT_QPA_PLATFORM=offscreen python -m pytest -v -rs tests/desktop/test_professional_workspace.py::test_remove_uploaded_photo_from_workspace_preserves_history
```

Pytest collected one test, then errored in the `editor` fixture before creating the editor window or clicking the removal button. The fixture's temporary photo import called `Studio.import_file`, which refused admission because the APFS volume was at 91.93% used. The refusal was:

```text
Недостаточно места для новых материалов. Освободите диск; сохранение разметки не заблокировано.
```

At measurement time the volume had 19,773,276,160 bytes free. The guard enters `CRITICAL` at 90% used; approximately 4,737,443,431 additional free bytes are needed to get below that threshold. The guard was not bypassed. No user workspace or database was opened or modified.

## Existing test coverage (not executed)

The test body in `tests/desktop/test_professional_workspace.py` clicks the “Убрать фото из списка” button, first cancels and checks that the selected asset and bytes remain, then confirms and checks that the asset leaves the active list while its revision audit and source/canonical bytes remain in SQLite. It also checks that later lookup and save attempts are refused.

Duplicate filenames and persistence after reopening the workspace are not covered by this test. They remain unqualified.

## Next step

Rerun this test after disk usage is below the admission threshold. Then add/run duplicate-name selection and workspace-reopen checks before marking the GUI deletion smoke PASS.
