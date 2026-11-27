"""Multi-layer professional email discovery, MX/gateway check, and confidence grading."""

from __future__ import annotations

import asyncio
import re
from typing import Optional
from urllib.parse import quote_plus

import dns.resolver
import httpx

from backend.models import EmailCandidate, EvidenceSource
from backend.verification.identity import split_name


def detect_mail_gateway(mx_hosts: list[str]) -> tuple[str, bool]:
    """Identify enterprise email gateways and flag Proofpoint/Mimecast catch-all risk."""
    joined = " ".join(mx_hosts).lower()
    if "pphosted.com" in joined or "proofpoint" in joined:
        return "Proofpoint (Enterprise Gateway)", True
    if "mimecast" in joined:
        return "Mimecast (Enterprise Gateway)", True
    if "protection.outlook.com" in joined or "olc.protection.outlook.com" in joined:
        return "Microsoft 365 / Exchange Online", False
    if "google.com" in joined or "googlemail.com" in joined:
        return "Google Workspace", False
    if "barracuda" in joined:
        return "Barracuda Email Security", True
    if mx_hosts:
        return f"Custom / Other ({mx_hosts[0]})", False
    return "No MX Records Found", False


def lookup_mx_records(domain: str) -> list[str]:
    """Resolve MX records synchronously using dnspython."""
    if not domain:
        return []
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=4.0)
        hosts = sorted(
            [(int(r.preference), str(r.exchange).rstrip(".").lower()) for r in answers],
            key=lambda x: x[0],
        )
        return [h for _, h in hosts]
    except Exception:
        return []


def infer_pattern_from_samples(sample_emails: list[str], domain: str) -> Optional[str]:
    """Infer firm email naming convention (e.g. 'first.last', 'flast') from colleague addresses."""
    if not sample_emails or not domain:
        return None
    for email in sample_emails:
        local, _, host = email.lower().partition("@")
        if host != domain.lower():
            continue
        if "." in local:
            parts = local.split(".")
            if len(parts) == 2 and len(parts[0]) > 1 and len(parts[1]) > 1:
                return "first.last"
            if len(parts) == 2 and len(parts[0]) == 1 and len(parts[1]) > 1:
                return "f.last"
        if "_" in local:
            return "first_last"
        if local.isalpha() and len(local) >= 4 and local not in {"info", "contact", "admin", "media", "press", "support", "careers", "recruiting"}:
            return "flast"
    return None


def apply_email_pattern(first: str, last: str, domain: str, pattern: str) -> str:
    """Format an email address from candidate name + firm domain + pattern."""
    f = re.sub(r"[^a-z]", "", first.lower())
    l = re.sub(r"[^a-z]", "", last.lower())
    if not f or not l or not domain:
        return ""
    if pattern == "first.last":
        return f"{f}.{l}@{domain}"
    if pattern == "f.last":
        return f"{f[0]}.{l}@{domain}"
    if pattern == "first_last":
        return f"{f}_{l}@{domain}"
    if pattern == "flast":
        return f"{f[0]}{l}@{domain}"
    return f"{f}.{l}@{domain}"


