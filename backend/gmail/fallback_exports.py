"""Zero-OAuth-block fallback bridges: .eml draft export, Gmail compose deep-link, and Google Apps Script."""

from __future__ import annotations

import json
from email.message import EmailMessage
from urllib.parse import quote


def build_eml_bytes(to_email: str, subject: str, body_text: str) -> bytes:
    """Build an RFC 2822 .eml draft file marked X-Unsent: 1 for local email clients."""
    msg = EmailMessage()
    if to_email.strip():
        msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip()
    msg["X-Unsent"] = "1"
    msg.set_content(body_text)
    return msg.as_bytes()


def build_gmail_compose_url(to_email: str, subject: str, body_text: str) -> str:
    """Generate a direct Gmail web compose URL pre-filled with recipient, subject, and body."""
    return (
        "https://mail.google.com/mail/?view=cm&fs=1"
        f"&to={quote(to_email.strip())}"
        f"&su={quote(subject.strip())}"
        f"&body={quote(body_text[:1800])}"
    )


def build_apps_script_one_off(to_email: str, subject: str, body_text: str) -> str:
    """Generate a self-contained Google Apps Script function that creates an editable Gmail draft natively."""
    return (
        "// Run inside script.google.com under oliver@wickard.ai (no external OAuth verification needed)\n"
        "function createWickardCleDraft() {\n"
        f"  const to = {json.dumps(to_email.strip())};\n"
        f"  const subject = {json.dumps(subject.strip())};\n"
        f"  const body = {json.dumps(body_text)};\n"
        "  const draft = GmailApp.createDraft(to, subject, body);\n"
        "  Logger.log('Created editable draft ID: ' + draft.getId());\n"
        "}\n"
    )


APPS_SCRIPT_WEBHOOK_TEMPLATE = """// Deploy once at script.google.com -> Deploy -> New deployment -> Web app (Execute as: Me)
function doPost(e) {
  const payload = JSON.parse(e.postData.contents);
  const draft = GmailApp.createDraft(payload.to_email || '', payload.subject || '', payload.body_text || '');
  return ContentService
    .createTextOutput(JSON.stringify({ ok: true, draftId: draft.getId() }))
    .setMimeType(ContentService.MimeType.JSON);
}
"""
