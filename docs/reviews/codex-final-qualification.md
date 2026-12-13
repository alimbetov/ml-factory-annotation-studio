# Desktop qualification — release HOLD

Checked branch feat/desktop-client-shell-r1. Initial source d2f09259c196a91dac0ac92b098f50a2e9c2c50b. Final runtime change 84f9f1fd68249496ba97e9a4c67f62324762d300. This report is a subsequent documentation commit.

| Gate | Result | Evidence and limits |
|---|---|---|
| Local baseline | PASS | macOS arm64, Python 3.12.7, offscreen Qt, engineering venv. 260 tests and 38 subtests passed in 78.23 s. pip check clean. Targeted repository hygiene scan reported zero findings. |
| Baseline workflows | PASS | GitHub reported success for all eight push workflows at the initial SHA. Workflow success alone does not qualify optional dispatch jobs. |
| Initial Linux ONNX comparison | PASS | [Same-SHA evidence](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49114390392). Tiny and Small each passed 15 Qt controls. Min and median paired IoU were 1 for both. Sampled ONNX RSS was 1642213376 / 1677287424 bytes versus torch 948699136 / 963870720 bytes. These samples do not measure the peak of a process tree. |
| Preprocessing regression | PASS | One added test checks three distinct channels against the original float resize and normalization. Four ONNX contract tests passed. Previous implementation allocated a full RGB float image and stacked intermediate planes. The new implementation converts one plane at a time and normalizes in the output tensor. Separate processes on the same 3200×2400 Mandelbrot fixture recorded peak RSS 362577920 and 337559552 bytes. Tensor SHA-256 f5c853e10e6a250a223d9b9357feae173441c5650959e233bbf0587939622c69 matched. |
| Initial packaging and training smoke | PASS | [CI and downloadable engineering artifacts](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49114390362). macOS Actions archive 108748035 bytes, SHA-256 18207fdfe19de022912026b970e1d27a71596500a8602ea6c7155716d59fbd34. Windows archive 126828786 bytes, SHA-256 550bfbc36b31cd07b6182ac363050eb68ac094d12fd1c0aa6beb935abf6133ed. Digests are GitHub artifact metadata. |
| Native and frozen actual ONNX | IMPLEMENTED / NOT EXECUTED | Dispatch requires documented approval to publish model packs. Push packaging opens the frozen window and checks runtime dependencies. |
| Overall release | BLOCKED | Final runtime CI was in progress at report capture. Full inference RSS improvement, stress and leak measurements, business E2E, visual and native COCO matrices, downstream CVAT, independent benchmark, physical UAT, distribution security and LIVE acceptance remain unqualified. |

The engineering build artifacts belong to the initial SHA. A new release requires checking the updated source workflows and measuring the complete worker under representative load.
