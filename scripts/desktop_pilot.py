"""Source-based desktop pilot setup; explicit network setup, offline launch."""
from __future__ import annotations
import argparse
import os
import platform
from pathlib import Path
import subprocess
import sys
import venv

ROOT=Path(__file__).resolve().parents[1]
VENV=ROOT/".venv-pilot"
VENV_ONNX=ROOT/".venv-pilot-onnx"
SAM_REF="2b90b9f5ceec907a1c18123530e92e794ad901a4"

def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--setup",action="store_true")
    mode.add_argument("--launch",action="store_true")
    entry=parser.add_mutually_exclusive_group()
    entry.add_argument("--client-shell",action="store_true",help="Launch the client shell (default; compatibility flag)")
    entry.add_argument("--legacy-editor",action="store_true",help="Launch the legacy standalone diagnostic editor")
    parser.add_argument("--client-workspace",type=Path,help="Separate client shell workspace root")
    parser.add_argument("--onnx",action="store_true",help="Separate torch-free ONNX pilot environment")
    parser.add_argument("--onnx-pack-root",type=Path,help="Explicit local directory with both pinned SAM ONNX packs; setup only")
    parser.add_argument("--sam",action="store_true",help="Explicit optional install/download of both SAM models")
    parser.add_argument("--efficient",action="store_true",help="Explicit optional install/download of both EfficientSAM models")
    parser.add_argument("--workspace",type=Path,help="Legacy editor workspace (requires --legacy-editor)")
    parser.add_argument("--models",type=Path,default=Path.home()/"MLF_Models")
    args=parser.parse_args()
    if sys.version_info[:2]!=(3,12):
        raise SystemExit("Use Python 3.12 for the pilot")
    if (args.client_shell or args.legacy_editor or args.client_workspace or args.workspace) and not args.launch:
        parser.error("Entry point and workspace options require --launch")
    if args.workspace and not args.legacy_editor:
        parser.error("--workspace requires --legacy-editor; use --client-workspace for the client shell")
    if args.client_workspace and args.legacy_editor:
        parser.error("--client-workspace is for the client shell only")
    if (args.sam or args.efficient) and not args.setup:
        parser.error("--sam and --efficient require --setup")
    if args.onnx and args.sam:
        parser.error("ONNX pilot cannot install PyTorch SAM")
    if args.onnx_pack_root and not (args.onnx and args.setup):
        parser.error("--onnx-pack-root requires --setup --onnx")
    runtime=VENV_ONNX if args.onnx else VENV
    py=runtime/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    env=dict(os.environ,MLF_WORKSPACE=str((args.workspace or Path.home()/"MLF_Annotation_Pilot").expanduser().resolve()),
             MLF_MODELS=str(args.models.expanduser().resolve()),SAM2_BUILD_CUDA="0")
    if args.onnx:
        env["MLF_ONNX_ONLY"]="1"
    if args.client_workspace:
        env["MLF_CLIENT_WORKSPACE"]=str(args.client_workspace.expanduser().resolve())
    # Never inherit a CI-only offscreen platform when explicitly launching desktop.
    env.pop("QT_QPA_PLATFORM",None)
    def run(*command):
        subprocess.run([str(py),*command],cwd=ROOT,env=env,check=True)
    if args.setup:
        if platform.system()=="Darwin" and tuple(map(int,platform.mac_ver()[0].split(".")[:2]))<(14,4):
            raise SystemExit("Qt 6.12 requires macOS 14.4 or newer")
        if not py.exists(): venv.EnvBuilder(with_pip=True).create(runtime)
        run("-m","pip","install","--upgrade","pip==26.2","setuptools","wheel")
        run("-m","pip","install","-r","backend/requirements-onnx.txt" if args.efficient or args.onnx else "backend/requirements.txt")
        if args.onnx:
            run("-m","pip","install","opencv-python-headless==4.11.0.86")
            run("-c","import importlib.util; assert all(importlib.util.find_spec(x) is None for x in ('torch','torchvision'))")
            if args.onnx_pack_root:
                root=args.onnx_pack_root.expanduser().resolve()
                for model in ("sam21-tiny-onnx-fp32","sam21-small-onnx-fp32"):
                    run("-c","import sys; from backend.studio.model_manager import install_weights; install_weights(sys.argv[1],sys.argv[2],source=sys.argv[3])",
                        model,env["MLF_MODELS"],str(root/model))
        if args.sam:
            if platform.system()=="Darwin":
                run("-m","pip","install","torch==2.6.0","torchvision==0.21.0")
            else:
                run("-m","pip","install","torch==2.6.0","torchvision==0.21.0","--index-url","https://download.pytorch.org/whl/cpu")
            run("-m","pip","install","--no-build-isolation",f"git+https://github.com/facebookresearch/sam2.git@{SAM_REF}")
            for model in ("tiny","small"):
                run("-m","scripts.download_sam_weights",model,env["MLF_MODELS"])
        if args.efficient:
            for model in ("efficientsam-fp32","efficientsam-int8"):
                run("-m","scripts.download_efficient_weights",model,env["MLF_MODELS"])
        run("-m","pip","check")
        print("Setup complete. Launch separately with --launch (same paths).")
    else:
        if not py.is_file(): raise SystemExit("Run --setup first")
        if args.onnx:
            run("-c","import importlib.util; assert all(importlib.util.find_spec(x) is None for x in ('torch','torchvision'))")
        run("-m", "desktop.app" if args.legacy_editor else "desktop.client_shell")

if __name__=="__main__":
    main()
