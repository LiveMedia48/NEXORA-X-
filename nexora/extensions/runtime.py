"""Run signed extensions in a constrained OCI container (Docker or Podman).

This runner deliberately grants no network, hardware, host filesystem or secret
access. It is a minimal isolated execution contract, not a complete capability
broker or a defence against OCI/kernel vulnerabilities.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from nexora.extensions.manifest import validate_manifest, verify_ed25519_signature

_MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
_MAX_ARTIFACT_FILES = 1000
_MAX_INPUT_BYTES = 64 * 1024
_MAX_OUTPUT_BYTES = 1024 * 1024
_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-f0-9]{64}$")


def artifact_digest(root: Path) -> str:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("extension artifact root must be a directory")
    files = []
    total = 0
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("extension artifacts must not contain symbolic links")
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "manifest.json":
            continue
        files.append((relative, path))
        if len(files) > _MAX_ARTIFACT_FILES:
            raise ValueError("extension artifact contains too many files")
        total += path.stat().st_size
        if total > _MAX_ARTIFACT_BYTES:
            raise ValueError("extension artifact exceeds 50 MiB")
    digest = hashlib.sha256()
    for relative, path in sorted(files, key=lambda item: item[0]):
        digest.update(relative.encode("utf-8") + b"\0")
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def run_extension(manifest: dict[str, Any], artifact_root: str | Path,
                  payload: dict[str, Any], *, public_key_b64: str | None = None,
                  timeout_seconds: int = 15) -> dict[str, Any]:
    normalized = validate_manifest(manifest)
    key = public_key_b64 or os.getenv("NEXORA_EXTENSION_TRUSTED_PUBLIC_KEY", "")
    if not key or not verify_ed25519_signature(manifest, key):
        raise PermissionError("extension signature verification failed")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 30:
        raise ValueError("timeout_seconds must be between 1 and 30")
    if not isinstance(payload, dict):
        raise ValueError("extension input must be a JSON object")
    input_data = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(input_data) > _MAX_INPUT_BYTES:
        raise ValueError("extension input exceeds 64 KiB")

    root = Path(artifact_root).resolve(strict=True)
    if "," in str(root):
        raise ValueError("artifact root path must not contain commas")
    digest = artifact_digest(root)
    if digest != normalized["artifact_sha256"]:
        raise PermissionError("extension artifact SHA-256 does not match its signed manifest")
    entry = PurePosixPath(manifest["entrypoint"])
    if entry.is_absolute() or any(part in {"", ".", ".."} for part in entry.parts) or entry.suffix != ".py":
        raise ValueError("extension entrypoint must be a safe relative Python file")
    entry_path = root.joinpath(*entry.parts).resolve(strict=True)
    if root not in entry_path.parents or not entry_path.is_file():
        raise ValueError("extension entrypoint is outside the artifact root or missing")

    runtime_name = os.getenv("NEXORA_OCI_RUNTIME", "docker").strip().lower()
    if runtime_name not in {"docker", "podman"}:
        raise ValueError("NEXORA_OCI_RUNTIME must be docker or podman")
    runtime = shutil.which(runtime_name)
    if not runtime:
        raise RuntimeError("configured OCI runtime executable is not installed")
    image = os.getenv("NEXORA_EXTENSION_SANDBOX_IMAGE", "").strip()
    if not _IMAGE.fullmatch(image):
        raise RuntimeError("NEXORA_EXTENSION_SANDBOX_IMAGE must be pinned by sha256 digest")

    container_name = "nexora-ext-" + uuid4().hex[:20]
    command = [
        runtime, "run", "--rm", "--interactive", "--name", container_name,
        "--pull=never", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--pids-limit", "64",
        "--memory", "256m", "--memory-swap", "256m", "--cpus", "1.0",
        "--user", "65534:65534", "--workdir", "/tmp",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--mount", f"type=bind,src={root},dst=/extension,readonly",
        image, "python", "-I", "/extension/" + entry.as_posix(),
    ]
    try:
        completed = subprocess.run(
            command, input=input_data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=timeout_seconds, check=False, shell=False,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError("extension execution exceeded its time limit") from None
    finally:
        # --rm handles normal exit; this also removes a container after CLI timeout.
        try:
            subprocess.run([runtime, "rm", "-f", container_name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, check=False, shell=False)
        except Exception:
            pass
    if len(completed.stdout) > _MAX_OUTPUT_BYTES:
        raise RuntimeError("extension output exceeds 1 MiB")
    if completed.returncode != 0:
        raise RuntimeError(f"extension process failed with exit code {completed.returncode}")
    try:
        result = json.loads(completed.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("extension must write exactly one JSON result to stdout") from None
    if not isinstance(result, dict):
        raise ValueError("extension result must be a JSON object")
    return {
        "extension_id": normalized["extension_id"],
        "version": normalized["version"],
        "status": "completed",
        "result": result,
        "sandbox": {
            "runtime": runtime_name, "image": image,
            "network": "disabled", "filesystem": "read_only_except_tmpfs",
            "capabilities": "dropped", "privilege_escalation": "disabled",
            "timeout_seconds": timeout_seconds,
        },
        "limitations": [
            "The OCI runtime and host kernel remain part of the trusted computing base.",
            "No NEXORA-X API, hardware, network, host files or credentials are mounted or exposed.",
            "Manifest capabilities are metadata only in this runner; no capability broker is implemented.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a signed NEXORA-X extension in an OCI sandbox")
    parser.add_argument("--manifest", required=True, help="Path to signed JSON manifest")
    parser.add_argument("--artifact-root", required=True, help="Directory containing the extension files")
    parser.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args()
    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        raw_input = sys.stdin.buffer.read(_MAX_INPUT_BYTES + 1)
        if len(raw_input) > _MAX_INPUT_BYTES:
            raise ValueError("extension input exceeds 64 KiB")
        payload = json.loads(raw_input.decode("utf-8"))
        result = run_extension(manifest, args.artifact_root, payload,
                               timeout_seconds=args.timeout)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
