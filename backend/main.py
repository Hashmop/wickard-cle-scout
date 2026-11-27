"""FastAPI application serving the CLE Speaker Scout API, Gmail OAuth bridge, and built React SPA."""

from __future__ import annotations

from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from backend.config import FRONTEND_DIST_DIR, Settings, get_settings
from backend.gmail.fallback_exports import (
    APPS_SCRIPT_WEBHOOK_TEMPLATE,
    build_apps_script_one_off,
    build_eml_bytes,
    build_gmail_compose_url,
)
from backend.gmail.oauth_draft import (
    GMAIL_COOKIE_NAME,
    create_gmail_draft,
    create_oauth_authorization_url,
    exchange_code_for_token,
    has_session_token,
    seal_session_cookie,
)
from backend.models import DraftSaveRequest, ScoutRequest, ScoutResponse
from backend.pipeline import run_scout_pipeline
from backend.rag.wickard_corpus import load_wickard_cle_documents


app = FastAPI(
    title="Wickard CLE Speaker Scout API",
    description="Weekly legal topic discovery, attorney & email verification, Hybrid RAG drafting, and Gmail Draft bridge.",
    version="1.0.0",
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _resolve_request_oauth_context(request: Request, cfg: Settings) -> tuple[str, str, bool]:
    """Compute host-aware OAuth redirect URI, post-login origin, and HTTPS flag for local vs Vercel."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme or "http").split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc)).split(",")[0].strip()
    is_local_host = not host or host.startswith(("localhost", "127.0.0.1", "testserver"))
    configured_redirect = cfg.google_redirect_uri.strip()
    configured_is_local = configured_redirect.startswith(("http://localhost", "http://127.0.0.1"))

    if (not is_local_host and configured_is_local) or not configured_redirect:
        redirect_uri = f"{proto}://{host}/api/gmail/oauth/callback"
    else:
        redirect_uri = configured_redirect

    # Redirect relative to same host on Vercel or when built frontend/dist is mounted locally
    target_origin = "" if (not is_local_host or FRONTEND_DIST_DIR.exists()) else cfg.frontend_origin.rstrip("/")
    return redirect_uri, target_origin, proto == "https"


@app.get("/api/health")
async def health_check() -> dict[str, object]:
    """Return active backend capabilities without exposing secrets."""
    cfg = get_settings()
    return {
        "status": "ok",
        "gemini_configured": bool(cfg.gemini_api_key),
        "openai_configured": bool(cfg.openai_api_key),
        "serper_configured": bool(cfg.serper_api_key),
        "hunter_configured": bool(cfg.hunter_api_key),
        "gmail_oauth_configured": bool(cfg.google_client_id and cfg.google_client_secret),
        "gemini_model": cfg.gemini_model,
    }


@app.get("/api/corpus")
async def list_wickard_corpus() -> dict[str, object]:
    """Expose curated Wickard CLE corpus documents indexed by the Hybrid RAG engine."""
    docs = load_wickard_cle_documents()
    return {
        "documents": [
            {"doc_id": d.doc_id, "title": d.title, "source_url": d.source_url, "text": d.text}
            for d in docs
        ]
    }


@app.post("/api/scout", response_model=ScoutResponse)
async def scout_speakers(payload: ScoutRequest) -> ScoutResponse:
    """Run weekly or on-demand topic discovery, attorney verification, RAG drafting, and citation audit."""
    return await run_scout_pipeline(payload)


@app.get("/api/gmail/oauth/status")
async def gmail_oauth_status(request: Request, session_id: str = Query(default="")) -> dict[str, object]:
    """Check whether Google OAuth credentials exist and whether session or cookie holds an active Gmail token."""
    cfg = get_settings()
    cookie_token = request.cookies.get(GMAIL_COOKIE_NAME, "")
    return {
        "oauth_configured": bool(cfg.google_client_id and cfg.google_client_secret),
        "connected": has_session_token(session_id, cookie_token=cookie_token, client_secret=cfg.google_client_secret),
    }


@app.get("/api/gmail/oauth/start")
async def gmail_oauth_start(request: Request, session_id: str = Query(default="")) -> dict[str, str]:
    """Return Google OAuth authorization URL for gmail.compose draft creation."""
    cfg = get_settings()
    if not cfg.google_client_id or not cfg.google_client_secret:
        raise HTTPException(
            status_code=400,
            detail="GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not configured. Switch to Apps Script or .eml.",
        )
    redirect_uri, _, _ = _resolve_request_oauth_context(request, cfg)
    auth_url, sid = create_oauth_authorization_url(
        client_id=cfg.google_client_id,
        redirect_uri=redirect_uri,
        session_id=session_id or None,
        client_secret=cfg.google_client_secret,
    )
    return {"auth_url": auth_url, "session_id": sid}


@app.get("/api/gmail/oauth/callback")
async def gmail_oauth_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
) -> Response:
    """Handle Google OAuth callback, set serverless-safe HttpOnly cookie, and redirect back to the web app."""
    cfg = get_settings()
    redirect_uri, target_origin, is_https = _resolve_request_oauth_context(request, cfg)
    if error:
        return RedirectResponse(url=f"{target_origin}/?gmail_error={quote(error)}")
    if not code:
        return HTMLResponse("<h3>Missing OAuth authorization code.</h3>", status_code=400)

    sid, err = await exchange_code_for_token(
        code=code,
        state=state,
        client_id=cfg.google_client_id,
        client_secret=cfg.google_client_secret,
        redirect_uri=redirect_uri,
    )
    if err:
        return RedirectResponse(url=f"{target_origin}/?gmail_error={quote(err)}")

    response = RedirectResponse(url=f"{target_origin}/?gmail_session={quote(sid)}")
    sealed_cookie = seal_session_cookie(sid, cfg.google_client_secret)
    if sealed_cookie:
        response.set_cookie(
            key=GMAIL_COOKIE_NAME,
            value=sealed_cookie,
            httponly=True,
            samesite="lax",
            secure=is_https,
            max_age=3600,
            path="/",
        )
    return response


@app.post("/api/gmail/save-draft")
async def save_gmail_draft(request: Request, payload: DraftSaveRequest) -> dict[str, str]:
    """Save an editable draft into the authenticated user's Gmail Drafts folder."""
    cfg = get_settings()
    cookie_token = request.cookies.get(GMAIL_COOKIE_NAME, "")
    if not payload.session_id and not cookie_token:
        raise HTTPException(status_code=400, detail="Missing Gmail OAuth session.")
    try:
        res = await create_gmail_draft(
            session_id=payload.session_id,
            to_email=payload.to_email,
            subject=payload.subject,
            body_text=payload.body_text,
            cookie_token=cookie_token,
            client_secret=cfg.google_client_secret,
        )
        return {"status": "saved", **res}
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/gmail/apps-script-webhook")
async def send_via_apps_script_webhook(
    payload: DraftSaveRequest,
    webhook_url: str = Query(...),
) -> dict[str, object]:
    """Forward draft payload to Oliver's own Google Apps Script Web App URL (bypasses external OAuth)."""
    if not webhook_url.startswith("https://script.google.com/"):
        raise HTTPException(status_code=400, detail="Webhook URL must begin with https://script.google.com/")
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                webhook_url,
                json={
                    "to_email": payload.to_email,
                    "subject": payload.subject,
                    "body_text": payload.body_text,
                },
                timeout=12.0,
                follow_redirects=True,
            )
        return {"status_code": resp.status_code, "response": resp.text[:400]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Apps Script webhook call failed: {exc}") from exc


@app.post("/api/export/eml")
async def export_eml(payload: DraftSaveRequest) -> Response:
    """Download an RFC 2822 .eml editable draft file."""
    eml_bytes = build_eml_bytes(payload.to_email, payload.subject, payload.body_text)
    return Response(
        content=eml_bytes,
        media_type="message/rfc822",
        headers={"Content-Disposition": 'attachment; filename="wickard_cle_invitation.eml"'},
    )


@app.post("/api/export/bridges")
async def export_bridges(payload: DraftSaveRequest) -> dict[str, str]:
    """Return zero-OAuth backup bridges: Gmail web compose URL and Google Apps Script snippets."""
    return {
        "gmail_compose_url": build_gmail_compose_url(payload.to_email, payload.subject, payload.body_text),
        "apps_script_one_off": build_apps_script_one_off(payload.to_email, payload.subject, payload.body_text),
        "apps_script_webhook_template": APPS_SCRIPT_WEBHOOK_TEMPLATE,
    }


if FRONTEND_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="frontend")
