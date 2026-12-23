# Security policy

## Reporting a vulnerability

Do not publish passwords, API keys, access tokens, private data or a working exploit in a public issue.

If GitHub private vulnerability reporting is enabled for this repository, use the repository's Security → Advisories → Report a vulnerability flow. Otherwise, contact the maintainer through the GitHub profile and request a private disclosure channel.

Include:
- A concise impact description.
- Affected commit, version and deployment mode.
- Reproduction steps that do not expose real credentials or other users' data.
- Suggested mitigation, if known.

Please allow time for investigation and a coordinated fix before public disclosure.

## Security boundaries

- Never commit .env, credentials, private datasets or production database files.
- Development mode without API_ACCESS_TOKEN is intended for localhost only.
- The current bearer token is a shared operator credential, not multi-user authentication.
- The static source audit is heuristic and does not replace expert review or penetration testing.
- Simulators must never be treated as safety-certified physical control systems.