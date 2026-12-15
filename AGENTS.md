# Annotation Studio Universal2D — sole branch policy

Repository: alimbetov/ml-factory-annotation-studio. Product: Annotation Studio Universal2D.
Sole development and release-candidate branch: main (case sensitive).
Owner-approved consolidation supersedes all earlier Universal2D-only branch instructions.
Before every implementation read or write resolve main HEAD and tree; use this exact SHA as the base. Before commit/push verify repository and branch; update main with non-force expected-SHA lease. No parallel development branches, force push, reset, or unrelated repository writes. Universal2D branch is historical only, not an implementation target. CI admission only at exact main SHA. Prior main and Universal2D evidence is historical and never transfers as a current PASS.
Preserve existing CV2D task contracts, taxonomy, independent review, source provenance and strict SARA policy. One video engine SAM2.1 Tiny Video ONNX; EdgeTAM excluded. MobileSAM hidden, historical adapters retained; no expansion of PyTorch, SAM3 full HOLD. No unrelated modules/schemas or scope expansion. Stop on branch or expected HEAD mismatch. No synthetic substitution for independent real-video or human acceptance. No production admission from merge or code presence alone.
