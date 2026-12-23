# Changelog

## Unreleased

- Added persistent SQLite schema migration history and a read-only schema status endpoint.
- Added automated tests for migration history persistence and API visibility.
- Added authenticated Prometheus-compatible HTTP request counters and latency histograms, with bounded route-template labels.
- Added tests for metric exposition, histogram buckets and path-identifier privacy.

## Unreleased

- Added verified SQLite restore with integrity and foreign-key checks, schema compatibility validation, temporary-copy verification and atomic replacement.
- Added a confirmation-gated Windows PowerShell restore script and automated restore tests.

## 0.3.0 — 2026-12-23

- Added SQLite persistence for research notes, digital-twin state/history, agent tasks, workflows and audit events.
- Added sequential multi-step agent workflows with per-tool approval checks and durable history.
- Added local echo, loopback-only Ollama and optional OpenAI Responses API providers.
- Added pure-Python quantum statevector simulation for up to 12 qubits and ideal Mach-Zehnder photonic simulation.
- Added DNA sequence, EEG band-power, IoT telemetry, spatial transform, circular orbit, LIF neuron and XRD d-spacing research modules.
- Added bounded robot motion simulation and static AST-based defensive source code audit.
- Added bearer-token API protection, configurable rate limiting and browser security headers.
- Added Windows setup/run/test/backup scripts and hardened Docker Compose deployment.
- Added CI validation for Python 3.11–3.13, Windows PowerShell and Docker image builds.

## Unreleased
- Added a SQLite-backed durable agent queue with transactional claims, cancellation and failed-task retry.
