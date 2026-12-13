# LOCAL-PILOT-FINAL — physical qualification checklist
Scope: standalone MOCK only. Data Server and Training Factory deferred.
Release candidate must be exact clean SHA; prior green SHA not inherited.
No public model uploads, no security bypass, no production tag from this document.

## Engineering evidence
Required: 22 mandatory engineering jobs, two supply chain jobs, 96 actual
visual rows (four resolutions, both themes, two modes, two simulated DPR
settings on three OS), real AI controls, model pack lifecycle, retention
regression and actual crash/restore. See reports rather than workflow status
alone; offscreen visual checker intentionally not a release admission gate.
Do not substitute a mocked export for actual COCO consumption.
Python dependency SBOM and pip-audit are not a complete native SBOM.

## Native AI
Use macOS ARM64 and Windows x86-64, a clean checkout at the same SHA,
Python 3.12, installed pinned model packs and same-SHA Linux baseline inputs.
Follow docs/runbooks/desktop-pilot.md for provisioning. Do not publish the
graphs or fixtures through Actions unless explicitly approved by owner.
In a native engineering environment with requirements-onnx, OpenCV,
PyInstaller, use a new output path:
    python -m scripts.qualify_native_onnx /path/to/inputs EXACT_SHA native-source.json
    python -m scripts.build_desktop_bundle native-bundle --onnx --qualification-input /path/to/inputs
Expect actual 16 predictions per source process and per frozen process
on each OS (32 frozen total; source separate). Check report status,
runtime, platform, exact SHA and IoU criteria. Startup-only smoke not enough.
The opt-in GitHub Actions native-frozen path is optional and requires explicit
approval of artifact distribution; local qualification is an alternative.

## Physical UAT, each target OS
Use disposable synthetic or rights-cleared media, a new workspace, real
display/keyboard/mouse, FFmpeg/FFprobe on PATH and verified local model packs.
Record OS version, architecture, RAM, available disk, SHA, package hash,
model manifest hashes, timestamp, operator, observations and evidence files.
1. Install/extract engineering archive, check hashes, launch without network.
   If platform blocks unsigned executable, do not disable security; use
   source launcher and record packaging restriction. Source UAT != frozen UAT.
2. Local photo, local video/frame extraction, MOCK server photo, MOCK server
   video/frame extraction. For each: bind project taxonomy, prepare, annotate,
   save/reopen, QC, MOCK submit, inspect receipt and export. No LIVE claims.
3. Tiny/Small actual inference, positive/negative point, box, refinement,
   manual edit and undo. Check no stale result across image/model changes.
4. Normal/focus, both themes, actual screen/DPR; all actions reachable.
5. Storage report, policy save, cancel, quarantine, restore, mature duplicate
   purge only in test fixture; verify original hash and revision unchanged.
   A real seven-day wait is not necessary for manual testing of other actions;
   aged fixtures must be explicitly documented as such. Verify backup restored
   in separate directory and open exported COCO with a consumer.
6. Exercise normal job cancellation/reopen. Do not intentionally fill the
   operator disk or corrupt their real workspace.
7. Record PASS/FAIL for each of four origin flows separately on each OS,
   errors and screenshots. Report any skipped steps as OPEN. Do not include
   private material or credentials in public artifacts.

## 8-hour shift and 24-hour soak
Use the dedicated commands in desktop-pilot.md (psutil required). Start on a
disposable workspace, keep the machine awake using normal OS power settings.
Run separately to completion. Require clean SHA, actual elapsed >=28800/86400,
completed cycles, no errors, reopened verification, reported sampled RSS
growth within configured budget. The runner's RSS is sampled, not true peak.
Capture results from both target OS before broad pilot admission; if only one
OS is qualified, explicitly limit distribution scope. No automatic release.

## Admission
Stand-alone local pilot is not production: native binaries unsigned and
weights/FFmpeg external. Record any owner-approved scope exception explicitly.
No business-material purge until actual independent LIVE copy and rehydration
contract; keep all published objects, unregistered files, backups and exports
protected. No additional retention features before pilot acceptance.
