"""End-to-end CLE Speaker Scout orchestration pipeline."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from backend.config import RuntimeKeys, get_settings, resolve_key
from backend.discovery.extractor import extract_work
from backend.discovery.feeds import discover_signals, score_signal_relevance, topic_matches_text
from backend.models import (
    AttorneyVerification,
    CandidateResult,
    EmailCandidate,
    EvidenceSource,
    ExtractedWork,
    ScoutRequest,
    ScoutResponse,
    TopicSignal,
)
from backend.rag.drafter_and_auditor import generate_and_audit_draft
from backend.rag.hybrid_retriever import hybrid_retrieve
from backend.rag.wickard_corpus import RawDocument, chunk_document, load_wickard_cle_documents
from backend.verification.email_verifier import verify_professional_email
from backend.verification.identity import verify_attorney_identity


def _build_demo_extracted_works(practice_area: str) -> list[ExtractedWork]:
    """Provide realistic offline/demo sample works clearly marked as sample mode."""
    samples = [
        ExtractedWork(
            signal=TopicSignal(
                title="Federal Preemption Battles Over State AI Transparency and Risk Statutes",
                url="https://www.jdsupra.com/legalnews/",
                source_name="Offline Demo Sample (JD Supra Style)",
                source_type="seed",
                published_at="2026-11-20",
                summary="Analysis of conflicting state AI governance laws and federal preemption defenses for enterprise counsel.",
                raw_author_hint="Elena Vance",
                firm_hint="Vance & Sterling LLP",
                topic_tags=["AI Regulation", "Federal Preemption"],
            ),
            article_title="Federal Preemption Battles Over State AI Transparency and Risk Statutes",
            article_url="https://www.jdsupra.com/legalnews/",
            full_text=(
                "By Elena Vance, Partner, AI & Regulatory Practice at Vance & Sterling LLP. "
                "As multiple U.S. states enact algorithmic transparency and automated decision-making statutes in 2026, "
                "in-house counsel face fragmented compliance regimes across jurisdictions. "
                "Recent federal agency guidance and dormant Commerce Clause challenges raise urgent questions about whether "
                "federal standards preempt patchwork state AI disclosure mandates. Practical legal risk management requires "
                "mapping vendor audit logs, documenting model evaluation criteria, and reconciling state AG enforcement priorities "
                "with emerging federal frameworks."
            ),
            word_count=84,
            candidate_name="Elena Vance (Sample Candidate)",
            candidate_role="Partner, AI & Regulatory Practice",
            law_firm="Vance & Sterling LLP (Sample)",
            firm_domain="example.com",
            published_date="2026-11-20",
            extraction_method="demo_sample",
        ),
        ExtractedWork(
            signal=TopicSignal(
                title="Rule 3.3 Candor and Verification Duties When Generative AI Touches Court Filings",
                url="https://www.abajournal.com/",
                source_name="Offline Demo Sample (ABA Journal Style)",
                source_type="seed",
                published_at="2026-11-18",
                summary="Judicial standing orders and citation verification protocols under ABA Model Rules 1.1, 3.3, and 5.3.",
                raw_author_hint="Marcus Thorne",
                firm_hint="Thorne Litigation Group",
                topic_tags=["Legal Ethics", "AI Hallucinations"],
            ),
            article_title="Rule 3.3 Candor and Verification Duties When Generative AI Touches Court Filings",
            article_url="https://www.abajournal.com/",
            full_text=(
                "By Marcus Thorne, Litigation Partner. Federal district courts continue updating standing orders requiring "
                "counsel to certify human verification of every authority cited in motions and briefs. "
                "Under ABA Model Rules 1.1 (competence), 3.3 (candor toward the tribunal), and 5.3 (supervision of nonlawyer assistance), "
                "delegating legal research to retrieval-augmented generation tools does not shift the duty of verification. "
                "Firms should institute mandatory pre-filing cite-checking workflows that confirm each cited passage actually supports "
                "the legal proposition asserted."
            ),
            word_count=85,
            candidate_name="Marcus Thorne (Sample Candidate)",
            candidate_role="Litigation Partner",
            law_firm="Thorne Litigation Group (Sample)",
            firm_domain="example.com",
            published_date="2026-11-18",
            extraction_method="demo_sample",
        ),
    ]
    return samples


async def _process_one_work(
    rank: int,
    work: ExtractedWork,
    wickard_chunks: list,
    query_str: str,
    serper_key: str,
    hunter_key: str,
    cl_token: str,
    gemini_key: str,
    gemini_model: str,
    embed_model: str,
    openai_key: str,
    openai_model: str,
    is_demo: bool = False,
) -> CandidateResult:
    """Verify candidate identity/email, run Hybrid RAG, draft invitation, and audit citations."""
    if is_demo:
        verification = AttorneyVerification(
            candidate_name=work.candidate_name,
            is_us_attorney=True,
            identity_status="needs_review",
            title=work.candidate_role,
            law_firm=work.law_firm,
            firm_domain=work.firm_domain,
            jurisdiction="New York, District of Columbia (Demo Sample)",
            firm_bio_url=work.article_url,
            email_result=EmailCandidate(
                email="sample.attorney@example.com",
                confidence="low",
                confidence_score=0.45,
                method="demo_sample_placeholder",
                mail_gateway="Demo Placeholder (Run Live Mode for DNS MX + Firm Verification)",
                is_catch_all_risk=False,
                sources=[
                    EvidenceSource(
                        label="Sample Mode Notice",
                        url=work.article_url,
                        source_type="article_byline",
                        status="needs_review",
                        snippet="Sample fixture: switch Discovery mode to Live to scout and verify real U.S. attorneys.",
                    )
                ],
                notes="Sample fixture for testing UI, Hybrid RAG, Claim Audit, and Gmail Draft bridges without external API keys.",
            ),
            evidence_sources=[
                EvidenceSource(
                    label=work.signal.source_name,
                    url=work.article_url,
                    source_type="article_byline",
                    status="needs_review",
                    snippet=work.full_text[:180],
                )
            ],
            reviewer_checklist=["Sample mode active: switch Discovery mode to Live for real attorney verification."],
        )
    else:
        verification, direct_emails, peer_emails = await verify_attorney_identity(
            work, serper_api_key=serper_key, courtlistener_token=cl_token
        )
        eff_name = verification.candidate_name if verification.candidate_name != "Unattributed Author (Needs Review)" else work.candidate_name
        eff_domain = (verification.firm_domain or work.firm_domain).lower()
        name_parts = [p.lower().strip(".") for p in eff_name.split() if len(p.strip(".")) >= 3]
        last_name = name_parts[-1] if name_parts else ""
        for inline_em in work.inline_emails:
            local, dom = inline_em.lower().split("@", 1)
            if (last_name and last_name in local) or (eff_domain and (dom == eff_domain or dom.endswith(f".{eff_domain}"))):
                if inline_em not in direct_emails:
                    direct_emails.append(inline_em)
                    verification.evidence_sources.append(
                        EvidenceSource(
                            label="Inline Author Email in Article",
                            url=work.article_url,
                            source_type="article_byline",
                            status="verified",
                            snippet=f"Matched contact email {inline_em} in cleaned article text.",
                        )
                    )
        domain_verified = bool(
            verification.firm_bio_url
            or work.jdsupra_profile_url
            or (
                verification.law_firm
                and verification.firm_domain
                and any(
                    tok.lower() in verification.firm_domain.lower()
                    for tok in verification.law_firm.split()
                    if len(tok) >= 3 and tok.lower() not in {"llp", "llc", "pllc", "law", "firm", "and", "the"}
                )
            )
        )
        email_res = await verify_professional_email(
            candidate_name=eff_name,
            firm_domain=verification.firm_domain or work.firm_domain,
            direct_candidates=direct_emails,
            peer_candidates=peer_emails,
            domain_verified=domain_verified,
            is_us_attorney=verification.is_us_attorney,
            serper_api_key=serper_key,
            hunter_api_key=hunter_key,
        )
        verification.email_result = email_res

    attorney_doc = RawDocument(
        doc_id=f"work-{rank}",
        corpus="attorney_work",
        title=work.article_title,
        source_url=work.article_url,
        text=work.full_text,
    )
    attorney_chunks = chunk_document(attorney_doc, max_words=140, overlap_words=25)
    all_chunks = wickard_chunks + attorney_chunks

    rag_query = f"{query_str} {work.article_title} {work.candidate_name}".strip()
    retrieved, embed_backend = await asyncio.to_thread(
        hybrid_retrieve,
        rag_query,
        all_chunks,
        gemini_key,
        embed_model,
    )

    draft = await generate_and_audit_draft(
        work=work,
        verification=verification,
        chunks=retrieved,
        gemini_api_key=gemini_key,
        gemini_model=gemini_model,
        openai_api_key=openai_key,
        openai_model=openai_model,
    )
    draft.generation_mode = f"{draft.generation_mode} | embed={embed_backend}"

    relevance = 0.88 if verification.identity_status == "verified" else (0.72 if verification.is_us_attorney else 0.55)
    top_wickard = next((c for c in retrieved if c.corpus == "wickard_cle"), None)
    pillar_name = top_wickard.title.replace("CLE Pillar: ", "") if top_wickard else "Wickard CLE"
    date_part = f" on {work.published_date}" if work.published_date else ""
    matched_topic = topic_matches_text(query_str, f"{work.article_title} {work.full_text[:3500]}")
    if matched_topic and query_str:
        why_now = (
            f"Published via {work.signal.source_name}{date_part}; covers '{query_str}' "
            f"and connects to Wickard's '{pillar_name}' focus."
        )
    else:
        why_now = (
            f"Published via {work.signal.source_name}{date_part}; closest match available "
            f"(article does not directly discuss '{query_str}') and connects to Wickard's '{pillar_name}' focus."
        )
    return CandidateResult(
        rank=rank,
        relevance_score=relevance,
        timely_topic=work.article_title,
        why_now=why_now,
        extracted_work=work,
        verification=verification,
        draft=draft,
    )


async def run_scout_pipeline(request: ScoutRequest) -> ScoutResponse:
    """Execute the full Scout -> Verify -> Hybrid RAG -> Draft -> Audit pipeline."""
    settings = get_settings()
    keys: RuntimeKeys = request.keys or RuntimeKeys()

    gemini_key = resolve_key(keys.gemini_api_key, settings.gemini_api_key)
    openai_key = resolve_key(keys.openai_api_key, settings.openai_api_key)
    serper_key = resolve_key(keys.serper_api_key, settings.serper_api_key)
    hunter_key = resolve_key(keys.hunter_api_key, settings.hunter_api_key)
    jina_key = resolve_key(keys.jina_api_key, settings.jina_api_key)
    cl_token = resolve_key(keys.courtlistener_api_token, settings.courtlistener_api_token)

    effective_query = request.topic_query.strip() or request.practice_area
    wickard_docs = load_wickard_cle_documents()
    wickard_chunks = []
    for doc in wickard_docs:
        wickard_chunks.extend(chunk_document(doc, max_words=140, overlap_words=20))

    warnings: list[str] = []
    works: list[ExtractedWork] = []
    is_demo = request.demo_mode
    if is_demo:
        # Keep Sample mode instant and deterministic even when API keys exist in .env
        gemini_key = ""
        openai_key = ""

    if request.direct_url.strip() and not is_demo:
        direct_sig = TopicSignal(
            title=request.direct_url.strip(),
            url=request.direct_url.strip(),
            source_name="Direct URL Inspection",
            source_type="youtube" if "youtu" in request.direct_url.lower() else "rss",
            published_at="",
        )
        extracted = await extract_work(
            direct_sig,
            jina_api_key=jina_key,
            gemini_api_key=gemini_key,
            gemini_model=settings.gemini_model,
        )
        if extracted:
            works = [extracted]
        else:
            warnings.append("Unable to extract content from the provided URL.")
    elif not is_demo:
        signals, feed_warnings = await discover_signals(
            topic_query=request.topic_query,
            practice_area=request.practice_area,
            serper_api_key=serper_key,
            include_youtube=request.include_youtube,
        )
        warnings.extend(feed_warnings)
        if signals:
            # Extract up to max_candidates * 2 signals so we prioritize those with resolved attorney names
            target_signals = signals[: min(len(signals), request.max_candidates * 2 + 1)]
            extracted_list = await asyncio.gather(
                *[
                    extract_work(
                        sig,
                        jina_api_key=jina_key,
                        gemini_api_key=gemini_key,
                        gemini_model=settings.gemini_model,
                    )
                    for sig in target_signals
                ],
                return_exceptions=True,
            )
            valid_works = [w for w in extracted_list if isinstance(w, ExtractedWork)]
            def _is_individual_author(w: ExtractedWork) -> int:
                n = (w.candidate_name or "").strip().lower()
                f = (w.law_firm or "").strip().lower()
                if not n or (f and n == f):
                    return 0
                if any(tok in n.split() for tok in ("llp", "llc", "pllc", "law", "group", "firm", "inc", "corp")):
                    return 0
                return 1

            # Prefer works matching the user's explicit topic_query first, then individual named attorneys
            valid_works.sort(
                key=lambda w: (
                    1 if topic_matches_text(request.topic_query, f"{w.article_title} {w.full_text[:3000]}") else 0,
                    _is_individual_author(w),
                    score_signal_relevance(w.signal, request.topic_query, request.practice_area),
                    1 if (w.candidate_name and (w.law_firm or w.firm_domain)) else 0,
                    w.word_count,
                ),
                reverse=True,
            )
            works = valid_works[: request.max_candidates]
        else:
            warnings.append("Falling back to Demo Sample mode because live feeds could not be reached.")
            is_demo = True

    if is_demo:
        works = _build_demo_extracted_works(request.practice_area)[: request.max_candidates]

    candidates = await asyncio.gather(
        *[
            _process_one_work(
                rank=idx + 1,
                work=work,
                wickard_chunks=wickard_chunks,
                query_str=effective_query,
                serper_key=serper_key,
                hunter_key=hunter_key,
                cl_token=cl_token,
                gemini_key=gemini_key,
                gemini_model=settings.gemini_model,
                embed_model=settings.gemini_embed_model,
                openai_key=openai_key,
                openai_model=settings.openai_model,
                is_demo=is_demo,
            )
            for idx, work in enumerate(works)
        ]
    )

    return ScoutResponse(
        run_id=str(uuid.uuid4())[:8],
        generated_at=datetime.now(timezone.utc).isoformat(),
        query=effective_query,
        practice_area=request.practice_area,
        candidates=list(candidates),
        pipeline_diagnostics={
            "mode": "demo_sample" if is_demo else "live",
            "llm_provider": "gemini" if gemini_key else ("openai" if openai_key else "extractive_fallback"),
            "search_provider": "rss+federal_register+serper" if serper_key else "rss+federal_register+google_news_rss",
            "wickard_corpus_chunks": len(wickard_chunks),
            "candidates_processed": len(candidates),
        },
        warnings=warnings,
    )
