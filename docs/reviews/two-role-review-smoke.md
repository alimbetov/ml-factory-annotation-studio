# Two-role review smoke — MOCK only

One deterministic synthetic PNG with a known lesion. Team Lead registers and assigns, annotator prepares an ROI and sends using the native Qt outbox route. A fresh Reviewer session loads accepted bytes from MOCK Authority while the annotator workspace is unavailable. It checks image, actual objects/overlay, category, metadata and receipt, claims and returns via buttons. Annotator refreshes, opens rework, changes the polygon using the Studio API, resubmits via Qt. Fresh Reviewer claims and approves corrected archive. Annotator refreshes and opens approved ROI; SARA plan is admitted only for the approved revision. The old archive is immutable. Cross-project queue isolation checked. No AI or external images; no LIVE network and no physical UAT. Human judgment simulated by fixed test decisions. No production code changed.

Run from repository root after desktop setup:
`python -m pytest -q -rs tests/desktop/test_two_role_review_smoke.py`
Mandatory desktop CI runs on Windows, Linux and macOS. Exact-SHA result pending.

Reviewer presentation: category title and code are displayed separately beside the image, resolved from the immutable validated taxonomy snapshot (not a mutable catalog). Smoke checks exact title/code, visibility, selection and cross-project reset. No wire or COCO changes.
