# Desktop Pilot — source-based local installation

This is a pilot, not a signed native installer or production acceptance. Use the feature branch only; back up existing data before schema migration (SQLite v6). The default launcher opens the Client Shell in ~/MLF_Client_Mock_R1 (override with --client-workspace or MLF_CLIENT_WORKSPACE). The legacy diagnostic editor is separate (launch with --legacy-editor; default ~/MLF_Annotation_Pilot). The models are stored in ~/MLF_Models. No server is needed. SQLite backups remain self-contained.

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

## Local video prerequisites

Install matching `ffmpeg` and `ffprobe` binaries and put them on PATH (`brew install ffmpeg` on macOS; `sudo apt-get install ffmpeg` on Ubuntu). They are not bundled with the pilot; inspect the licenses of the build before distribution. Use «Импортировать видео», choose a file and a whole-second interval. The pilot handles MP4/MOV H.264 and AVI MJPEG, up to 256 MiB and 10 minutes, at most 12 MP, 18,000 scanned frames and 300 selected frames; the first stream and SAR 1:1 are required. Original video and PTS lineage are stored in the workspace backup. Missing/nonmonotonic/mismatched PTS fail closed. The full video player, stream selector, other codecs and crash recovery remain open.

## Client Shell acceptance
Open the login screen, Connection Settings and select a synthetic MOCK user/project. LIVE login remains unavailable. Keep workspaces separate; no automatic migration of legacy data.

## Legacy diagnostic acceptance
For the following standalone editor steps use `python3.12 scripts/desktop_pilot.py --launch --legacy-editor` (Windows: `py -3.12`).
1. Use the demo or public Smoke Dataset, not private production images.
2. Import PNG/JPEG, prepare with draggable crop and preview, commit child.
3. Add class name and supercategory. Categories are append-only with stable IDs.
4. Select Tiny/Small, point +/− or box, predict/refine, accept draft, edit and save.
5. Approve locally. Batch generates five orthogonal variants; additional eight operations are individually available in parameter dialog. Resize conservatively rejects any non-reversible raster result; crop rejects visible fragments below explicit threshold and empty output; color/noise keep geometry unchanged. 
6. Review each derived image, export COCO and inspect archive. Local Mock is not LIVE.
7. Backup via UI, restore to fresh workspace when needed. Do not delete BLOBs.

Open: real Qt workflow acceptance, physical Mac/Windows pilot, installer/SBOM/signing, full PRE profiles, full Video Studio/LIVE, downstream CVAT, full CAS cutover. No claim of actual installation on user's computer.
