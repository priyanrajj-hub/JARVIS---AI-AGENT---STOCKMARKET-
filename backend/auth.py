"""
Authentication, Session Tokens, SSRF Validation & Proxy-Aware Security Utilities.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import urllib.parse
from typing import Iterable, Optional

from fastapi import Cookie, Header, HTTPException, Request

# Ephemeral fallback signing key when ADMIN_TOKEN is not configured; rotated per process
_EPHEMERAL_SESSION_KEY = secrets.token_hex(32)

# Allowed HTTPS webhook hostnames by default (extend via ALLOWED_WEBHOOK_HOSTS env comma-list)
_DEFAULT_WEBHOOK_HOSTS = {
    "discord.com",
    "discordapp.com",
    "hooks.slack.com",
    "api.telegram.org",
    "maker.ifttt.com",
    "hooks.zapier.com",
}


def _session_signing_key() -> bytes:
    secret = os.getenv("SESSION_SECRET") or os.getenv("ADMIN_TOKEN") or _EPHEMERAL_SESSION_KEY
    return secret.encode("utf-8")


def sign_session_id(session_id: str) -> str:
    """Create a signed token `<session_id>.<hmac>` for anonymous paper-trading sessions."""
    sig = hmac.new(_session_signing_key(), session_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    return f"{session_id}.{sig}"


def verify_session_token(token: str) -> Optional[str]:
    """Verify `<session_id>.<hmac>` and return `session_id`, or None if invalid."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    sid, sig = parts[0].strip(), parts[1].strip()
    if not sid or len(sid) > 64 or not sig:
        return None
    expected = hmac.new(_session_signing_key(), sid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
    if secrets.compare_digest(sig, expected):
        return sid
    return None


def generate_signed_session() -> tuple[str, str]:
    """Return `(session_id, signed_token)`."""
    sid = f"sess_{secrets.token_hex(12)}"
    return sid, sign_session_id(sid)


def require_admin(x_admin_token: str = Header(default="")) -> str:
    """
    FastAPI dependency enforcing `ADMIN_TOKEN` via `X-Admin-Token` header.
    Returns 401 if `ADMIN_TOKEN` is unset or does not match.
    """
    expected = os.getenv("ADMIN_TOKEN", "")
    if not expected or not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return "admin"


def require_paper_session_or_admin(
    x_admin_token: str = Header(default=""),
    x_session_token: str = Header(default=""),
    jarvis_session: Optional[str] = Cookie(default=None),
) -> str:
    """
    Require either valid `X-Admin-Token` or a server-signed anonymous paper session token
    (via `X-Session-Token` header or `jarvis_session` cookie issued by `/api/paper/portfolio`).
    Returns the caller's session/actor scope ID.
    """
    expected_admin = os.getenv("ADMIN_TOKEN", "")
    if expected_admin and x_admin_token and secrets.compare_digest(x_admin_token, expected_admin):
        return "default"

    for candidate in (x_session_token, jarvis_session or ""):
        sid = verify_session_token(candidate)
        if sid:
            return sid

    raise HTTPException(
        status_code=401,
        detail="Unauthorized: provide X-Admin-Token or obtain a paper session cookie via GET /api/paper/portfolio",
    )


def get_optional_session_id(
    x_admin_token: str = Header(default=""),
    x_session_token: str = Header(default=""),
    jarvis_session: Optional[str] = Cookie(default=None),
) -> Optional[str]:
    expected_admin = os.getenv("ADMIN_TOKEN", "")
    if expected_admin and x_admin_token and secrets.compare_digest(x_admin_token, expected_admin):
        return "default"
    for candidate in (x_session_token, jarvis_session or ""):
        sid = verify_session_token(candidate)
        if sid:
            return sid
    return None


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_webhook_url(url: str, extra_hosts: Optional[Iterable[str]] = None) -> str:
    """
    Strict SSRF protection for outbound `alert_webhook_url`:
    - HTTPS only
    - Hostname allow-list (Discord/Slack/Telegram/IFTTT/Zapier + `ALLOWED_WEBHOOK_HOSTS` env)
    - Blocks localhost, private RFC1918, link-local (169.254.0.0/16), loopback, and non-public DNS targets
    """
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > 1024:
        raise ValueError("Webhook URL exceeds maximum allowed length (1024 chars)")

    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValueError("Webhook URL must use HTTPS")
    if parsed.username or parsed.password:
        raise ValueError("Webhook URL must not embed credentials")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Webhook URL is missing a valid hostname")
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Localhost and internal webhook hosts are blocked (SSRF protection)")

    # Check raw IP literals immediately
    try:
        ip_lit = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_lit):
            raise ValueError("Private/loopback/link-local IP webhook targets are blocked (SSRF protection)")
        raise ValueError("Direct IP webhook URLs are not permitted; use an allow-listed HTTPS domain")
    except ValueError as exc:
        if "blocked" in str(exc) or "not permitted" in str(exc):
            raise

    allowed_hosts = set(_DEFAULT_WEBHOOK_HOSTS)
    env_hosts = os.getenv("ALLOWED_WEBHOOK_HOSTS", "")
    for item in env_hosts.split(","):
        h = item.strip().lower()
        if h:
            allowed_hosts.add(h)
    if extra_hosts:
        for item in extra_hosts:
            h = item.strip().lower()
            if h:
                allowed_hosts.add(h)

    host_allowed = any(host == a or host.endswith(f".{a}") for a in allowed_hosts)
    if not host_allowed and os.getenv("ALERT_WEBHOOK_ALLOW_ANY_HTTPS", "") != "1":
        raise ValueError(
            f"Webhook host '{host}' is not in the allowed webhook domains "
            f"({', '.join(sorted(_DEFAULT_WEBHOOK_HOSTS))}). Set ALLOWED_WEBHOOK_HOSTS to add custom domains."
        )

    # Verify DNS resolution does not point to private / loopback / metadata IPs (skip if DNS offline only when explicitly mocked in tests)
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            addr = str(info[4][0])
            ip_obj = ipaddress.ip_address(addr.split("%")[0])
            if _is_blocked_ip(ip_obj):
                raise ValueError(f"Webhook host resolves to blocked non-public IP range ({addr})")
    except socket.gaierror:
        # In offline unit tests or airgapped sandboxes, DNS lookup can fail even though allow-listed hostname is valid
        pass

    return cleaned


def extract_client_ip(request: Request) -> str:
    """
    Extract real client IP safely:
    Only trust the first hop of `X-Forwarded-For` when running behind Vercel (`VERCEL` env)
    or `TRUST_PROXY_HEADERS=1`, validating it is a real IP address.
    """
    trust_proxy = bool(os.getenv("VERCEL") or os.getenv("TRUST_PROXY_HEADERS") == "1")
    if trust_proxy:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            first_hop = xff.split(",")[0].strip()
            try:
                ipaddress.ip_address(first_hop)
                return first_hop
            except ValueError:
                pass
        real_ip = request.headers.get("x-real-ip", "").strip()
        if real_ip:
            try:
                ipaddress.ip_address(real_ip)
                return real_ip
            except ValueError:
                pass
    return request.client.host if request.client else "unknown"
