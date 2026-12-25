# NEXORA-X Hardware Agent Architecture

Hardware remains local to the computer physically connected to it. A client may report capability identifiers but does not grant the server direct USB, Bluetooth, MIDI, audio, camera, HDMI-capture or industrial-bus access. A future hardware agent must use signed adapter manifests, device allowlists, least-privilege OS permissions, local approval for physical writes, audit logging and fail-safe disconnect behavior.

The initial distributed node agent reports host telemetry only. It does not enumerate devices or execute remote commands. Existing nexora/hardware discovery and qualification modules must be integrated through separately reviewed adapters.
