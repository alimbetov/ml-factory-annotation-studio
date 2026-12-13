# Technical audit R2 — repository and launcher recovery

Baseline: 87cf38fdec351267242e589a282c8abf9ee426b3; previous clean source: 8c93c785f7e1efe3105de8b1ac3de9f6c36d107e.
Recovery c17e9896b4444ad1b2fcd63602da8cf6cb555ad3 removes 7,350 accidentally committed environment files (485,263,518 bytes uncompressed) without rewriting history. All 167 original file paths retained; .gitignore updated.

This increment restores AI push workflow coverage on the active branch and main, adds committed-tree hygiene and targeted secret indicator checks, and defaults the pilot launcher to Client Shell. Explicit --legacy-editor preserves the standalone editor; --client-shell remains compatible. Workspaces stay separate. A local pull may remove formerly tracked environment files; preserve uncommitted work and recreate the environment if needed.

Evidence pending on new exact SHA: Desktop, Classical CPU, SAM, EfficientSAM, Multi-model, hygiene. Launcher tests are mocked subprocess routing, not physical GUI acceptance. Targeted indicators are not a comprehensive secret scan; old Git objects remain in history. Actual LIVE authentication, server API, all four submission origins and release admission remain open. No merge to main, branch deletion or history rewrite authorized by this increment. 
