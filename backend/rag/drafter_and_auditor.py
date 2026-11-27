"""Grounded CLE invitation generator and Claim-to-Source citation support auditor."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Literal, Optional

import httpx
from pydantic import BaseModel, Field

from backend.models import AttorneyVerification, ClaimAuditItem, ExtractedWork, OutreachDraft, RetrievedChunk


class _GeneratedDraftSchema(BaseModel):
    subject: str
    suggested_cle_title: str
    suggested_takeaways: list[str] = Field(default_factory=list)
    body_text: str


class _ClaimVerificationItemSchema(BaseModel):
    claim_text: str
    verdict: Literal["supported", "partially_supported", "unsupported"]
    supporting_chunk_id: str = ""
    supporting_quote: str = ""
    reviewer_note: str = ""


class _ClaimVerificationListSchema(BaseModel):
    audits: list[_ClaimVerificationItemSchema] = Field(default_factory=list)


def _split_claims(body_text: str) -> list[str]:
    """Extract declarative factual sentences from an invitation draft for support verification."""
    lines = [ln.strip() for ln in body_text.splitlines() if ln.strip()]
    body_lines = [
        ln
        for ln in lines
        if not re.match(r"^(Hi|Hello|Dear|Best|Warm|Sincerely|Thanks|Oliver|Founder|Subject:)", ln, re.I)
    ]
    joined = " ".join(body_lines)
    sentences = re.split(r"(?<=[.!?])\s+", joined)
    return [
        s.strip()
        for s in sentences
        if len(s.split()) >= 6 and not s.strip().endswith("?")
    ][:8]


def deterministic_audit_claims(body_text: str, chunks: list[RetrievedChunk]) -> list[ClaimAuditItem]:
    """Verify invitation claims against retrieved RAG chunks via lexical & phrase grounding."""
    claims = _split_claims(body_text)
    audits: list[ClaimAuditItem] = []

    stop_words = {
        "that", "this", "with", "from", "your", "about", "would", "could", "have",
        "will", "their", "they", "into", "recent", "legal", "session", "wickard",
        "attorneys", "program", "cle", "invite", "speak",
    }

    for claim in claims:
        claim_tokens = {
            t for t in re.findall(r"[a-z0-9]{4,}", claim.lower()) if t not in stop_words
        }
        best_chunk: Optional[RetrievedChunk] = None
        best_overlap = 0.0
        best_quote = ""

        for ch in chunks:
            chunk_tokens = set(re.findall(r"[a-z0-9]{4,}", ch.text.lower()))
            if not claim_tokens:
                continue
            overlap = len(claim_tokens & chunk_tokens) / max(len(claim_tokens), 1)
            if overlap > best_overlap:
                best_overlap = overlap
                best_chunk = ch
                # Pick best matching sentence from chunk
                chunk_sents = re.split(r"(?<=[.!?])\s+", ch.text)
                best_sent = max(
                    chunk_sents,
                    key=lambda s: len(claim_tokens & set(re.findall(r"[a-z0-9]{4,}", s.lower()))),
                )
                best_quote = best_sent.strip()[:220]

        if best_chunk and best_overlap >= 0.35:
            verdict: Literal["supported", "partially_supported", "unsupported"] = "supported"
            note = f"Token grounding overlap {int(best_overlap * 100)}% against {best_chunk.corpus} chunk."
        elif best_chunk and best_overlap >= 0.16:
            verdict = "partially_supported"
            note = "Partial lexical match; verify phrasing matches attorney's exact argument."
        else:
            verdict = "unsupported"
            note = "Generic/invitational phrasing or unverified claim — confirm before sending."

        audits.append(
            ClaimAuditItem(
                claim_text=claim,
                verdict=verdict,
                supporting_chunk_id=best_chunk.chunk_id if best_chunk else "",
                supporting_quote=best_quote,
                source_url=best_chunk.source_url if best_chunk else "",
                reviewer_note=note,
            )
        )
    return audits


def _word_bounded_truncate(text: str, max_chars: int) -> str:
    """Truncate text cleanly at a word boundary without breaking mid-word."""
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_chars:
        return clean
    clipped = clean[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return clipped or clean[:max_chars]


def _build_extractive_fallback_draft(
    work: ExtractedWork,
    verification: AttorneyVerification,
    chunks: list[RetrievedChunk],
) -> _GeneratedDraftSchema:
    """Create a strictly source-grounded draft when no LLM API key is active."""
    name = verification.candidate_name or "Counsel"
    first_name = name.split()[0] if name != "Unattributed Author (Needs Review)" else "there"
    firm_ref = f" at {verification.law_firm}" if verification.law_firm else ""

    attorney_chunks = [c for c in chunks if c.corpus == "attorney_work"]
    wickard_chunks = [c for c in chunks if c.corpus == "wickard_cle"]

    anchor_sentence = ""
    for ch in attorney_chunks:
        cleaned_chunk = re.sub(r"^(?:Title|URL Source|Markdown Content):[^\n]*", "", ch.text, flags=re.I)
        sents = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+", cleaned_chunk)
            if len(s.split()) >= 10 and "http" not in s.lower() and not s.strip().startswith("[")
        ]
        if sents:
            anchor_sentence = sents[0]
            break
    if not anchor_sentence:
        anchor_sentence = work.article_title

    cle_pillar = wickard_chunks[0].title if wickard_chunks else "AI Ethics & Legal Practice"
    short_topic = _word_bounded_truncate(work.article_title, 62)
    cle_title = f"{short_topic}: Practical Ethics & Compliance"

    body = (
        f"Hi {first_name},\n\n"
        f"I recently read your piece \"{work.article_title}\"{firm_ref} ({work.article_url}). "
        f"Your point that \"{anchor_sentence.rstrip('.')}\" stood out as immediately relevant for practicing counsel.\n\n"
        f"At Wickard (wickard.ai), we produce independent, accredited Continuing Legal Education (CLE) programs "
        f"focused on {cle_pillar.replace('CLE Pillar: ', '')} without selling AI software. "
        f"We would love to invite you to lead a 45-to-60 minute CLE session tentatively titled \"{cle_title}.\"\n\n"
        f"The program could walk attorneys through practical compliance takeaways, current regulatory or court expectations, "
        f"and risk-mitigation guardrails drawn from your recent work. "
        f"Would you be open to a brief 15-minute call next week to explore timing and CLE format?\n\n"
        f"Best regards,\nOliver Roberts\nFounder & CEO, Wickard.ai"
    )
    return _GeneratedDraftSchema(
        subject=f"CLE Speaker Invitation: {_word_bounded_truncate(work.article_title, 56)}",
        suggested_cle_title=cle_title,
        suggested_takeaways=[
            f"Break down core legal shifts from \"{_word_bounded_truncate(work.article_title, 48)}\"",
            "Practical ethics and risk-management guardrails for practicing attorneys",
            "Q&A on real-world enforcement and client advisory impact",
        ],
        body_text=body,
    )


async def generate_and_audit_draft(
    work: ExtractedWork,
    verification: AttorneyVerification,
    chunks: list[RetrievedChunk],
    gemini_api_key: str = "",
    gemini_model: str = "gemini-4-hydrogen",
    openai_api_key: str = "",
    openai_model: str = "gpt-4o-mini",
) -> OutreachDraft:
    """Generate a RAG-grounded invitation and audit every factual claim against retrieved chunks."""
    chunk_context = "\n\n".join(
        f"[{c.chunk_id} | corpus={c.corpus} | url={c.source_url}]\n{c.text}"
        for c in chunks
    )
    recipient_name = verification.candidate_name or "Attorney"
    recipient_email = verification.email_result.email

    prompt = (
        "You are drafting an email from Oliver Roberts (Founder/CEO of Wickard.ai, Adjunct Professor at WashU Law & Case Western) "
        "inviting a U.S. attorney to speak at a Wickard accredited Continuing Legal Education (CLE) program.\n"
        "STRICT GROUNDING RULES:\n"
        "1. Rely ONLY on the retrieved RAG chunks below for facts about the attorney's work and Wickard's CLE focus.\n"
        "2. Keep the body concise (140-200 words), collegial, peer-to-peer, and non-salesy.\n"
        "3. Reference one specific insight from the attorney_work chunks and cite the title/link naturally.\n"
        "4. Propose a crisp 45-60 min CLE topic aligned with the wickard_cle chunks and list 3 practical takeaways.\n\n"
        f"Candidate: {recipient_name} ({verification.title or 'Attorney'} at {verification.law_firm or 'Law Firm'})\n"
        f"Article/Talk Title: {work.article_title}\n"
        f"Source URL: {work.article_url}\n\n"
        f"RETRIEVED CHUNKS:\n{chunk_context}"
    )

    generated: Optional[_GeneratedDraftSchema] = None
    mode = "extractive_template_fallback"

    active_gemini_model = gemini_model
    if gemini_api_key:
        from google import genai

        def _generate_with_gemini() -> tuple[Optional[_GeneratedDraftSchema], str]:
            client = genai.Client(
                api_key=gemini_api_key,
                http_options={"timeout": 10000, "retry_options": {"attempts": 1}},
            )
            for model_name in dict.fromkeys(["gemini-3.5-flash-lite", gemini_model]):
                try:
                    interaction = client.interactions.create(
                        model=model_name,
                        input=prompt,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": _GeneratedDraftSchema.model_json_schema(),
                        },
                        store=False,
                        timeout=10.0,
                    )
                    if interaction.output_text:
                        return _GeneratedDraftSchema.model_validate_json(interaction.output_text), model_name
                except Exception:
                    continue
            return None, gemini_model

        try:
            generated, active_gemini_model = await asyncio.wait_for(
                asyncio.to_thread(_generate_with_gemini), timeout=18.0
            )
        except Exception:
            generated, active_gemini_model = None, gemini_model
        if generated is not None:
            mode = f"hybrid_rag:{active_gemini_model}"

    if generated is None and openai_api_key:
        try:
            async with httpx.AsyncClient() as http_client:
                resp = await http_client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openai_api_key}"},
                    json={
                        "model": openai_model,
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {
                                "role": "system",
                                "content": "Return JSON with keys: subject, suggested_cle_title, suggested_takeaways (list of 3 strings), body_text.",
                            },
                            {"role": "user", "content": prompt},
                        ],
                    },
                    timeout=20.0,
                )
                if resp.status_code == 200:
                    raw = resp.json()["choices"][0]["message"]["content"]
                    generated = _GeneratedDraftSchema.model_validate_json(raw)
                    mode = f"hybrid_rag:{openai_model}"
        except Exception:
            generated = None

    if generated is None:
        generated = _build_extractive_fallback_draft(work, verification, chunks)

    # Citation Support Audit pass
    audits: list[ClaimAuditItem] = []
    if gemini_api_key and mode.startswith("hybrid_rag:gemini"):
        from google import genai

        def _audit_with_gemini() -> Optional[_ClaimVerificationListSchema]:
            client = genai.Client(
                api_key=gemini_api_key,
                http_options={"timeout": 10000, "retry_options": {"attempts": 1}},
            )
            audit_prompt = (
                "Evaluate whether each factual claim in the draft invitation below is actually supported by the retrieved chunks. "
                "Do not mark unsupported claims as supported. Return verbatim quotes from the matching chunk.\n\n"
                f"DRAFT:\n{generated.body_text}\n\nCHUNKS:\n{chunk_context}"
            )
            for model_name in dict.fromkeys([active_gemini_model, "gemini-3.5-flash-lite"]):
                try:
                    audit_resp = client.interactions.create(
                        model=model_name,
                        input=audit_prompt,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": _ClaimVerificationListSchema.model_json_schema(),
                        },
                        store=False,
                        timeout=10.0,
                    )
                    if audit_resp.output_text:
                        return _ClaimVerificationListSchema.model_validate_json(audit_resp.output_text)
                except Exception:
                    continue
            return None

        try:
            parsed_audit = await asyncio.wait_for(asyncio.to_thread(_audit_with_gemini), timeout=18.0)
        except Exception:
            parsed_audit = None
        if parsed_audit:
            chunk_map = {c.chunk_id: c for c in chunks}
            for item in parsed_audit.audits:
                matched = chunk_map.get(item.supporting_chunk_id)
                # Deterministic cross-check: verify quoted chunk_id actually exists!
                verdict = item.verdict
                note = item.reviewer_note
                if verdict == "supported" and not matched:
                    verdict = "partially_supported"
                    note = "Auditor referenced unknown chunk_id; downgraded for manual verification."
                audits.append(
                    ClaimAuditItem(
                        claim_text=item.claim_text,
                        verdict=verdict,
                        supporting_chunk_id=item.supporting_chunk_id,
                        supporting_quote=item.supporting_quote,
                        source_url=matched.source_url if matched else work.article_url,
                        reviewer_note=note,
                    )
                )

    if not audits:
        audits = deterministic_audit_claims(generated.body_text, chunks)

    supported_count = sum(1 for a in audits if a.verdict == "supported")
    support_rate = round(supported_count / max(len(audits), 1), 2)

    return OutreachDraft(
        recipient_name=recipient_name,
        recipient_email=recipient_email,
        subject=generated.subject,
        suggested_cle_title=generated.suggested_cle_title,
        suggested_takeaways=generated.suggested_takeaways,
        body_text=generated.body_text,
        word_count=len(generated.body_text.split()),
        retrieved_chunks=chunks,
        claim_audits=audits,
        support_rate=support_rate,
        generation_mode=mode,
    )
