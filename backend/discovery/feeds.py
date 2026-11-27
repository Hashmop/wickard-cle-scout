"""Weekly and on-demand discovery of timely legal topics, articles, and talks."""

from __future__ import annotations

import asyncio
from difflib import SequenceMatcher
import html
import re
from typing import Iterable
from urllib.parse import quote_plus

import feedparser
import httpx

from backend.models import TopicSignal


JDSUPRA_FEEDS: dict[str, str] = {
    "AI Regulation & Legal Ethics": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=ScienceComputersTechnology",
    "Intellectual Property": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=IntellectualProperty",
    "Privacy & Cybersecurity": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=PrivacySecurity",
    "Energy, Data Centers & Environment": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=Environmental",
    "Labor & Employment": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=LaborEmployment",
    "All Practice Areas": "https://www.jdsupra.com/resources/syndication/docsRSSFeed.aspx?ftype=ScienceComputersTechnology",
}

LEGAL_NEWS_FEEDS: list[tuple[str, str]] = [
    ("LawNext Legal Tech", "https://www.lawnext.com/feed"),
    ("ABA Journal Daily News", "https://feeds.feedburner.com/abajournal/dailynews"),
]

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _clean_html(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_jdsupra_hints(title: str, summary: str) -> tuple[str, str]:
    """Extract best-effort author and law firm hints from JD Supra feed metadata."""
    # Common patterns: "Article Title - Firm Name" or "By Name of Firm LLP"
    firm_hint = ""
    author_hint = ""
    by_match = re.search(
        r"\bBy\s+([A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){1,3})(?:\s*(?:,|of|at|\||—|-)\s*([A-Z][^.;\n]{2,60}))?",
        f"{title}. {summary}",
    )
    if by_match:
        author_hint = by_match.group(1).strip()
        if by_match.group(2):
            firm_hint = by_match.group(2).strip(" ,.-|")
    if not firm_hint and " - " in title:
        tail = title.rsplit(" - ", 1)[-1].strip()
        if any(tok in tail for tok in ("LLP", "LLC", "P.C.", "PC", "PLLC", "Law", "Firm", "Group")):
            firm_hint = tail
    return author_hint, firm_hint


def parse_rss_entries(xml_text: str, source_name: str, source_type: str = "rss") -> list[TopicSignal]:
    """Parse RSS/Atom XML text into normalized TopicSignal objects."""
    parsed = feedparser.parse(xml_text)
    signals: list[TopicSignal] = []
    for entry in parsed.entries[:15]:
        title = _clean_html(getattr(entry, "title", ""))
        link = getattr(entry, "link", "").strip()
        if not title or not link:
            continue
        summary = _clean_html(getattr(entry, "summary", "") or getattr(entry, "description", ""))
        published = getattr(entry, "published", "") or getattr(entry, "updated", "")
        raw_author = getattr(entry, "author", "") or ""
        hint_author, hint_firm = _extract_jdsupra_hints(title, summary)
        if not raw_author and hint_author:
            raw_author = hint_author
        tags = [t.term for t in getattr(entry, "tags", []) if getattr(t, "term", None)][:5]
        signals.append(
            TopicSignal(
                title=title,
                url=link,
                source_name=source_name,
                source_type=source_type if source_type in {"rss", "google_news"} else "rss",
                published_at=str(published),
                summary=summary[:600],
                raw_author_hint=raw_author,
                firm_hint=hint_firm,
                topic_tags=tags,
            )
        )
    return signals


async def fetch_rss_feed(client: httpx.AsyncClient, source_name: str, url: str, source_type: str = "rss") -> list[TopicSignal]:
    """Fetch and parse a single RSS feed URL safely."""
    try:
        resp = await client.get(
            url,
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": BROWSER_UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"},
        )
        if resp.status_code >= 400:
            return []
        return parse_rss_entries(resp.text, source_name=source_name, source_type=source_type)
    except Exception:
        return []


async def fetch_federal_register_signals(client: httpx.AsyncClient, term: str) -> list[TopicSignal]:
    """Query Federal Register JSON API for timely regulatory developments."""
    search_term = term.strip() or "artificial intelligence"
    url = (
        "https://www.federalregister.gov/api/v1/documents.json"
        f"?per_page=5&order=newest&conditions[term]={quote_plus(search_term)}"
    )
    try:
        resp = await client.get(url, timeout=10.0)
        if resp.status_code >= 400:
            return []
        data = resp.json()
        out: list[TopicSignal] = []
        for doc in data.get("results", []):
            title = doc.get("title", "").strip()
            html_url = doc.get("html_url", "").strip()
            if not title or not html_url:
                continue
            agencies = ", ".join(a.get("name", "") for a in doc.get("agencies", []) if a.get("name"))
            abstract = doc.get("abstract") or ""
            out.append(
                TopicSignal(
                    title=title,
                    url=html_url,
                    source_name=f"Federal Register ({agencies or 'U.S. Agency'})",
                    source_type="federal_register",
                    published_at=doc.get("publication_date", ""),
                    summary=abstract[:500],
                    topic_tags=[doc.get("type", "Notice")],
                )
            )
        return out
    except Exception:
        return []


