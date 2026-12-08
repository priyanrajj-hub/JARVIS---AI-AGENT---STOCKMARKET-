# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability (SSRF, authentication bypass, secret leak, XSS, CSRF, or dependency CVE), please **do not** open a public GitHub issue with exploit details. Instead:

1. Report privately via GitHub **Security Advisories** (`Security` tab -> `Report a vulnerability`) on [priyanrajj-hub/JARVIS---AI-AGENT---STOCKMARKET-](https://github.com/priyanrajj-hub/JARVIS---AI-AGENT---STOCKMARKET-/security/advisories/new).
2. Include steps to reproduce, affected endpoint/file, and suggested remediation.

## Security Design Principles

- **Environment-Only Secrets**: LLM keys, broker credentials, `ADMIN_TOKEN`, `TRADINGVIEW_SECRET`, and `SESSION_SECRET` are read strictly from environment variables (`os.environ`) and are **never** stored in SQLite/Postgres or returned by `/api/connectors`.
- **Fail-Closed Authentication**:
  - Admin endpoints (`/api/connectors/settings`, `/api/connectors/test-alert`, `/api/connectors/broadcast-signal`, `/api/paper/autobot/*`) require `X-Admin-Token` verified with `secrets.compare_digest`.
  - TradingView webhooks (`/api/webhook/tradingview`) reject unauthenticated requests (`503` if `TRADINGVIEW_SECRET` is unset, `403` on mismatch), enforce a `16 KB` body limit, and validate strict Pydantic schemas.
  - Paper trading sessions use HMAC-SHA256 `HttpOnly` signed cookies (`jarvis_session`) with per-session portfolio isolation.
- **SSRF Protection**: `validate_webhook_url` enforces `https://`, rejects private/loopback/link-local/RFC1918/metadata IPs (via DNS resolution check), and restricts hosts to `ALLOWED_WEBHOOK_HOSTS`.
- **HTTP Headers & CSP**: Strict Content-Security-Policy, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`.
- **Automated Secret Scanning**: Enforced in CI via `gitleaks` (`.gitleaks.toml`) plus `pip-audit` & `npm audit`.
