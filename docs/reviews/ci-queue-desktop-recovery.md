# CI queue and Desktop regression recovery — 2026-12-17

Engineering Seal: HOLD until exact-SHA CI completes. Architecture / Feature Freeze ACTIVE; no feature merge.

## Baselines and queue
Main `7574a78b6357734d5e4147c84e3db78a3f08396a`; feature `313ebc0d6628200ca1fc6e2c8879b2ce3e4c148e`. Fresh fetch, clean main, fast-forward update. Full API pagination: 47 pages, 4602 runs: 4053 completed (3360 success, 690 failure, 3 cancelled), 547 queued, 2 in_progress; no waiting/pending observed. Status is a changing snapshot: queued workflow runs can already contain running matrix jobs. All 549 active runs' jobs fetched successfully.

[Full active run inventory, decisions, runner and current step](ci-recovery-evidence/queue-before.csv). 485 obsolete push cancellations requested, zero API errors. Both remote heads revalidated before each group of 25, and each run's event/branch/SHA checked again. 64 active runs preserved: current heads, separate historical laboratory qualification and unrelated branch. No run/artifact deletion. Completed history untouched. Final status audit pending.

Repository public, admin/push permissions available, Actions enabled, all actions allowed, zero self-hosted runners. Hosted runner jobs observed. Billing endpoint returns 404 and needs user scope; account spending/concurrency limits not confirmed.

## Confirmed causes and corrections
Missing branch concurrency permits every superseded SHA to remain queued. Multiple Ubuntu/Windows/macOS jobs were blocked at Mandatory actual project editor controls for hours. Historical teardown set dirty=False, but draft_changed correctly detected unsaved geometry and opened discard confirmation. Existing close_test_editor explicitly handles only that expected dialog and rejects active workers; original guard preserved.

A second hang reproduced locally at main baseline: test_object_menu_context_fence[normal-epoch], native QMenu.exec at desktop/app.py:2356. Direct monkeypatch of the Shiboken class method did not intercept instance invocation. Python subclass at desktop.app.QMenu resolves it; all original context assertions retained. No product runtime change.

Branch workflows now isolate concurrency by workflow/event/ref; manual/scheduled runs also include run_id (cancel-in-progress:false alone would still replace pending runs). Main and feature cannot cancel each other. Desktop overall limit 180min; editor and polygon steps 30min, full suite 90min. Existing test timings below these ceilings; full-suite/cross-platform limits still provisional pending measurements. Faulthandler60 retained, pytest capture disabled for visible live traceback, targeted/full JUnit uploaded even on failure. Timeout never treated as success.

## Local evidence
- Exact baseline main polygon controls: 5 PASS, 3.91s, normal/focus + dirty flag rejection.
- Main corrected menu cases: 8 PASS, 4.22s.
- Main corrected targeted editor/polygon/refinement/radial: 204 PASS, 86.90s.
- Feature corrected targeted including polygon controls: 264 PASS, 96.36s.
- Feature ISTE: 74 PASS, 17.34s. Workflow expected68 is stale: six retained cases added since92f9cb9; corrected to74 with zero skip/fail/error guard retained. Algorithms untouched.
- YAML parsed with duplicate-key rejection and concurrency invariants:25 main /26 feature branch workflows. No new workflow.
- Full suites, versioned qualification, final exact-SHA matrix and concurrency runtime acceptance pending. Local GUI tests use Qt offscreen; no physical/native GUI acceptance claimed.

JUnit and traceback logs retained in /private/tmp/ci-*.xml and /private/tmp/ci-*.log on the test host. CI artifacts provide durable exact-SHA qualification. See AS-DEF-025/026/027 in defect register. No cancelled/queued run counts as PASS.