async def fetch_serper_signals(
    client: httpx.AsyncClient,
    serper_api_key: str,
    query: str,
    include_youtube: bool = True,
) -> list[TopicSignal]:
    """Search recent attorney articles and talks via Serper.dev (if API key configured)."""
    if not serper_api_key:
        return []

    search_queries = [
        ("serper", f'(site:jdsupra.com/legalnews OR site:natlawreview.com) -inurl:press-releases -inurl:wire {query}'),
    ]
    if include_youtube:
        search_queries.append(
            ("youtube", f'site:youtube.com {query} legal OR attorney OR law CLE OR panel'),
        )

    signals: list[TopicSignal] = []
    for source_type, q in search_queries:
        for tbs in ("qdr:m", "qdr:y"):
            try:
                resp = await client.post(
                    "https://google.serper.dev/search",
                    headers={"X-API-KEY": serper_api_key, "Content-Type": "application/json"},
                    json={"q": q, "num": 8, "tbs": tbs},
                    timeout=10.0,
                )
                if resp.status_code >= 400:
                    continue
                payload = resp.json()
                added = 0
                for item in payload.get("organic", []):
                    link = item.get("link", "").strip()
                    title = item.get("title", "").strip()
                    if not link or not title or "google.com/goto" in link.lower():
                        continue
                    signals.append(
                        TopicSignal(
                            title=title,
                            url=link,
                            source_name="YouTube Panel/Talk" if source_type == "youtube" else "Serper Legal Search",
                            source_type=source_type,  # type: ignore[arg-type]
                            published_at=item.get("date", ""),
                            summary=item.get("snippet", ""),
                        )
                    )
                    added += 1
                if added >= 2:
                    break
            except Exception:
                continue
    return signals


QUERY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "ai": ("ai", "artificial intelligence", "generative ai", "llm", "machine learning", "algorithmic"),
    "ethics": ("ethics", "candor", "rule 1.1", "rule 3.3", "professional responsibility", "aba"),
    "safety": ("safety", "governance", "risk", "alignment", "oversight", "guardrails"),
    "preemption": ("preemption", "preempt", "state law", "federal", "commerce clause"),
    "war": ("war", "wars", "warfare", "military", "defense", "national security", "pentagon", "armed conflict", "autonomous weapons"),
}


def _is_sponsored_entry(title: str, summary: str, author: str, url: str = "") -> bool:
    """Detect sponsored vendor content or promotional press-release wires."""
    lower_url = url.lower()
    if any(
        seg in lower_url
        for seg in (
            "/press-releases/",
            "/press-release/",
            "einpresswire.com",
            "prnewswire.com",
            "businesswire.com",
            "globenewswire.com",
        )
    ):
        return True
    blob = f"{title} {summary} {author}".lower()
    return any(
        marker in blob
        for marker in (
            "[sponsored post]",
            "[sponsored]",
            "sponsored post",
            "press release",
            "webinar replay",
            "ein presswire",
            "pr newswire",
            "business wire",
            "globenewswire",
        )
    )


def _fuzzy_term_match(term: str, haystack: str, haystack_words: list[str]) -> bool:
    """Match exact word boundary, synonym expansion, or typo-tolerant SequenceMatcher."""
    candidates = QUERY_SYNONYMS.get(term, (term,))
    for cand in candidates:
        if re.search(rf"\b{re.escape(cand)}\b", haystack):
            return True
    if len(term) >= 4:
        for w in haystack_words:
            if abs(len(w) - len(term)) <= 2 and SequenceMatcher(None, term, w).ratio() >= 0.78:
                return True
    return False


def topic_matches_text(topic_query: str, text: str) -> bool:
    """Return True if at least one meaningful topic_query term (or synonym) appears in text."""
    stop = {"and", "the", "for", "law", "legal", "all", "any", "practice", "area", "areas", "with", "about"}
    topic_terms = [t for t in re.findall(r"[a-z0-9]{2,}", (topic_query or "").lower()) if t not in stop]
    if not topic_terms:
        return True
    haystack = text.lower()
    haystack_words = re.findall(r"[a-z0-9]{3,}", haystack)
    # Require non-generic words when query combines 'AI' + another term (e.g. 'AI war' must match 'war')
    specific_terms = [t for t in topic_terms if t != "ai"]
    check_terms = specific_terms or topic_terms
    return any(_fuzzy_term_match(t, haystack, haystack_words) for t in check_terms)


