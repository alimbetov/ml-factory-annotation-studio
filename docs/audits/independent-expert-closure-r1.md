# CV-01: SARA deduplication correction
For SARA, matching geometry alone is advisory; only matching class/mask multiset
and decoded image pixels is an exact duplicate. Applies to single creation,
preflight and profile commit. Historical non-SARA fixture behavior unchanged.
The regression uses symmetric masks with asymmetric vs uniform pixels,
checks profile/commit parity and exact duplicate rejection after restart.
Geometry similarity is not a visual near-duplicate classifier.
No admission or scientific efficacy claim before actual CI.