async def query_hunter_email(
    client: httpx.AsyncClient,
    first: str,
    last: str,
    domain: str,
    hunter_api_key: str,
) -> Optional[dict[str, object]]:
    """Query Hunter.io Email Finder API when an optional key is configured."""
    if not hunter_api_key or not domain or not first or not last:
        return None
    try:
        resp = await client.get(
            "https://api.hunter.io/v2/email-finder",
            params={"domain": domain, "first_name": first, "last_name": last, "api_key": hunter_api_key},
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        data = resp.json().get("data") or {}
        if data.get("email"):
            return data
    except Exception:
        return None
    return None


async def search_firm_emails_serper(
    client: httpx.AsyncClient,
    candidate_name: str,
    domain: str,
    serper_api_key: str,
) -> tuple[list[str], list[str], list[EvidenceSource]]:
    """Search firm domain via Serper for direct mentions of candidate email or colleague email samples."""
    if not serper_api_key or not domain:
        return [], [], []
    direct_hits: list[str] = []
    peer_hits: list[str] = []
    sources: list[EvidenceSource] = []
    email_re = re.compile(rf"[a-zA-Z0-9._%+-]+@{re.escape(domain)}", re.I)

    queries = [
        ("direct", f'site:{domain} "{candidate_name}" "@{domain}"'),
        ("peer", f'site:{domain} "@{domain}"'),
    ]
    _, last = split_name(candidate_name)

    for kind, q in queries:
        try:
            resp = await client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": serper_api_key, "Content-Type": "application/json"},
                json={"q": q, "num": 5},
                timeout=8.0,
            )
            if resp.status_code != 200:
                continue
            for item in resp.json().get("organic", []):
                blob = f"{item.get('title', '')} {item.get('snippet', '')}"
                found = email_re.findall(blob)
                for addr in found:
                    addr_l = addr.lower()
                    if kind == "direct" or (last and last.lower() in addr_l.split("@")[0]):
                        direct_hits.append(addr_l)
                        sources.append(
                            EvidenceSource(
                                label="Exact Firm-Domain Email Match",
                                url=item.get("link", f"https://{domain}"),
                                source_type="web_search",
                                status="verified",
                                snippet=item.get("snippet", "")[:200],
                            )
                        )
                    else:
                        peer_hits.append(addr_l)
        except Exception:
            continue
    return list(dict.fromkeys(direct_hits)), list(dict.fromkeys(peer_hits)), sources


