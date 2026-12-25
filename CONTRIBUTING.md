# Contributing to NEXORA-X

Contributions are welcome under AGPL-3.0-only.

## Development setup

Windows PowerShell:

```powershell
git clone https://github.com/LiveMedia48/NEXORA-X-.git
cd NEXORA-X-
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\setup.ps1
```

Run tests:

```powershell
.\scripts\test.ps1
```

## Contribution requirements

- Keep modules deterministic and testable without paid services.
- Validate external input and set explicit size/range limits.
- Never execute user-supplied source code as part of static analysis.
- Use allow-listed agent tools and least-privilege permissions.
- Require explicit approval for actions with operational side effects.
- Mark simulated behavior clearly; do not imply physical hardware connectivity.
- Add tests for successful behavior, invalid input and permission boundaries.
- Update README/API documentation and implementation status when behavior changes.
- Never commit .env, API keys, passwords, access tokens, production data or private datasets.

## Pull requests

1. Describe the behavior and affected modules.
2. Link relevant issues, if any.
3. Include tests and documentation updates.
4. Confirm that CI passes on supported Python versions and Windows.
5. Keep changes focused; avoid unrelated formatting or generated artifacts.