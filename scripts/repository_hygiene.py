"""Check committed Git tree, not local ignored workspaces. No secret values in output."""
from __future__ import annotations

import subprocess
from pathlib import PurePosixPath

MAX_BLOB = 10 * 1024 * 1024
BANNED_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", "site-packages", ".mlf-workspace"}
BANNED_ROOTS = {"qualification", "models", "workspaces", "build", "dist", "htmlcov"}
BANNED_SUFFIXES = (".sqlite3", ".sqlite3-wal", ".sqlite3-shm", ".db", ".db-wal", ".db-shm", ".pyc", ".pyo", ".pyd", ".pt", ".pth", ".onnx", ".safetensors", ".ckpt", ".gguf", ".pkl", ".pickle", ".pem", ".key", ".p12", ".pfx")
# Targeted indicators only; not an exhaustive secrets scanner or history audit.
SECRET_PATTERN = r'-----BEGIN (RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[A-Z0-9]{16}'

def violations(path: str, size: int, mode: str = "100644") -> list[str]:
    parts = PurePosixPath(path).parts
    lowered = tuple(part.lower() for part in parts)
    name = lowered[-1]
    reasons = []
    if any(part in BANNED_DIRS or part.startswith(".venv-") or part.endswith(".egg-info") for part in lowered[:-1]):
        reasons.append("local environment/cache")
    if lowered[0] in BANNED_ROOTS:
        reasons.append("local artifact directory")
    if name.endswith(BANNED_SUFFIXES) or name in {".ds_store", ".coverage", "pyvenv.cfg", "credentials.json", "secrets.json"}:
        reasons.append("local binary/database/credential artifact")
    if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
        reasons.append("environment secrets")
    if size > MAX_BLOB:
        reasons.append("blob exceeds 10 MiB; explicit review required")
    if mode == "120000":
        reasons.append("tracked symlink requires explicit review")
    return reasons

def inspect(ref="HEAD") -> list[tuple[str, str]]:
    result = subprocess.run(["git", "ls-tree", "-r", "-z", "-l", ref], check=True, capture_output=True)
    findings = []
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, kind, _sha, size = header.decode("ascii").split()
        path = raw_path.decode("utf-8", errors="backslashreplace")
        if kind != "blob":
            findings.append((path, "unexpected non-blob entry"))
            continue
        findings.extend((path, reason) for reason in violations(path, int(size), mode))
    scan = subprocess.run(["git", "grep", "-I", "-l", "-E", "-e", SECRET_PATTERN, ref, "--"], capture_output=True)
    if scan.returncode not in (0, 1):
        raise RuntimeError("targeted secret indicator scan failed")
    for path in scan.stdout.decode("utf-8", errors="backslashreplace").splitlines():
        findings.append((path, "possible secret indicator; inspect privately"))
    return findings

def main():
    findings = inspect()
    for path, reason in findings:
        print(f"{reason}: {path!r}")
    print(f"Repository hygiene: {len(findings)} finding(s). Targeted scan only; history not scanned.")
    return int(bool(findings))

if __name__ == "__main__":
    raise SystemExit(main())
