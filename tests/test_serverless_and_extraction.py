"""Tests for Vercel ASGI entrypoint, stateless OAuth cookies, and full-page attribution/PR filtering."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.index import app as vercel_app
from backend.discovery.extractor import (
    _extract_inline_emails,
    _heuristic_attribution,
    _strip_cookie_and_preamble,
)
from backend.discovery.feeds import _is_sponsored_entry
from backend.gmail.oauth_draft import (
    GMAIL_COOKIE_NAME,
    _TOKEN_STORE,
    create_oauth_authorization_url,
    has_session_token,
    seal_session_cookie,
    unseal_session_cookie,
)
from backend.models import TopicSignal


def test_press_release_wire_and_url_filtered() -> None:
    """Ensure NatLawReview press-releases and wire services are flagged as sponsored/PR."""
    assert _is_sponsored_entry(
        title="New Rainey Center Poll: 67% Back Permitting Reform",
        summary="Survey results from EIN Presswire.",
        author="",
        url="https://www.natlawreview.com/press-releases/new-rainey-center-poll-67-back-permitting-reform",
    )
    assert _is_sponsored_entry(
        title="Company Announces Partnership",
        summary="Distributed by Business Wire.",
        author="",
        url="https://example.org/news",
    )
    assert not _is_sponsored_entry(
        title="Pennsylvania Joins California and New York By Passing a Synthetic Content Disclosure Law",
        summary="Client alert on SB 806.",
        author="Rachel Parrish",
        url="https://www.jdsupra.com/legalnews/pennsylvania-joins-california-and-new-7924821/",
    )


def test_strip_cookie_banner_and_extract_bottom_email_author() -> None:
    """Cookie consent banners are removed and tail bio + personal emails are recovered."""
    raw = (
        "Title: Test Article\n"
        "URL Source: https://example.com/article\n\n"
        "The National Law Review uses cookies to track usage trends and patterns.\n"
        "Accept all Cookies\n"
        "Reject All Cookies\n\n"
        + ("Substantive legal analysis paragraph.\n" * 120)
        + "\nContact Author:\n"
        "Jane Q. Lawyer\n"
        "Partner, Summit Legal LLP\n"
        "jane.lawyer@summitlegal.com\n"
        "info@summitlegal.com\n"
    )
    cleaned = _strip_cookie_and_preamble(raw)
    assert "Accept all Cookies" not in cleaned
    assert "Reject All Cookies" not in cleaned
    assert "Title: Test Article" not in cleaned

    inline = _extract_inline_emails(cleaned)
    assert "jane.lawyer@summitlegal.com" in inline
    assert "info@summitlegal.com" not in inline

    sig = TopicSignal(
        title="Test Article",
        url="https://example.com/article",
        source_name="Example Legal",
        source_type="rss",
    )
    name, role, firm, _, _, _ = _heuristic_attribution(cleaned, None, sig)
    assert name == "Jane Q. Lawyer"
    assert "Partner" in role
    assert "Summit Legal LLP" in firm


def test_stateless_oauth_cookie_roundtrip() -> None:
    """Sealed OAuth cookies verify and work without process-local _TOKEN_STORE."""
    sid = "sess-vercel-test"
    _TOKEN_STORE[sid] = {"access_token": "ya29.test-token", "refresh_token": "1//refresh"}
    try:
        cookie_val = seal_session_cookie(sid, client_secret="super-secret")
        assert cookie_val
        assert has_session_token(sid, client_secret="super-secret")
    finally:
        _TOKEN_STORE.pop(sid, None)

    assert not has_session_token(sid, client_secret="super-secret")
    assert has_session_token(sid, cookie_token=cookie_val, client_secret="super-secret")
    assert not has_session_token(sid, cookie_token=cookie_val, client_secret="wrong-secret")

    unsealed = unseal_session_cookie(cookie_val, client_secret="super-secret")
    assert unsealed is not None
    assert unsealed["access_token"] == "ya29.test-token"
    assert unsealed["sid"] == sid


def test_vercel_asgi_app_and_dynamic_oauth_headers() -> None:
    """api/index.py exports FastAPI app cleanly and derives forwarded HTTPS redirect URIs."""
    client = TestClient(vercel_app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    auth_url, sid = create_oauth_authorization_url(
        client_id="cid-123",
        redirect_uri="https://wickard-scout.vercel.app/api/gmail/oauth/callback",
        client_secret="sec-456",
    )
    assert "wickard-scout.vercel.app" in auth_url
    assert sid
    assert GMAIL_COOKIE_NAME == "wickard_gmail_token"
