# Proposed Approach & Architecture Memo: Wickard Weekly CLE Speaker Scout

**Author:** Rakesh Reddy Bakkireddy  
**Prepared for:** Oliver Roberts (`oliver@wickard.ai`)  
**Repository / Live Prototype:** Wickard CLE Speaker Scout

---

## 1. Design Goals

This prototype automates three weekly tasks while keeping human judgment, source provenance, and citation accuracy front and center:

1. **Timely Topic & Speaker Discovery:** Surface current U.S. legal topics and identify an active U.S. attorney who recently wrote an article or spoke on a panel about the issue, linking directly to the primary source.
2. **Identity & Professional Email Verification (With Audit Trail):** Verify the speaker is a practicing U.S. attorney, resolve and check their professional email, and display every underlying source URL and DNS/gateway signal so a reviewer can verify in seconds.
3. **RAG-Grounded CLE Invitation + Editable Gmail Draft:** Generate a tailored invitation grounded in Wickard's CLE curriculum and the attorney's actual work, run a claim-to-source audit, and save the message as an **editable draft** in Gmail (never auto-sending).

---

## 2. Why This Architecture (Instead of a Standalone Custom GPT)

Although an OpenAI Custom GPT link was mentioned as one possible format, I built a **live, inspectable Web App + Python RAG API** for four technical reasons:

1. **Custom GPT Platform Deprecation (Nov–Dec 2026):** OpenAI is retiring standalone Custom GPTs on December 11, 2026, restricts new Custom GPT creation to organizational workspaces, and Zapier sunsetted its Custom GPT AI Actions integration. A dedicated web app + REST backend will not break in two weeks.
2. **Transparent Hybrid RAG:** Rather than relying on opaque built-in file search, this system explicitly chunks **two corpora**:
   - **Static Corpus (`wickard_cle`):** Wickard.ai and WashU Law AI Collaborative CLE pillars (AI ethics/Rule 3.3 verification, federal preemption of state AI laws, AI data center/energy infrastructure, digital legal marketing ethics, e-discovery/evidence authentication) plus speaker tone guidelines.
   - **Dynamic Corpus (`attorney_work`):** Overlapping chunks of the candidate attorney's newly retrieved article or YouTube talk transcript.
   Chunks are indexed using **BM25 lexical scoring + Dense Vector Embeddings (`gemini-embedding-001` with deterministic hashed n-gram fallback)** and merged via **Reciprocal Rank Fusion (RRF)**. Every chunk carries its source URL and retrieval scores in the UI drawer.
3. **Claim-to-Source Citation Audit (Evaluation Mindset):** After drafting the invitation, a separate auditing pass checks each factual claim in the email against the retrieved chunks and flags whether it is `Supported`, `Partially Supported`, or `Unverified`, quoting the exact passage from the source.
4. **Honest Email Verification & Google Workspace Compatibility:**
   - **No single unified U.S. 50-state Bar API exists.** The verifier stitches together firm bio parsing (including `application/ld+json` `Person` schema and firm-hosted `.vcf` vCard downloads), the free **NY Unified Court System Open Data SODA API** (`eqw2-r5nb`), **CourtListener federal dockets**, and direct state-bar lookup links.
   - **Catch-All Enterprise Mail Gateways:** BigLaw firms commonly sit behind **Proofpoint** or **Mimecast** gateways that mask mailbox-level SMTP probes. Instead of claiming false certainty, `dnspython` MX fingerprinting flags catch-all gateways explicitly alongside confidence scores.
   - **Dual Gmail Draft Bridge:** Standard external OAuth (`gmail.compose` -> `users.drafts.create`) displays Google's unverified-app warning during testing and can be blocked by Google Workspace domain controls unless allowlisted or added as a Test User. To guarantee zero friction, the app supports **both** direct Gmail OAuth *and* a **Google Apps Script bridge** (`GmailApp.createDraft`) that runs natively inside your own Workspace account, plus `.eml` download and Gmail web compose links.

---

## 3. Free-Tier Modular Stack ("One Task, One Task")

- **Feeds & Discovery:** JD Supra topic RSS, ABA Journal RSS, LawNext RSS, Federal Register JSON API, Google News RSS, optional Serper.dev + YouTube transcripts (`youtube-transcript-api`).
- **Clean Extraction:** Jina Reader (`r.jina.ai`) + BeautifulSoup HTML/JSON-LD parser.
- **Verification:** Firm `.vcf` / JSON-LD / `mailto:` parser, NY Open Data SODA API, CourtListener REST v4, optional Hunter.io API, `dnspython` MX & gateway detector.
- **RAG & Generation:** Python `rank_bm25` + `numpy` RRF + Google `google-genai` SDK (`gemini-4-hydrogen` + `gemini-embedding-001`), with optional OpenAI fallback and zero-key extractive fallback.
- **Weekly Scheduling:** `backend/scheduler.py` + `scripts/weekly_cron.yml` (GitHub Actions weekly cron) capable of running automatically and pushing the top draft to an Apps Script webhook.
