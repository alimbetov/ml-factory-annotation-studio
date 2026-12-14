# R6 — MOCK SARA submission v8
Single-image existing manifest/COCO/annotation envelope, new metadata format
MLF_MOCK_SEMANTIC_SUBMISSION_8. A derivative references an already accepted
canonical ROI receipt for the same source, frame, task, taxonomy, user and group.
Submit base first; no recursive derivative parents. Receiver independently replays
source preparation and SARA from authority bytes and canonical receipt geometry,
validates full recipe, image bytes, generated masks and surviving instance IDs/
categories. Final review may refine or add objects. Coverage confirmation is
local; receipt remains PENDING_REVIEW and split UNASSIGNED. The frozen outbox
checks source/parent/recipe/revision before publishing and reuses receipt on retry.
Existing source formats remain valid. R6 first executable scope: MOCK server image
single and profile, including tamper tests. Other origins share validation but
need separate qualification. Dataset registry deliberately excludes v8 pending
split and independent review qualification. LIVE network, deployed server and
R7 12/12 remain OPEN.
