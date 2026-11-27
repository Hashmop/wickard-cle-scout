"""Tests for Gmail MIME/.eml/Apps Script bridges and FastAPI endpoints."""

from fastapi.testclient import TestClient

from backend.gmail.fallback_exports import build_apps_script_one_off, build_eml_bytes, build_gmail_compose_url
from backend.gmail.oauth_draft import build_mime_raw
from backend.main import app


client = TestClient(app)


def test_mime_eml_and_apps_script_builders():
    raw_b64 = build_mime_raw("jane@firm.com", "CLE Invite", "Hello Jane,\nLet's collaborate.")
    assert len(raw_b64) > 20

    eml = build_eml_bytes("jane@firm.com", "CLE Invite", "Hello Jane,\nLet's collaborate.")
    assert b"X-Unsent: 1" in eml
    assert b"To: jane@firm.com" in eml

    compose = build_gmail_compose_url("jane@firm.com", "CLE Invite", "Hello Jane")
    assert compose.startswith("https://mail.google.com/mail/?view=cm")

    script = build_apps_script_one_off("jane@firm.com", "CLE Invite", "Hello Jane")
    assert "GmailApp.createDraft" in script


def test_fastapi_health_corpus_and_demo_scout():
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    corpus = client.get("/api/corpus")
    assert corpus.status_code == 200
    assert len(corpus.json()["documents"]) >= 5

    scout = client.post(
        "/api/scout",
        json={
            "topic_query": "AI preemption",
            "practice_area": "AI Regulation & Legal Ethics",
            "max_candidates": 2,
            "demo_mode": True,
        },
    )
    assert scout.status_code == 200
    payload = scout.json()
    assert len(payload["candidates"]) == 2
    assert payload["candidates"][0]["draft"]["claim_audits"]

    eml_resp = client.post(
        "/api/export/eml",
        json={"to_email": "test@firm.com", "subject": "Test", "body_text": "Body"},
    )
    assert eml_resp.status_code == 200
    assert b"X-Unsent: 1" in eml_resp.content

    bridges_resp = client.post(
        "/api/export/bridges",
        json={"to_email": "test@firm.com", "subject": "Test", "body_text": "Body"},
    )
    assert bridges_resp.status_code == 200
    assert "GmailApp.createDraft" in bridges_resp.json()["apps_script_one_off"]
