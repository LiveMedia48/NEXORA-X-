# OCI extension sandbox

The optional `nexora-extension-run` command executes a signed Python
extension in a separate Docker/Podman container. The host requires an OCI
runtime and a preloaded image pinned by digest.

Required environment:

- `NEXORA_EXTENSION_SANDBOX_IMAGE`: image reference ending in
  `@sha256:<64 lowercase hex characters>`.
- `NEXORA_EXTENSION_TRUSTED_PUBLIC_KEY`: base64-encoded Ed25519 public key.
- `NEXORA_OCI_RUNTIME`: `docker` (default) or `podman`.

The artifact directory is mounted read-only. The container uses no network,
no Linux capabilities, no privilege escalation, a read-only root filesystem,
a small no-exec temporary filesystem, an unprivileged UID, memory/CPU/PID
limits and a bounded wall-clock timeout. The image is not pulled automatically.

The signed manifest covers a deterministic SHA-256 digest of the artifact
files (relative path + NUL + bytes + NUL, sorted by relative path); a root
`manifest.json` file is excluded from that digest. The manifest entrypoint must
be a relative `.py` file within the artifact directory. The extension reads
one JSON object from stdin and must write one JSON object to stdout.

This first runner intentionally exposes no NEXORA-X API, network, hardware,
host files or credentials. Manifest capability labels are not yet connected to
a capability broker. The OCI runtime and host kernel remain trusted; container
isolation is not a formal guarantee against kernel vulnerabilities. Vendor
hardware drivers that run in-process are not automatically sandboxed by this
command.
