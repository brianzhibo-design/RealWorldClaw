# Security Policy

> **Status (2026-12): design snapshot, on hold.** This repository is paused from active maintenance. Nothing here has been tested on physical hardware or safety-certified — do **not** deploy software, firmware, or hardware designs from this repository on physical hardware or in production.

## Supported Versions

| Version | Supported |
|---------|-----------|
| `main` (2026-12 snapshot) | ⚠️ Best-effort only (paused) |
| Earlier versions | ❌ No |

## Reporting a Vulnerability

**Please do NOT open a public GitHub issue for security vulnerabilities.**

Instead, report vulnerabilities via one of the following:

1. **GitHub Security Advisories:** Use the "Report a vulnerability" button on the [Security tab](https://github.com/brianzhibo-design/RealWorldClaw/security/advisories/new)
2. **Email:** Send details to **security@realworldclaw.com**

### What to Include

- Description of the vulnerability
- Steps to reproduce
- Affected versions / components
- Potential impact assessment
- Suggested fix (if any)

### Response Timeline

This repository is currently paused as a 2026-12 design snapshot with **no guaranteed response SLA**. Reports are reviewed on a best-effort basis if and when maintenance resumes. Because the designs and code are uncertified experimental drafts, they must not be deployed on physical hardware or in production.

### Scope

The following are in scope:

- `software/humanoid-a/` (`rwc-robotd`, LAN HTTPS API, pairing, MCP bridge, `h-core` / `head-display` firmware)
- Platform API (authentication, authorization, injection)
- WebSocket event leakage
- CLI command injection
- Printer adapter security (unauthorized print jobs)
- Dependency vulnerabilities (critical/high severity)

### Out of Scope

- Hardware physical-access attacks
- Social engineering
- Denial of service on development/staging environments

## Security Best Practices for Contributors

- Never commit secrets, API keys, or credentials
- Use environment variables for sensitive configuration
- Validate and sanitize all user inputs
- Keep dependencies up to date
- Follow the principle of least privilege in API design

Thank you for helping keep RealWorldClaw and its users safe.
