"""Shared Pydantic schemas across discovery, verification, RAG, and Gmail delivery."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from backend.config import RuntimeKeys


class TopicSignal(BaseModel):
    """A candidate timely legal article, regulatory update, or talk."""

    title: str
    url: str
    source_name: str
    source_type: Literal["rss", "federal_register", "serper", "google_news", "youtube", "seed"]
    published_at: str = ""
    summary: str = ""
    raw_author_hint: str = ""
    firm_hint: str = ""
    topic_tags: list[str] = Field(default_factory=list)


class ExtractedWork(BaseModel):
    """Full cleaned text and parsed attorney attribution from a source URL."""

    signal: TopicSignal
    article_title: str
    article_url: str
    full_text: str
    word_count: int = 0
    candidate_name: str = ""
    candidate_role: str = ""
    law_firm: str = ""
    firm_domain: str = ""
    known_bio_url: str = ""
    jdsupra_profile_url: str = ""
    inline_emails: list[str] = Field(default_factory=list)
    published_date: str = ""
    extraction_method: str = "jina_reader"


class EvidenceSource(BaseModel):
    """A concrete, inspectable URL/source backing an identity or email claim."""

    label: str
    url: str
    source_type: Literal[
        "firm_bio",
        "vcard",
        "json_ld",
        "state_bar",
        "ny_open_data",
        "courtlistener",
        "hunter_api",
        "dns_mx",
        "article_byline",
        "web_search",
    ]
    status: Literal["verified", "found", "needs_review"] = "found"
    snippet: str = ""


class EmailCandidate(BaseModel):
    """Professional email discovery and multi-layer verification result."""

    email: str = ""
    confidence: Literal["high", "medium", "low", "unverified"] = "unverified"
    confidence_score: float = 0.0
    method: str = "not_found"
    mx_hosts: list[str] = Field(default_factory=list)
    mail_gateway: str = ""
    is_catch_all_risk: bool = False
    sources: list[EvidenceSource] = Field(default_factory=list)
    notes: str = ""


class AttorneyVerification(BaseModel):
    """Full identity + licensing + email verification dossier with audit trail."""

    candidate_name: str
    is_us_attorney: bool = False
    identity_status: Literal["verified", "likely_attorney", "needs_review"] = "needs_review"
    title: str = ""
    law_firm: str = ""
    firm_domain: str = ""
    jurisdiction: str = ""
    bar_number: str = ""
    firm_bio_url: str = ""
    email_result: EmailCandidate = Field(default_factory=EmailCandidate)
    evidence_sources: list[EvidenceSource] = Field(default_factory=list)
    reviewer_checklist: list[str] = Field(default_factory=list)


class RetrievedChunk(BaseModel):
    """A provenance-tracked RAG chunk with hybrid retrieval scores."""

    chunk_id: str
    corpus: Literal["wickard_cle", "attorney_work"]
    title: str
    source_url: str
    text: str
    bm25_score: float = 0.0
    vector_score: float = 0.0
    rrf_score: float = 0.0


class ClaimAuditItem(BaseModel):
    """Verification check comparing one generated invitation claim against retrieved chunks."""

    claim_text: str
    verdict: Literal["supported", "partially_supported", "unsupported"]
    supporting_chunk_id: str = ""
    supporting_quote: str = ""
    source_url: str = ""
    reviewer_note: str = ""


class OutreachDraft(BaseModel):
    """Personalized CLE invitation draft + RAG provenance + citation support audit."""

    recipient_name: str
    recipient_email: str
    subject: str
    suggested_cle_title: str
    suggested_takeaways: list[str] = Field(default_factory=list)
    body_text: str
    word_count: int = 0
    retrieved_chunks: list[RetrievedChunk] = Field(default_factory=list)
    claim_audits: list[ClaimAuditItem] = Field(default_factory=list)
    support_rate: float = 0.0
    generation_mode: str = "hybrid_rag"


class CandidateResult(BaseModel):
    """Complete weekly recommendation package for one topic + attorney speaker."""

    rank: int
    relevance_score: float
    timely_topic: str
    why_now: str
    extracted_work: ExtractedWork
    verification: AttorneyVerification
    draft: OutreachDraft


class ScoutRequest(BaseModel):
    """Request payload to run a weekly or topic-specific CLE speaker scout."""

    topic_query: str = ""
    practice_area: str = "AI Regulation & Legal Ethics"
    direct_url: str = ""
    max_candidates: int = Field(default=3, ge=1, le=5)
    include_youtube: bool = True
    demo_mode: bool = False
    keys: Optional[RuntimeKeys] = None


class ScoutResponse(BaseModel):
    """Full pipeline run payload returned to the dashboard or CLI."""

    run_id: str
    generated_at: str
    query: str
    practice_area: str
    candidates: list[CandidateResult] = Field(default_factory=list)
    pipeline_diagnostics: dict[str, object] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class DraftSaveRequest(BaseModel):
    """Payload for saving or exporting an edited invitation draft."""

    to_email: str
    subject: str
    body_text: str
    session_id: Optional[str] = None