async def verify_professional_email(
    candidate_name: str,
    firm_domain: str,
    direct_candidates: list[str],
    peer_candidates: list[str] | None = None,
    domain_verified: bool = False,
    is_us_attorney: bool = True,
    serper_api_key: str = "",
    hunter_api_key: str = "",
) -> EmailCandidate:
    """Resolve and verify an attorney's professional email with transparent source provenance."""
    first, last = split_name(candidate_name)
    sources: list[EvidenceSource] = []
    domain = firm_domain.strip().lower()

    if not domain and direct_candidates:
        domain = direct_candidates[0].split("@")[-1].lower()

    mx_hosts = await asyncio.to_thread(lookup_mx_records, domain) if domain else []
    gateway, catch_all_risk = detect_mail_gateway(mx_hosts)

    if domain:
        sources.append(
            EvidenceSource(
                label=f"DNS MX Check ({domain})",
                url=f"https://mxtoolbox.com/SuperTool.aspx?action=mx%3a{quote_plus(domain)}",
                source_type="dns_mx",
                status="verified" if mx_hosts else "needs_review",
                snippet=(
                    f"Gateway: {gateway}; MX: {', '.join(mx_hosts[:3])}"
                    if mx_hosts
                    else "No MX records resolved for firm domain."
                ),
            )
        )

    # Layer 1: Direct extraction from firm bio / vCard / NY Open Data
    for addr in direct_candidates:
        if last and last.lower() in addr.split("@")[0].lower():
            return EmailCandidate(
                email=addr,
                confidence="high" if mx_hosts else "medium",
                confidence_score=0.95 if mx_hosts else 0.78,
                method="direct_firm_source",
                mx_hosts=mx_hosts,
                mail_gateway=gateway,
                is_catch_all_risk=catch_all_risk,
                sources=sources,
                notes=(
                    "Email extracted directly from authoritative firm bio/vCard/bar record and MX-validated."
                    + (" Note: Firm uses an enterprise catch-all gateway; confirm spelling before sending." if catch_all_risk else "")
                ),
            )

    # Layer 2: Serper domain-specific email search + Hunter.io + Peer Pattern Inference
    async with httpx.AsyncClient() as client:
        direct_serper, peer_emails, serper_sources = await search_firm_emails_serper(
            client, candidate_name, domain, serper_api_key
        )
        sources.extend(serper_sources)
        if direct_serper:
            return EmailCandidate(
                email=direct_serper[0],
                confidence="high" if mx_hosts else "medium",
                confidence_score=0.90 if mx_hosts else 0.72,
                method="firm_domain_search",
                mx_hosts=mx_hosts,
                mail_gateway=gateway,
                is_catch_all_risk=catch_all_risk,
                sources=sources,
                notes="Exact email address found indexed on the law firm's own domain.",
            )

        hunter_data = await query_hunter_email(client, first, last, domain, hunter_api_key)
        if hunter_data and hunter_data.get("email"):
            score = int(hunter_data.get("score", 70)) / 100.0
            hunter_sources = hunter_data.get("sources") or []
            for hs in hunter_sources[:2]:
                if isinstance(hs, dict) and hs.get("uri"):
                    sources.append(
                        EvidenceSource(
                            label="Hunter.io Pattern Source",
                            url=str(hs["uri"]),
                            source_type="hunter_api",
                            status="found",
                            snippet=f"Pattern source extracted on {hs.get('extracted_on', 'recent crawl')}",
                        )
                    )
            return EmailCandidate(
                email=str(hunter_data["email"]).lower(),
                confidence="high" if score >= 0.8 else "medium",
                confidence_score=round(score, 2),
                method="hunter_api",
                mx_hosts=mx_hosts,
                mail_gateway=gateway,
                is_catch_all_risk=catch_all_risk,
                sources=sources,
                notes=f"Resolved via Hunter Email Finder (confidence {int(score * 100)}%).",
            )

        inferred_pattern = infer_pattern_from_samples(list(peer_candidates or []) + peer_emails, domain)
        total_peer_samples = list(dict.fromkeys(list(peer_candidates or []) + peer_emails))
        if inferred_pattern and first and last and domain:
            inferred_email = apply_email_pattern(first, last, domain, inferred_pattern)
            sources.append(
                EvidenceSource(
                    label=f"Peer Pattern Inference ({inferred_pattern}@{domain})",
                    url=f"https://www.google.com/search?q={quote_plus(f'site:{domain} \"@{domain}\"')}",
                    source_type="web_search",
                    status="found",
                    snippet=f"Inferred from {len(total_peer_samples)} colleague email(s) on {domain} ({', '.join(total_peer_samples[:2])}).",
                )
            )
            return EmailCandidate(
                email=inferred_email,
                confidence="medium" if mx_hosts and not catch_all_risk else "low",
                confidence_score=0.76 if mx_hosts and not catch_all_risk else 0.60,
                method=f"peer_pattern_{inferred_pattern}",
                mx_hosts=mx_hosts,
                mail_gateway=gateway,
                is_catch_all_risk=catch_all_risk,
                sources=sources,
                notes=(
                    f"Inferred from {len(total_peer_samples)} colleague email(s) on {domain} ({inferred_pattern}). "
                    + ("Enterprise gateway (Proofpoint/Mimecast) blocks deterministic SMTP mailbox probing; verify on firm bio before sending." if catch_all_risk else "Verify on firm bio before sending.")
                ),
            )

    # Layer 3 Confidence Gate: only suggest standard law firm convention if domain and attorney status are verified
    if domain and first and last and domain_verified and mx_hosts and is_us_attorney:
        guessed = apply_email_pattern(first, last, domain, "first.last")
        return EmailCandidate(
            email=guessed,
            confidence="low",
            confidence_score=0.45,
            method="standard_law_firm_convention_fallback",
            mx_hosts=mx_hosts,
            mail_gateway=gateway,
            is_catch_all_risk=catch_all_risk,
            sources=sources,
            notes=(
                "No public email address scraped directly; generated standard BigLaw first.last@domain candidate on verified firm domain. "
                "Human reviewer should confirm on the linked firm bio or via Hunter."
            ),
        )

    lookup_q = quote_plus(f'"{candidate_name}" {domain or ""} email attorney')
    sources.append(
        EvidenceSource(
            label="Manual Email Lookup Query",
            url=f"https://www.google.com/search?q={lookup_q}",
            source_type="web_search",
            status="needs_review",
            snippet="Unverified domain or non-attorney author blocked from synthetic email guessing.",
        )
    )
    return EmailCandidate(
        email="",
        confidence="unverified",
        confidence_score=0.0,
        method="manual_lookup_required",
        mx_hosts=mx_hosts,
        mail_gateway=gateway,
        is_catch_all_risk=catch_all_risk,
        sources=sources,
        notes="Withheld synthetic guess because firm domain or attorney standing was not reliably verified. Use the lookup link above.",
    )