def score_signal_relevance(signal: TopicSignal, topic_query: str, practice_area: str) -> float:
    """Rank signals prioritizing exact Focus Topic matches over generic practice-area defaults."""
    haystack = f"{signal.title} {signal.summary} {' '.join(signal.topic_tags)}".lower()
    haystack_words = re.findall(r"[a-z0-9]{3,}", haystack)
    stop = {"and", "the", "for", "law", "legal", "all", "any", "practice", "area", "areas"}

    topic_terms = [t for t in re.findall(r"[a-z0-9]{2,}", (topic_query or "").lower()) if t not in stop]
    area_terms = [t for t in re.findall(r"[a-z0-9]{2,}", (practice_area or "").lower()) if t not in stop]

    score = 0.0
    if topic_terms:
        specific_terms = [t for t in topic_terms if t != "ai"] or topic_terms
        specific_hits = sum(1 for t in set(specific_terms) if _fuzzy_term_match(t, haystack, haystack_words))
        all_hits = sum(1 for t in set(topic_terms) if _fuzzy_term_match(t, haystack, haystack_words))
        if specific_hits > 0:
            score += (all_hits / max(len(set(topic_terms)), 1)) * 12.0 + specific_hits * 4.0
        else:
            score -= 6.0

    if area_terms:
        area_hits = sum(1 for t in set(area_terms) if _fuzzy_term_match(t, haystack, haystack_words))
        score += (area_hits / max(len(set(area_terms)), 1)) * 2.0

    if _is_sponsored_entry(signal.title, signal.summary, signal.raw_author_hint):
        score -= 12.0

    # Attorney-authored commentary carries high CLE speaker value
    url_lower = signal.url.lower()
    if "jdsupra.com" in url_lower or "natlawreview.com" in url_lower:
        score += 3.5
    elif signal.source_type == "youtube":
        score += 2.5
    elif "abajournal.com" in url_lower:
        score -= 1.0
    elif signal.source_type == "rss":
        score += 1.0
    elif signal.source_type == "federal_register":
        score += 0.5

    if signal.raw_author_hint and "abajournal.com" not in url_lower:
        score += 1.2
    return round(score, 3)


def deduplicate_signals(signals: Iterable[TopicSignal]) -> list[TopicSignal]:
    """Deduplicate candidate URLs while preserving the first seen record."""
    seen: set[str] = set()
    unique: list[TopicSignal] = []
    for sig in signals:
        norm = sig.url.split("#")[0].rstrip("/").lower()
        if norm in seen:
            continue
        seen.add(norm)
        unique.append(sig)
    return unique


async def discover_signals(
    topic_query: str,
    practice_area: str,
    serper_api_key: str = "",
    include_youtube: bool = True,
) -> tuple[list[TopicSignal], list[str]]:
    """Gather and rank live legal topic + attorney speaker signals across free feeds."""
    warnings: list[str] = []
    effective_query = topic_query.strip() or practice_area or "artificial intelligence legal ethics"

    tasks = []
    async with httpx.AsyncClient() as client:
        rss_url = JDSUPRA_FEEDS.get(practice_area, JDSUPRA_FEEDS["AI Regulation & Legal Ethics"])
        tasks.append(fetch_rss_feed(client, f"JD Supra ({practice_area})", rss_url, "rss"))
        if rss_url != JDSUPRA_FEEDS["Privacy & Cybersecurity"]:
            tasks.append(fetch_rss_feed(client, "JD Supra (Privacy & Cyber)", JDSUPRA_FEEDS["Privacy & Cybersecurity"], "rss"))
        for feed_name, feed_url in LEGAL_NEWS_FEEDS:
            tasks.append(fetch_rss_feed(client, feed_name, feed_url, "rss"))

        # Query Google News RSS only when Serper isn't configured (avoid redirect wrapper links when JD Supra direct feeds cover the topic)
        if not serper_api_key:
            gnews_q = quote_plus(f'{effective_query} ("jdsupra" OR "natlawreview")')
            gnews_url = f"https://news.google.com/rss/search?q={gnews_q}&hl=en-US&gl=US&ceid=US:en"
            tasks.append(fetch_rss_feed(client, "Google News Legal RSS", gnews_url, "google_news"))
        tasks.append(fetch_federal_register_signals(client, effective_query))
        if serper_api_key:
            tasks.append(fetch_serper_signals(client, serper_api_key, effective_query, include_youtube=include_youtube))

        results = await asyncio.gather(*tasks, return_exceptions=True)

    raw_signals: list[TopicSignal] = []
    for res in results:
        if isinstance(res, list):
            raw_signals.extend(res)

    if not raw_signals:
        warnings.append("Live feeds returned zero items (network restricted or query too narrow).")
        return [], warnings

    deduped = deduplicate_signals(raw_signals)
    organic = [s for s in deduped if not _is_sponsored_entry(s.title, s.summary, s.raw_author_hint, s.url)]
    pool = organic if organic else deduped
    if len(organic) < len(deduped):
        warnings.append(f"Filtered out {len(deduped) - len(organic)} sponsored/vendor post(s) from feed results.")
    # Prefer attorney-authored articles/talks over pure Federal Register rules as speaker sources
    ranked = sorted(
        pool,
        key=lambda s: score_signal_relevance(s, topic_query, practice_area),
        reverse=True,
    )
    if topic_query.strip():
        if not any(topic_matches_text(topic_query, f"{s.title} {s.summary}") for s in ranked[:5]):
            warnings.append(
                f"No exact matches found for '{topic_query.strip()}' in recent legal feeds; showing closest available results."
            )
    return ranked[:12], warnings
