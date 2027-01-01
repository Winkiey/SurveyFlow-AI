# Security Policy

## Supported versions
Pre-1.0: only the latest main branch receives security fixes.

## Reporting a vulnerability
Please report privately via GitHub Security Advisories (once the repository is public) or to the maintainer directly. Do not open public issues with exploit details or real API keys.

## Hard boundaries enforced by design
- Synthetic data is labeled; never presented as real respondents.
- No bulk submission to unauthorized surveys; authorized test submission is opt-in with dry-run.
- No data manipulation/filtering to hit psychometric targets.
- No CAPTCHA, login-wall, or anti-abuse bypass.
- API keys: environment variables or encrypted backend storage only; never in the repo, logs, exports, or browser localStorage; never echoed.

## Hardening checklist
SSRF validation on import URLs; upload type/size limits; output escaping for questionnaire text; dependency scanning in CI; least-privilege Docker; audit logs without secrets.
