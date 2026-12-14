# ANN-01 / ANN-02 engineering controls
SARA review highlights output pixel centers outside the original base ROI in amber,
not a foreground mask or a proof of annotation completeness. User can toggle it
while correcting objects; approval displays it and requires coverage confirmation.
Substantial inherited mask edit (IoU < .8 or area ratio outside .7..1.3) or a
changed explicitly inherited invariant attribute requires a nonempty reason.
These conservative engineering triggers are not validated domain tolerances.
The immutable approval revision binds the report and reason; MOCK v8 carries
optional editReview only when required, and authority recomputes report from
accepted parent, generated masks and final attributes. Historical v8 with no
substantial edits remains compatible; unreviewed substantial edits fail closed.
A reason is not ground truth. Independent reviewer, domain pilot, and actual
CI remain mandatory. No LIVE contract change.
