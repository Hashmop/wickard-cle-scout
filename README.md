# Wickard CLE Speaker Scout

Discover timely U.S. legal topics and attorney authors, verify identity and professional email addresses with inspectable provenance, draft personalized CLE invitations grounded in Wickard.ai curriculum via Hybrid RAG + sentence-level citation audit, and save editable drafts directly to Gmail.

## Pipeline Overview

1. **Timely Legal Discovery & Filtering** (`backend/discovery/`)
   - Aggregates JD Supra practice feeds, LawNext, ABA Journal, Federal Register API, Serper legal search, Google News RSS, and YouTube panel transcripts.
   - Filters out `[Sponsored Post]` items, PR-wire feeds (`EIN Presswire`, `PR Newswire`, `Business Wire`, `GlobeNewswire`), `/press-releases/` URLs, URL shorteners, and cookie-consent boilerplate while scanning full article text (header + tail contact/bio blocks).
2. **Attorney Identity & Email Verification** (`backend/verification/`)
   - Extracts Firm Bio links, JSON-LD `Person` metadata, and `.vcf` vCards (with Jina Reader fallback for Cloudflare-protected firm pages).
   - Cross-checks NY Unified Court System Open Data, CourtListener, State Bar directories, peer firm email patterns, Hunter.io (optional), and DNS MX / enterprise gateway (`Proofpoint` / `Mimecast`) records, withholding synthetic guesses when firm domains or standing are unverified.
3. **Hybrid RAG & Citation Audit** (`backend/rag/`)
   - Combines BM25 lexical scoring with Gemini `gemini-embedding-001` (and deterministic local hashed-ngram fallback) via Reciprocal Rank Fusion (RRF) over both the **Wickard CLE corpus** (`data/wickard_cle_seed.json`) and each speaker's recent article/talk.
   - Generates tailored CLE invitation drafts (`140-210` words) and audits every claim against retrieved passages.
4. **Gmail Draft Delivery** (`backend/gmail/`)
   - Supports direct `gmail.compose` OAuth (with stateless HMAC-signed state and encrypted `HttpOnly` cookies for Vercel serverless), Google Apps Script Web App / 1-click snippets, Gmail Web Compose links, and `.eml` draft downloads.

## Quick Start (Local)

### 1. Backend Setup
```bash
cd wickard-cle-scout
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Configure any keys you want to activate in `.env` (never commit `.env`):
- `GEMINI_API_KEY`: powers `gemini-embedding-001` and grounded drafting
- `SERPER_API_KEY`: improves firm bio, peer email pattern, and YouTube panel discovery
- `HUNTER_API_KEY`: optional email lookup and verification
- `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`: optional direct Gmail Draft OAuth (`gmail.compose`)

> Even with zero API keys configured, the app runs live legal RSS, Federal Register, NY Open Data, and DNS MX checks with local BM25 + n-gram Hybrid RAG and zero-OAuth Gmail draft exports.

### 2. Build Frontend & Run Locally
```bash
cd frontend
npm install
npm run build
cd ..
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000` in your browser.

## Deploy to Vercel from GitHub

This repository includes [vercel.json](vercel.json) and [api/index.py](api/index.py) so Vercel builds the Vite React SPA into `frontend/dist` and serves the FastAPI backend as a Python Serverless Function:

1. Push this repository to GitHub (`.env` and `.vercel/` are gitignored).
2. In Vercel, click **Add New Project** and import your GitHub repository (keep Root Directory as `./`).
3. Add Environment Variables in Vercel Project Settings:
   - `GEMINI_API_KEY`
   - `SERPER_API_KEY`
   - `HUNTER_API_KEY` (optional)
   - `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (optional, for Gmail Draft OAuth)
4. Click **Deploy**.
5. If enabling **Gmail Draft OAuth**, add `https://<your-vercel-domain>/api/gmail/oauth/callback` as an Authorized Redirect URI in Google Cloud Console (redirect URLs adapt automatically to your Vercel host).

## Weekly Automation CLI / Cron
```bash
python -m backend.scheduler --practice "AI Regulation & Legal Ethics" --limit 3 --out data/weekly_runs/latest.json
```
Pass `--webhook "https://script.google.com/macros/s/.../exec"` to push the weekly top draft to Gmail via Google Apps Script. See [scripts/weekly_cron.yml](scripts/weekly_cron.yml) for GitHub Actions scheduling.

## Running Tests
```bash
pytest tests/ -v
```
