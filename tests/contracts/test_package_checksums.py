"""Validate actual bytes in an illustrative, synthetic submission fixture."""

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "docs/contracts/examples/minimal-submission"
SCHEMA = ROOT / "docs/contracts/annotation-package-manifest-2.0.0.schema.json"


def validate_fixture_checksums(package):
    """Only the listed byte/size/checksum invariants; no ACL or semantic COCO validation."""
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    expected = {item["path"]: item for item in manifest["files"]}
    if len(expected) != len(manifest["files"]):
        raise ValueError("duplicate payload path")
    for path, item in expected.items():
        content = (package / path).read_bytes()
        if len(content) != item["sizeBytes"] or hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError("payload size/hash mismatch")
    checksum_bytes = (package / "checksums.sha256").read_bytes()
    if b"\r" in checksum_bytes or not checksum_bytes.endswith(b"\n"):
        raise ValueError("incorrect newline")
    lines = checksum_bytes.decode("utf-8").splitlines()
    parsed = [line.split("  ", 1) for line in lines]
    if any(len(entry) != 2 for entry in parsed):
        raise ValueError("checksum format")
    names = [name for _, name in parsed]
    if names != sorted(names, key=lambda name: name.encode("utf-8")) or len(names) != len(set(names)):
        raise ValueError("checksum order or duplicate")
    if set(names) != set(expected) | {"manifest.json"}:
        raise ValueError("checksum file set")
    actual_files = {p.name for p in package.iterdir() if p.is_file()}
    if actual_files != set(names) | {"checksums.sha256"}:
        raise ValueError("unexpected or missing file")
    for digest, name in parsed:
        if hashlib.sha256((package / name).read_bytes()).hexdigest() != digest:
            raise ValueError("checksum mismatch")


class PackageChecksumExamples(unittest.TestCase):
    def test_synthetic_package_schema_and_real_bytes(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
        Draft202012Validator(schema).validate(manifest)
        validate_fixture_checksums(PACKAGE)

    def test_changed_payload_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "package"
            shutil.copytree(PACKAGE, copy)
            with (copy / "annotation.json").open("ab") as file:
                file.write(b" ")
            with self.assertRaisesRegex(ValueError, "payload size/hash mismatch"):
                validate_fixture_checksums(copy)

    def test_manifest_tampering_is_detected_by_checksum_list(self):
        with tempfile.TemporaryDirectory() as temp:
            copy = Path(temp) / "package"
            shutil.copytree(PACKAGE, copy)
            data = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
            data["projectId"] = "different-project"
            (copy / "manifest.json").write_text(json.dumps(data) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                validate_fixture_checksums(copy)


if __name__ == "__main__":
    unittest.main()
