# OCI extension sandbox and capability broker

The optional `nexora-extension-run` command executes a signed Python
extension in a separate Docker/Podman container. The host requires an OCI
runtime and a preloaded image pinned by digest.

Required environment:

- `NEXORA_EXTENSION_SANDBOX_IMAGE`: image reference ending in
  `@sha256:<64 lowercase hex characters>`.
- `NEXORA_EXTENSION_TRUSTED_PUBLIC_KEY`: base64-encoded Ed25519 public key.
- `NEXORA_OCI_RUNTIME`: `docker` (default) or `podman`.

The container has no network, no Linux capabilities, no privilege escalation,
a read-only root filesystem, a small no-exec temporary filesystem, an
unprivileged UID, memory/CPU/PID limits and a bounded wall-clock timeout. The
image is not pulled automatically.

The signed manifest covers a deterministic SHA-256 digest of the artifact
files (relative path + NUL + bytes + NUL, sorted by relative path); a root
`manifest.json` file is excluded from that digest. The manifest entrypoint must
be a relative `.py` file within the artifact directory. The artifact is
verified before execution.

## Legacy isolated mode

With no `--grant` arguments, the extension reads one JSON object from stdin
and writes one JSON object to stdout. It receives no NEXORA-X APIs, network,
hardware, host files or credentials.

## Brokered mode

Capabilities are never granted solely because they appear in a signed
manifest. The operator must explicitly pass one or more `--grant` flags, and
each grant must also be declared in that manifest. The runner stages a verified
copy of the artifact, injects the host-owned `nexora_sdk.py` client, and uses a
bounded JSON-lines protocol over the container's standard streams. The SDK
provides:

- `nexora_sdk.get_payload()` — read the original JSON input.
- `nexora_sdk.capabilities()` — list capabilities granted for this run.
- `nexora_sdk.call(method, params)` — request one mediated host operation.
- `nexora_sdk.finish(result)` — return the final JSON object.

Implemented methods and required grants:

| Method | Required grant | Behavior |
|---|---|---|
| `knowledge.recall` | `read:knowledge` | Search the selected user's saved memory |
| `knowledge.remember` | `write:knowledge` | Append a memory record; secret-like metadata is rejected |
| `research.list_sources` | `read:research` | List workspace source metadata |
| `research.get_source` | `read:research` | Read one workspace evidence record |
| `simulation.state_space` | `simulation:run` | Run the bounded, software-only state-space simulator |
| `ai.generate` | `ai:inference` | Generate through the configured provider policy; may incur API charges |
| `hardware.list_devices` | `read:hardware` | List configured workspace device metadata without probing hardware |
| `hardware.request_write_approval` | `write:hardware` | Create a pending two-person approval request for an active, verified workspace operator; never executes the hardware operation |

Example:

```python
import nexora_sdk

payload = nexora_sdk.get_payload()
matches = nexora_sdk.call("knowledge.recall", {
    "query": payload["question"],
    "limit": 5,
})
nexora_sdk.finish({"matches": matches["items"]})
```

Pass grants explicitly, for example `--grant read:knowledge --owner-id user-123 --workspace-id workspace-123`
or `--grant read:research --workspace-id workspace-123`, or
`--grant ai:inference --workspace-id workspace-123`. The IDs are
operator-supplied local context identifiers and are not inferred from the
extension.

`network:outbound` remains unavailable through this broker. The
`write:hardware` grant can only create a pending two-person approval request;
the requester must be an active, verified workspace operator or administrator,
a different workspace administrator must review it, and the approved operation
must still pass the normal execution path. The extension cannot approve or
execute its own request. Outbound network access is not mounted or proxied. Every RPC request is checked against the explicit grant list,
limited to 50 calls, 1 MiB per message and 2 MiB total broker traffic. Extension
input/output and execution time are bounded.

The OCI runtime and host kernel remain part of the trusted computing base.
This is defense-in-depth isolation, not a formal guarantee against kernel or
container-runtime vulnerabilities. Vendor hardware drivers that run in-process
are not automatically sandboxed by this command.
