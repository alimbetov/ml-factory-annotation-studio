# Main AI CI recovery — bounded defect fix
Original main 628a2ecafedc4d14f8d0d6306497300a014027f6. Main push activated additional historical model workflows. Five failed jobs, not download errors.
- SAM Torch tiny and small: SMK-10 refinement no consistent candidate on exploratory Hubble points without reviewed target (9/10).
- SAM Tiny ONNX workflow: official Torch baseline coffee box+point no consistent candidate, stops before ONNX parity.
- EfficientSAM FP32 and MobileSAM: SMK-09 grass legacy transforms rejected as duplicate (9/10); model inference itself completed.
Evidence: runs 49278426355, 49278426418, 49278426408.
Fix: SAM Torch and ONNX preserve original preferred head; only if no consistent mask, try complementary head with exactly the same inputs and refinement state. No point/IoU threshold changes; no fabricated mask; no stale proposal on failure. If neither works, still FAIL. Actual model results pending, no accuracy claim.
Legacy smoke independently computes each orthogonal raster and checks duplicate rejection versus actual publication, exact COCO masks and reopened archive. This does not enable legacy augmentation in Desktop. SARA remains sole user augmentation and has independent mandatory tests. Accept actual proposals with prompt evidence.
New deterministic fallback and duplicate rejection tests. All six core workflows and three affected model workflows run on temporary fix branch. No release tag or main update until actual evidence.
