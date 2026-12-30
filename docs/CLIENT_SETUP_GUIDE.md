# NEXORA-X Client Setup

1. Install the package in the client environment: pip install -e .
2. An administrator enrolls the computer using POST /api/v1/distributed/nodes/enroll with node_name, platform, architecture, roles and capabilities.
3. Save the one-time node_token in a secret manager or environment variable named NEXORA_NODE_TOKEN. Never commit it.
4. Set NEXORA_SERVER_URL to the server HTTPS URL (loopback HTTP is allowed only for development).
5. Run nexora-node. It reports host telemetry and reconnects with bounded exponential backoff.

Windows PowerShell: set NEXORA_SERVER_URL and NEXORA_NODE_TOKEN environment variables, then run nexora-node.
Linux: export the same variables, then run nexora-node.

The agent does not expose files, USB, Bluetooth, cameras, audio devices or other hardware. Such access requires a separate local adapter and explicit permissions.
