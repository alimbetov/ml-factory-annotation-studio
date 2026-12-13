"""Copy the pinned public sample bytes from an installed scikit-image package.

Install separately: python -m pip install scikit-image==0.26.0
Does not require Studio dependencies, model weights, or internet after installation.
"""
import argparse
import hashlib
import importlib.metadata
import json
from importlib.resources import files
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/fixtures/sam-smoke-v1/manifest.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if importlib.metadata.version("scikit-image") != "0.26.0":
        raise SystemExit("Install exactly scikit-image==0.26.0")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    source = files("skimage.data")
    payload = {}
    for record in manifest["images"]:
        name = record["file"]
        if Path(name).name != name:
            raise ValueError("Invalid fixture name")
        content = source.joinpath(name).read_bytes()
        if hashlib.sha256(content).hexdigest() != record["sha256"]:
            raise ValueError(f"Fixture checksum mismatch: {name}")
        payload[name] = content
    destination = args.destination
    destination.mkdir(parents=True, exist_ok=False)
    images = destination / "images"
    images.mkdir()
    for name, content in payload.items():
        (images / name).write_bytes(content)
    (destination / "manifest.json").write_bytes(MANIFEST.read_bytes())
    print(f"Verified and copied {len(payload)} images to {destination}")


if __name__ == "__main__":
    main()
