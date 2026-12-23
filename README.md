# NEXORA-X

**The Future Technology Research & Development Ecosystem (2026–2036)**

Created by **Mani Thrissur 48** · GitHub: [@LiveMedia48](https://github.com/LiveMedia48)

NEXORA-X is a modular platform for researching and integrating emerging technologies: AI, AGI research, autonomous agents, robotics, quantum computing, cybersecurity, biotechnology, spatial computing, digital twins, brain-computer interfaces, edge AI/IoT, advanced materials, future energy, space technology and advanced computing.

 > **Status: Working modular prototype (v0.1.0).** The repository now includes a runnable FastAPI backend, browser dashboard, SQLite storage, optional AI provider adapter, digital-twin state engine, defensive baseline checks, software-only robotics/quantum demos, automated tests and CI. This is not yet a production-ready, fully integrated 2026–2036 ecosystem; roadmap entries are not claims that external hardware or services are connected.

## Current features

- Browser control dashboard at `http://127.0.0.1:8000/dashboard`.
- SQLite persistence for research notes and digital-twin snapshots.
- Local AI demo provider; optional OpenAI Responses API adapter using the operator's own `OPENAI_API_KEY`.
- Digital-twin state API, defensive configuration baseline checks, robot command simulator and quantum gate-sequence validator.
- Dockerfile and GitHub Actions CI workflow.

- FastAPI service with root and health endpoints.
- Technology capability catalog: `GET /api/v1/capabilities`.
- Environment-based configuration.
- No API key required to run the local foundation.
- Automated API smoke tests and secret-safe Git configuration.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) for the exact boundary between implemented features and roadmap items.

## Planned technology domains

AI and AGI research · Agent orchestration · Robotics and Physical AI · Quantum computing · Defensive cybersecurity · Biotechnology and Bio-AI · Spatial computing/XR · Digital twins · Brain-computer interfaces · Edge AI and IoT · Nanotechnology and advanced materials · Future energy · Space technology · Neuromorphic and photonic computing.

These areas will be implemented incrementally. Hardware-dependent and provider-dependent capabilities require their respective devices, drivers, SDKs, accounts, permissions or services.

## Requirements

- Python 3.11+
- Internet access to install packages and to use optional external integrations

## Run on Windows (PowerShell)

```powershell
git clone https://github.com/LiveMedia48/NEXORA-X-.git
cd NEXORA-X-
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn nexora.main:app --reload
```

Open:
- API: http://127.0.0.1:8000
- Dashboard: http://127.0.0.1:8000/dashboard
- Interactive API documentation: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health
- Capability catalog: http://127.0.0.1:8000/api/v1/capabilities

Run tests:

```powershell
pytest
```

## API keys and external services

The local foundation runs without API keys or paid subscriptions. When an optional module uses an external AI provider, cloud platform, database, robot, XR/BCI device or other service, each installer/developer must provide their **own** API keys, tokens, account credentials, database connection details, hardware drivers/SDKs and permissions as applicable.

Each integration must document its exact environment-variable names and setup requirements. Use `.env.example` as a template and store real values only in your local, untracked `.env` file. Never commit secrets, expose private keys in frontend code, or print credentials in logs.

## Security principles

- Least-privilege permissions for agents and integrations.
- No embedded personal API keys or default secrets.
- Validate inputs and audit security-relevant actions.
- Clearly label experimental and simulated capabilities.
- Require explicit operator approval and safety controls before autonomous actions can affect real-world devices.

## License

Licensed under **GNU Affero General Public License v3.0 only (AGPL-3.0-only)**. See [LICENSE](LICENSE).

Copyright © 2026 Mani Thrissur 48. All rights reserved except for rights expressly granted under the license. The software license does not automatically grant rights to use project names, logos or trademarks.

## Contributions

Contributions are welcome under AGPL-3.0-only. Do not submit API keys, passwords, access tokens, private datasets or confidential material.
