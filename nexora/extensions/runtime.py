"""Run signed extensions in a constrained OCI container (Docker or Podman).

Extensions receive no network, host filesystem, hardware transport or secrets.
Optional capabilities are mediated by a bounded host-side JSON-lines broker.
The OCI runtime and host kernel remain part of the trusted computing base.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4

from nexora.extensions.manifest import validate_manifest, verify_ed25519_signature
from nexora.extensions.broker import dispatch_capability, validate_grants

_MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
_MAX_ARTIFACT_FILES = 1000
_MAX_INPUT_BYTES = 64 * 1024
_MAX_OUTPUT_BYTES = 1024 * 1024
_MAX_RPC_LINE = 1024 * 1024
_MAX_RPC_TOTAL = 2 * 1024 * 1024
_MAX_RPC_CALLS = 50
_IMAGE = re.compile(r"^[A-Za-z0-9./:_-]+@sha256:[a-f0-9]{64}$")

_SDK_SOURCE = r'''"""Injected NEXORA-X extension SDK. Use get_payload(), call(), and finish()."""
import json
import sys
import uuid

_context = None


def _read():
    line = sys.stdin.readline()
    if not line:
        raise RuntimeError("NEXORA-X broker stream closed")
    try:
        value = json.loads(line)
    except json.JSONDecodeError:
        raise RuntimeError("NEXORA-X broker returned invalid JSON") from None
    if not isinstance(value, dict):
        raise RuntimeError("NEXORA-X broker returned an invalid message")
    return value


def _initialize():
    global _context
    if _context is None:
        message = _read()
        if message.get("type") != "initialize":
            raise RuntimeError("NEXORA-X broker initialization message missing")
        _context = message
    return _context


def get_payload():
    return _initialize().get("payload", {})


def capabilities():
    return list(_initialize().get("capabilities", []))


def call(method, params=None):
    _initialize()
    if not isinstance(method, str) or not method:
        raise ValueError("method must be a non-empty string")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    request_id = uuid.uuid4().hex
    message = {"type": "capability_request", "id": request_id,
               "method": method, "params": params}
    sys.stdout.write(json.dumps(message, allow_nan=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    response = _read()
    if response.get("type") != "capability_response" or response.get("id") != request_id:
        raise RuntimeError("NEXORA-X broker response did not match the request")
    if not response.get("ok"):
        error = response.get("error", {})
        raise RuntimeError(str(error.get("message", "capability request denied")))
    return response.get("result")


def finish(result):
    _initialize()
    if not isinstance(result, dict):
        raise ValueError("extension result must be a JSON object")
    sys.stdout.write(json.dumps({"type": "result", "result": result},
                                allow_nan=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
'''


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


def _container_command(runtime: str, image: str, root: Path, entry: PurePosixPath,
                       container_name: str) -> list[str]:
    return [
        runtime, "run", "--rm", "--interactive", "--name", container_name,
        "--pull=never", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--pids-limit", "64",
        "--memory", "256m", "--memory-swap", "256m", "--cpus", "1.0",
        "--user", "65534:65534", "--workdir", "/tmp",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--mount", f"type=bind,src={root},dst=/extension,readonly",
        image, "python", "-I", "-c",
        "import runpy,sys;sys.path.insert(0,'/extension');runpy.run_path('/extension/" + entry.as_posix() + "',run_name='__main__')",
    ]


def _run_brokered(command: list[str], *, payload: dict[str, Any],
                  granted_capabilities: list[str], owner_id: str | None,
                  workspace_id: str | None, timeout_seconds: int) -> dict[str, Any]:
    messages: queue.Queue[Any] = queue.Queue()
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
        bufsize=1, shell=False,
    )

    def _read_stdout() -> None:
        assert process.stdout is not None
        while True:
            line = process.stdout.readline(_MAX_RPC_LINE + 1)
            if not line:
                messages.put(None)
                return
            if len(line.encode("utf-8")) > _MAX_RPC_LINE or not line.endswith("\n"):
                messages.put({"protocol_error": "extension RPC line exceeds 1 MiB or is not newline terminated"})
                return
            messages.put(line)

    reader = threading.Thread(target=_read_stdout, daemon=True)
    reader.start()
    assert process.stdin is not None
    init = {"type": "initialize", "payload": payload,
            "capabilities": granted_capabilities}
    process.stdin.write(json.dumps(init, allow_nan=False, separators=(",", ":")) + "\n")
    process.stdin.flush()

    deadline = time.monotonic() + timeout_seconds
    total_output = 0
    calls = 0
    hardware_approval_requests = 0
    total_broker_output = 0
    final_result: dict[str, Any] | None = None
    try:
        while final_result is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("extension execution exceeded its time limit")
            try:
                message = messages.get(timeout=min(0.2, remaining))
            except queue.Empty:
                if process.poll() is not None:
                    break
                continue
            if message is None:
                break
            if isinstance(message, dict) and "protocol_error" in message:
                raise RuntimeError(message["protocol_error"])
            total_output += len(message.encode("utf-8"))
            if total_output > _MAX_RPC_TOTAL:
                raise RuntimeError("extension RPC output exceeds 2 MiB")
            try:
                data = json.loads(message)
            except json.JSONDecodeError:
                raise ValueError("extension wrote non-protocol data to stdout; use nexora_sdk.finish()") from None
            if not isinstance(data, dict):
                raise ValueError("extension protocol message must be a JSON object")

            if data.get("type") == "capability_request":
                calls += 1
                if calls > _MAX_RPC_CALLS:
                    raise RuntimeError("extension exceeded the 50-call capability limit")
                request_id = data.get("id")
                method = data.get("method")
                params = data.get("params", {})
                if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
                    raise ValueError("extension capability request has an invalid id")
                if method == "hardware.request_write_approval":
                    hardware_approval_requests += 1
                    if hardware_approval_requests > 1:
                        response = {"type": "capability_response", "id": request_id,
                                    "ok": False, "error": {
                                        "error_type": "RateLimitExceeded",
                                        "message": "only one hardware approval request is allowed per extension run",
                                    }}
                        encoded = json.dumps(response, allow_nan=False, separators=(",", ":"))
                        process.stdin.write(encoded + "\\n")
                        process.stdin.flush()
                        continue
                try:
                    result = dispatch_capability(
                        method, params, granted_capabilities=granted_capabilities,
                        owner_id=owner_id, workspace_id=workspace_id,
                    )
                    response = {"type": "capability_response", "id": request_id,
                                "ok": True, "result": result}
                except Exception as exc:
                    response = {"type": "capability_response", "id": request_id,
                                "ok": False, "error": {
                                    "error_type": type(exc).__name__,
                                    "message": str(exc)[:500],
                                }}
                encoded = json.dumps(response, allow_nan=False, separators=(",", ":"))
                encoded_size = len(encoded.encode("utf-8"))
                total_broker_output += encoded_size
                if encoded_size > _MAX_RPC_LINE:
                    raise RuntimeError("capability broker response exceeds 1 MiB")
                if total_broker_output > _MAX_RPC_TOTAL:
                    raise RuntimeError("total capability broker responses exceed 2 MiB")
                process.stdin.write(encoded + "\n")
                process.stdin.flush()
                continue

            if data.get("type") == "result":
                result = data.get("result")
                if not isinstance(result, dict):
                    raise ValueError("extension result must be a JSON object")
                final_result = result
                break

            raise ValueError("extension sent an unsupported broker protocol message")

        if final_result is None:
            raise RuntimeError("extension exited without calling nexora_sdk.finish()")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("extension execution exceeded its time limit")
        return_code = process.wait(timeout=remaining)
        reader.join(timeout=1)
        while not messages.empty():
            extra = messages.get_nowait()
            if extra is not None:
                raise ValueError("extension wrote additional data after its final result")
        if return_code != 0:
            raise RuntimeError(f"extension process failed with exit code {return_code}")
        if len(json.dumps(final_result, allow_nan=False).encode("utf-8")) > _MAX_OUTPUT_BYTES:
            raise RuntimeError("extension result exceeds 1 MiB")
        return final_result
    except subprocess.TimeoutExpired:
        raise TimeoutError("extension execution exceeded its time limit") from None
    finally:
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=5)
        except Exception:
            pass
        if process.stdin:
            process.stdin.close()
        if process.stdout:
            process.stdout.close()


def run_extension(manifest: dict[str, Any], artifact_root: str | Path,
                  payload: dict[str, Any], *, public_key_b64: str | None = None,
                  timeout_seconds: int = 15,
                  granted_capabilities: list[str] | None = None,
                  owner_id: str | None = None,
                  workspace_id: str | None = None) -> dict[str, Any]:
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

    grants = validate_grants(
        normalized["capabilities"], granted_capabilities,
        owner_id=owner_id, workspace_id=workspace_id,
    )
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
    temp_context = tempfile.TemporaryDirectory(prefix="nexora-extension-") if grants else None
    staged_root = root
    if grants:
        staged_root = Path(temp_context.name) / "artifact"
        try:
            shutil.copytree(root, staged_root, symlinks=True)
            if artifact_digest(staged_root) != normalized["artifact_sha256"]:
                raise PermissionError("staged extension artifact does not match its signed manifest")
            sdk_path = staged_root / "nexora_sdk.py"
            if sdk_path.exists():
                raise ValueError("nexora_sdk.py is a reserved extension artifact filename")
            sdk_path.write_text(_SDK_SOURCE, encoding="utf-8")
            if "," in str(staged_root):
                raise ValueError("staged extension path must not contain commas")
        except Exception:
            temp_context.cleanup()
            raise

    command = _container_command(runtime, image, staged_root, entry, container_name)
    try:
        if grants:
            result = _run_brokered(
                command, payload=payload, granted_capabilities=grants,
                owner_id=owner_id, workspace_id=workspace_id,
                timeout_seconds=timeout_seconds,
            )
            broker_status = "stdio-jsonl"
        else:
            completed = subprocess.run(
                command, input=input_data, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=timeout_seconds,
                check=False, shell=False,
            )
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
            broker_status = "disabled"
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
        if temp_context is not None:
            temp_context.cleanup()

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
            "capability_broker": broker_status,
            "granted_capabilities": grants,
        },
        "limitations": [
            "The OCI runtime and host kernel remain part of the trusted computing base.",
            "The extension receives only the explicitly granted host-broker methods; no raw hardware, network socket, host file or credential access is provided.",
            "Physical writes and arbitrary outbound network access are intentionally unavailable through the extension broker.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a signed NEXORA-X extension in an OCI sandbox")
    parser.add_argument("--manifest", required=True, help="Path to signed JSON manifest")
    parser.add_argument("--artifact-root", required=True, help="Directory containing the extension files")
    parser.add_argument("--timeout", type=int, default=15)
    parser.add_argument("--grant", action="append", default=[],
                        choices=["read:knowledge", "write:knowledge", "read:research",
                                 "read:hardware", "ai:inference", "simulation:run",
                                 "write:hardware", "network:outbound"],
                        help="Explicitly grant one declared capability; may be repeated")
    parser.add_argument("--owner-id", default=None, help="User owner ID for knowledge capabilities")
    parser.add_argument("--workspace-id", default=None, help="Workspace ID for research/hardware capabilities")
    args = parser.parse_args()
    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        raw_input = sys.stdin.buffer.read(_MAX_INPUT_BYTES + 1)
        if len(raw_input) > _MAX_INPUT_BYTES:
            raise ValueError("extension input exceeds 64 KiB")
        payload = json.loads(raw_input.decode("utf-8"))
        result = run_extension(
            manifest, args.artifact_root, payload, timeout_seconds=args.timeout,
            granted_capabilities=args.grant, owner_id=args.owner_id,
            workspace_id=args.workspace_id,
        )
        print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
