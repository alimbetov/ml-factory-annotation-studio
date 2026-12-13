# Desktop Pilot — source-based local installation

This is a pilot, not a signed native installer or production acceptance. Use the feature branch only; back up existing data before schema migration (SQLite v5). The default pilot workspace is ~/MLF_Annotation_Pilot, separate from the older workspace. The models are stored in ~/MLF_Models. No server is needed.

## macOS 14.4+ / Linux
Install Python 3.12 and Git. On Ubuntu: sudo apt-get install libegl1 libgl1 libxkbcommon0 libfontconfig1.
From repo root:
    python3.12 scripts/desktop_pilot.py --setup
    python3.12 scripts/desktop_pilot.py --launch

For both local models:
    python3.12 scripts/desktop_pilot.py --setup --sam
    python3.12 scripts/desktop_pilot.py --launch

## Windows PowerShell
Install Python 3.12 and Git. Candidate setup, not Windows-qualified:
    py -3.12 scripts/desktop_pilot.py --setup --sam
    py -3.12 scripts/desktop_pilot.py --launch

Initial installation needs internet and substantial disk space for PyTorch and weights. Manual-only setup does not install torch or download weights. Offline launch never installs dependencies or downloads checkpoints. If setup fails, preserve the error and do not disable checksum validation. Inference is local.

## Pilot acceptance
1. Use the demo or public Smoke Dataset, not private production images.
2. Import PNG/JPEG, prepare with draggable crop and preview, commit child.
3. Add class name and supercategory. Categories are append-only with stable IDs.
4. Select Tiny/Small, point +/− or box, predict/refine, accept draft, edit and save.
5. Approve locally. Batch generates five orthogonal variants; additional eight operations are individually available in parameter dialog. Resize conservatively rejects any non-reversible raster result; crop rejects visible fragments below explicit threshold and empty output; color/noise keep geometry unchanged. 
6. Review each derived image, export COCO and inspect archive. Local Mock is not LIVE.
7. Backup via UI, restore to fresh workspace when needed. Do not delete BLOBs.

Open: real Qt workflow acceptance, physical Mac/Windows pilot, installer/SBOM/signing, full PRE profiles, video/LIVE, downstream CVAT, full CAS cutover. No claim of actual installation on user's computer.
