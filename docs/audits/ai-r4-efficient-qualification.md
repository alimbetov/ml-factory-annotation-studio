# R4.4B–R4.8 partial implementation

Previous SHA 34e96b5: classical CPU Linux/macOS pass, Windows pip check failed
because runner pipx depends on filelock>=4.2. Isolate all three runners in venv;
do not suppress pip check. Fresh SHA evidence required.

EfficientSAM FP32 and INT8 use pinned SHA-256 from the OpenCV Model Zoo:
https://huggingface.co/opencv/image_segmentation_efficientsam
Graph signature and prompt labels based on upstream efficientSAM.py/demo.py.
ORT 1.23.2 CPU is a candidate until actual graph execution; INT8 compatibility
is not assumed. Full graph inference on every prompt, no embedding cache claim.
Six slots including box corners. Positive/negative consistency is fail-closed.
No automatic runtime network calls. Explicit download hashes before publication.

UI extends existing SAM process and proposal preview with GrabCut and two
experimental EfficientSAM engines. No separate GUI runtime. Weight verification
button hashes in job worker; no integrated download/removal or full model manager.
Prompt capacity checked before inference; UI capability gating pending.
MobileSAM remains disabled pending pinned weights/runtime qualification.
Watershed returns parts and unresolved pixels for manual review; no automatic
publication or topology-preservation claim. Morphology remains explicit.
Actual paired 10-image smoke measures complete prompt time and pair IoU, not
reference accuracy. COCO archive equality and stale proposal rejection exercised
by script; no claim before CI. 200-image benchmark, box/negative inference cases,
actual Qt parity for new engines, process-level RSS, full SBOM, and macOS/Windows
ONNX qualification remain open.

Install optional runtime: python -m pip install -r backend/requirements-onnx.txt
Download: python -m scripts.download_efficient_weights efficientsam-fp32 ~/MLF_Models
Repeat for efficientsam-int8. GrabCut requires requirements-opencv.txt.
