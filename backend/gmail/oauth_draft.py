"""Google OAuth 2.0 flow and Gmail API users.drafts.create helper.

Supports both local in-memory sessions and stateless HMAC-signed state +
encrypted HttpOnly cookies so Gmail OAuth works cleanly on serverless hosts
(such as Vercel Python Functions) without shared server memory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from email.message import EmailMessage
from typing import Optional
from urllib.parse import urlencode

import httpx


GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
GMAIL_COOKIE_NAME = "wickard_gmail_token"

# Process-local fallback store (used alongside signed state/cookie for local dev and unit tests)
_OAUTH_STATES: dict[str, str] = {}
_TOKEN_STORE: dict[str, dict[str, str]] = {}


def _derive_key(secret: str) -> bytes:
    """Derive a 32-byte symmetric key from the configured OAuth client secret."""
    raw = (secret or "wickard-cle-scout-local-fallback").encode("utf-8")
    return hashlib.sha256(b"wickard-oauth:" + raw).digest()


def _sign_state(sid: str, secret: str) -> str:
    """Build an HMAC-signed OAuth state string encoding the browser session ID."""
    payload = json.dumps(
        {"sid": sid, "n": secrets.token_urlsafe(8), "exp": int(time.time()) + 1800},
        separators=(",", ":"),
    ).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_derive_key(secret), b64.encode("ascii"), hashlib.sha256).hexdigest()[:24]
    return f"{b64}.{sig}"


def _verify_state(state: str, secret: str) -> Optional[str]:
    """Verify a signed OAuth state and extract its session ID if valid."""
    if "." not in state:
        return None
    b64, sig = state.rsplit(".", 1)
    expected = hmac.new(_derive_key(secret), b64.encode("ascii"), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        obj = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if int(obj.get("exp", 0)) < int(time.time()):
            return None
        sid = str(obj.get("sid", ""))
        return sid or None
    except Exception:
        return None


def _xor_keystream(key: bytes, iv: bytes, data: bytes) -> bytes:
    """Encrypt/decrypt bytes using a SHA-256 counter keystream (pure stdlib)."""
    out = bytearray(len(data))
    counter = 0
    offset = 0
    while offset < len(data):
        block = hashlib.sha256(key + iv + counter.to_bytes(4, "big")).digest()
        take = min(len(block), len(data) - offset)
        for i in range(take):
            out[offset + i] = data[offset + i] ^ block[i]
        offset += take
        counter += 1
    return bytes(out)


def seal_session_cookie(session_id: str, client_secret: str = "") -> str:
    """Encrypt and MAC-sign the active OAuth tokens for stateless HttpOnly cookie storage."""
    creds = _TOKEN_STORE.get(session_id)
    if not creds or not creds.get("access_token"):
        return ""
    key = _derive_key(client_secret)
    iv = secrets.token_bytes(16)
    plaintext = json.dumps(
        {
            "sid": session_id,
            "access_token": creds["access_token"],
            "refresh_token": creds.get("refresh_token", ""),
            "exp": int(time.time()) + 3600,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    ciphertext = _xor_keystream(key, iv, plaintext)
    mac = hmac.new(key, iv + ciphertext, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(iv + mac + ciphertext).decode("ascii").rstrip("=")


def unseal_session_cookie(cookie_token: str, client_secret: str = "") -> Optional[dict[str, str]]:
    """Verify and decrypt a stateless OAuth token cookie, returning creds or None."""
    if not cookie_token:
        return None
    try:
        padded = cookie_token + "=" * (-len(cookie_token) % 4)
        raw = base64.urlsafe_b64decode(padded)
        if len(raw) <= 32:
            return None
        iv, mac, ciphertext = raw[:16], raw[16:32], raw[32:]
        key = _derive_key(client_secret)
        expected = hmac.new(key, iv + ciphertext, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(mac, expected):
            return None
        plaintext = _xor_keystream(key, iv, ciphertext)
        obj = json.loads(plaintext.decode("utf-8"))
        if int(obj.get("exp", 0)) < int(time.time()):
            return None
        if not obj.get("access_token"):
            return None
        return {
            "sid": str(obj.get("sid", "")),
            "access_token": str(obj["access_token"]),
            "refresh_token": str(obj.get("refresh_token", "")),
        }
    except Exception:
        return None


def build_mime_raw(to_email: str, subject: str, body_text: str) -> str:
    """Encode an RFC 2822 UTF-8 email message into base64url format for Gmail Drafts API."""
    msg = EmailMessage()
    if to_email.strip():
        msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip()
    msg.set_content(body_text)
    raw_bytes = msg.as_bytes()
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii")


def create_oauth_authorization_url(
    client_id: str,
    redirect_uri: str,
    session_id: Optional[str] = None,
    client_secret: str = "",
) -> tuple[str, str]:
    """Generate Google OAuth consent URL requesting least-privilege gmail.compose scope."""
    sid = session_id or secrets.token_urlsafe(16)
    state = _sign_state(sid, client_secret)
    _OAUTH_STATES[state] = sid
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": GMAIL_COMPOSE_SCOPE,
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
    return url, sid


async def exchange_code_for_token(
    code: str,
    state: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> tuple[str, Optional[str]]:
    """Exchange Google OAuth authorization code for an access token tied to a session_id."""
    sid = _OAUTH_STATES.pop(state, None) or _verify_state(state, client_secret) or secrets.token_urlsafe(16)
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=12.0,
        )
        if resp.status_code != 200:
            return sid, f"Google token exchange failed ({resp.status_code}): {resp.text[:300]}"
        payload = resp.json()
        access_token = payload.get("access_token", "")
        if not access_token:
            return sid, "Google token response omitted access_token."
        _TOKEN_STORE[sid] = {
            "access_token": access_token,
            "refresh_token": payload.get("refresh_token", ""),
        }
        return sid, None


def has_session_token(
    session_id: str,
    cookie_token: str = "",
    client_secret: str = "",
) -> bool:
    """Return True if an active Gmail OAuth access token exists in memory or signed cookie."""
    if session_id and session_id in _TOKEN_STORE and _TOKEN_STORE[session_id].get("access_token"):
        return True
    unsealed = unseal_session_cookie(cookie_token, client_secret)
    return bool(unsealed and unsealed.get("access_token"))


async def create_gmail_draft(
    session_id: str,
    to_email: str,
    subject: str,
    body_text: str,
    cookie_token: str = "",
    client_secret: str = "",
) -> dict[str, str]:
    """Call Gmail API users.drafts.create to save an editable draft without sending."""
    creds = _TOKEN_STORE.get(session_id) if session_id else None
    if not creds or not creds.get("access_token"):
        creds = unseal_session_cookie(cookie_token, client_secret)
    if not creds or not creds.get("access_token"):
        raise ValueError("Gmail OAuth session is not connected. Authorize Gmail first or use the Apps Script / .eml bridge.")

    raw_b64 = build_mime_raw(to_email, subject, body_text)
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
            headers={
                "Authorization": f"Bearer {creds['access_token']}",
                "Content-Type": "application/json",
            },
            json={"message": {"raw": raw_b64}},
            timeout=12.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Gmail API error ({resp.status_code}): {resp.text[:350]}")
        data = resp.json()
        draft_id = str(data.get("id", ""))
        return {
            "draft_id": draft_id,
            "gmail_drafts_url": "https://mail.google.com/mail/u/0/#drafts",
        }
