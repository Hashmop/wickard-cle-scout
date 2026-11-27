"""Article, client alert, and YouTube talk extraction + attorney attribution."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Optional
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
import httpx
from pydantic import BaseModel
from youtube_transcript_api import YouTubeTranscriptApi

from backend.models import ExtractedWork, TopicSignal


class _AttributionSchema(BaseModel):
    candidate_name: str = ""
    candidate_role: str = ""
    law_firm: str = ""
    firm_domain: str = ""
    published_date: str = ""


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Parse standard YouTube watch, short, or live URLs for the 11-char video ID."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        return vid or None
    if "youtube.com" in host:
        if parsed.path.startswith("/watch"):
            return parse_qs(parsed.query).get("v", [None])[0]
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"live", "shorts", "embed"}:
            return parts[1]
    return None


async def fetch_youtube_work(client: httpx.AsyncClient, signal: TopicSignal) -> Optional[ExtractedWork]:
    """Fetch YouTube oEmbed metadata + spoken transcript for CLE talk signals."""
    vid = extract_youtube_video_id(signal.url)
    if not vid:
        return None
    title = signal.title
    channel = ""
    try:
        oembed = await client.get(
            f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json",
            timeout=8.0,
        )
        if oembed.status_code == 200:
            meta = oembed.json()
            title = meta.get("title", title)
            channel = meta.get("author_name", "")
    except Exception:
        pass

    transcript_text = ""
    try:
        transcript_items = await asyncio.wait_for(
            asyncio.to_thread(YouTubeTranscriptApi.get_transcript, vid),
            timeout=6.0,
        )
        transcript_text = " ".join(seg.get("text", "") for seg in transcript_items)
    except Exception:
        transcript_text = signal.summary or title

    return ExtractedWork(
        signal=signal,
        article_title=title,
        article_url=signal.url,
        full_text=transcript_text[:20000],
        word_count=len(transcript_text.split()),
        candidate_name=signal.raw_author_hint,
        candidate_role="Speaker / Panelist",
        law_firm=signal.firm_hint or channel,
        published_date=signal.published_at,
        extraction_method="youtube_transcript",
    )


MEDIA_OUTLETS = {
    "aba journal",
    "reuters",
    "law360",
    "bloomberg law",
    "associated press",
    "lawnext",
    "jd supra",
    "national law review",
}

SKIP_HOSTS = {
    "jdsupra.com",
    "natlawreview.com",
    "abajournal.com",
    "abajournal.co",
    "lawnext.com",
    "law360.com",
    "reuters.com",
    "bloomberg.com",
    "feedburner.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "youtube.com",
    "youtu.be",
    "google.com",
    "news.google.com",
    "federalregister.gov",
    "w3.org",
    "schema.org",
    "creativecommons.org",
    "vimeo.com",
    "apple.com",
    "rebrand.ly",
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "ow.ly",
    "lnkd.in",
    "rb.gy",
    "hubs.ly",
    "hubs.la",
    "buff.ly",
    "dlvr.it",
    "goo.gl",
    "shorturl.at",
    "hubspot.com",
    "mailchi.mp",
    "constantcontact.com",
    "eventbrite.com",
    "zoom.us",
    "calendly.com",
    "amazonaws.com",
    "cloudfront.net",
}

LEGAL_TITLES_RE = re.compile(
    r"\b(Partner|Member|Shareholder|Of\s+Counsel|Special\s+Counsel|Senior\s+Counsel|Counsel|Attorney|Associate|Chair|Professor)\b",
    re.I,
)
VENDOR_TITLES_RE = re.compile(
    r"\b(Chief\s+Innovation|Chief\s+Executive|Chief\s+Marketing|CEO|CTO|CMO|CIO|Director\s+of\s+Marketing|Product\s+Manager)\b",
    re.I,
)


def parse_author_attribution_string(raw: str) -> tuple[str, str, str]:
    """Parse multi-author or comma-delimited bylines into the best attorney (name, role, firm)."""
    if not raw:
        return "", "", ""
    cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", raw).strip()
    segments = [s.strip() for s in re.split(r"\s+and\s+|;\s*", cleaned) if s.strip()]
    best_score = -999
    best_tuple = ("", "", "")
    for seg in segments:
        parts = [p.strip() for p in seg.split(",") if p.strip()]
        cand_name = parts[0] if parts else ""
        cand_role = parts[1] if len(parts) >= 2 else ""
        cand_firm = parts[2] if len(parts) >= 3 else ""
        if len(parts) == 2 and not LEGAL_TITLES_RE.search(parts[1]) and not VENDOR_TITLES_RE.search(parts[1]):
            cand_firm = parts[1]
            cand_role = ""
        score = 0
        if LEGAL_TITLES_RE.search(seg):
            score += 5
        if VENDOR_TITLES_RE.search(seg):
            score -= 4
        if cand_name and len(cand_name.split()) in {2, 3, 4}:
            score += 1
        if score > best_score:
            best_score = score
            best_tuple = (cand_name, cand_role, cand_firm)
    return best_tuple


def _heuristic_attribution(text: str, html_soup: Optional[BeautifulSoup], signal: TopicSignal) -> tuple[str, str, str, str, str, str]:
    """Extract (candidate_name, role, law_firm, published_date, jdsupra_author_url, jdsupra_profile_url)."""
    name, role, firm = parse_author_attribution_string(signal.raw_author_hint)
    if not firm and signal.firm_hint:
        firm = signal.firm_hint
    pub_date = signal.published_at
    jdsupra_author_url = ""
    jdsupra_profile_url = ""

    if html_soup is not None:
        # 0. JD Supra structural title ("Article | Firm Name - JDSupra") and author/profile links
        if not firm and html_soup.title and html_soup.title.string:
            title_str = html_soup.title.string.strip()
            jds_title_m = re.search(r"\|\s*([^|-]+?)\s*-\s*JD\s*Supra\s*$", title_str, re.I)
            if jds_title_m:
                firm = jds_title_m.group(1).strip()
        first_author_href = ""
        first_author_name = ""
        for a in html_soup.find_all("a", href=True):
            href = str(a["href"])
            link_txt = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
            if "/authors/" in href and link_txt and "jdsupra.com" in signal.url.lower():
                full_author_href = f"https://www.jdsupra.com{href}" if href.startswith("/") else href
                if not first_author_href:
                    first_author_href = full_author_href
                    first_author_name = link_txt
                if name and name.lower() in link_txt.lower():
                    jdsupra_author_url = full_author_href
            if "/profile/" in href and "_docs" in href and link_txt:
                if not jdsupra_profile_url and "jdsupra.com" in signal.url.lower():
                    jdsupra_profile_url = f"https://www.jdsupra.com{href}" if href.startswith("/") else href
                if not firm:
                    firm = link_txt
        if not name and first_author_name:
            name = first_author_name
        if not jdsupra_author_url and first_author_href:
            jdsupra_author_url = first_author_href
            if first_author_name:
                name = first_author_name

        # 1. JSON-LD NewsArticle / Article schema
        for script in html_soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                raw = json.loads(script.string or "{}")
                items = raw if isinstance(raw, list) else [raw]
                for obj in items:
                    if not isinstance(obj, dict):
                        continue
                    if not pub_date and obj.get("datePublished"):
                        pub_date = str(obj["datePublished"])
                    author = obj.get("author")
                    if isinstance(author, list) and author:
                        author = author[0]
                    if isinstance(author, dict) and not name:
                        name = str(author.get("name", "")).strip()
                    elif isinstance(author, str) and not name:
                        name = author.strip()
                    pub = obj.get("publisher")
                    if isinstance(pub, dict) and not firm:
                        pub_name = str(pub.get("name", "")).strip()
                        if pub_name.lower() not in MEDIA_OUTLETS:
                            firm = pub_name
            except Exception:
                continue

        # 2. Meta author tags
        if not name:
            meta_author = html_soup.find("meta", attrs={"name": re.compile(r"^author$", re.I)})
            if meta_author and meta_author.get("content"):
                name = str(meta_author["content"]).strip()

    # 3. Markdown / text byline patterns across full document (top header + bottom bio block)
    scan_text = text if len(text) <= 24000 else f"{text[:12000]}\n{text[-12000:]}"
    if not name:
        m = re.search(
            r"(?:^|\n)\s*(?:By|Author[s]?[:\s]+)\s*([A-Z][a-zA-Z.'-]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-zA-Z.'-]+)",
            scan_text,
        )
        if m:
            name = m.group(1).strip()

    # Fallback: match name appearing immediately above a personal contact email near article tail
    if not name:
        lines = [ln.strip() for ln in scan_text[-4500:].splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            em = re.search(r"\b([a-z0-9._%+-]+)@([a-z0-9.-]+\.[a-z]{2,})\b", ln, re.I)
            if em and idx > 0:
                local_low = em.group(1).lower()
                for back in range(1, min(4, idx + 1)):
                    cand = lines[idx - back]
                    if re.fullmatch(r"[A-Z][a-zA-Z.'-]+(?:\s+[A-Z]\.?)?\s+[A-Z][a-zA-Z.'-]+", cand):
                        last_tok = cand.split()[-1].lower().strip(".")
                        if len(last_tok) >= 3 and last_tok in local_low:
                            name = cand
                            break
                if name:
                    break

    if not firm:
        firm_match = re.search(
            r"\b([A-Z][A-Za-z0-9&.,'\-\s]{2,45}\s+(?:LLP|PLLC|P\.C\.|PC|LLC|P\.A\.|Law\s+Firm|Law\s+Group))\b",
            scan_text,
        )
        if firm_match:
            firm = firm_match.group(1).strip()
    # JD Supra openings frequently start with "<Firm Name> attended..." or "<Firm Name> recently..." or "... | <Firm Name>"
    if not firm:
        amp_firm = re.search(r"\b([A-Z][a-zA-Z.'-]+\s+&\s+[A-Z][a-zA-Z.'-]+(?:\s+(?:LLP|PLLC|PC))?)\b", scan_text[:1500])
        if amp_firm:
            firm = amp_firm.group(1).strip()

    if firm.lower() in MEDIA_OUTLETS:
        firm = ""

    if not role:
        role_match = LEGAL_TITLES_RE.search(scan_text)
        if role_match:
            role = role_match.group(1)

    return name, role, firm, pub_date, jdsupra_author_url, jdsupra_profile_url


def _is_valid_firm_host(host: str) -> bool:
    """Ensure domain is well-formed, not a truncated TLD, government/media, or aggregator host."""
    h = host.lower().removeprefix("www.").strip(".")
    if not h or "." not in h:
        return False
    tld = h.rsplit(".", 1)[-1]
    if len(tld) < 2 or tld in {"gov", "mil"} or (tld == "co" and h.endswith("journal.co")):
        return False
    if any(h == s or h.endswith(f".{s}") for s in SKIP_HOSTS):
        return False
    if "surveymonkey" in h or "spotlight." in h:
        return False
    return True


def _infer_firm_domain(html_soup: Optional[BeautifulSoup], text: str, article_url: str, law_firm: str) -> str:
    """Best-effort detection of the attorney's law firm website domain."""
    from collections import Counter

    firm_tokens = [
        t.lower()
        for t in re.findall(r"[A-Za-z]{3,}", law_firm)
        if t.lower() not in {"llp", "llc", "pllc", "law", "firm", "group", "and", "the"}
    ]

    counts: Counter[str] = Counter()
    if html_soup is not None:
        for a in html_soup.find_all("a", href=True):
            href = str(a["href"])
            if href.startswith("http"):
                host = urlparse(href).netloc.lower().removeprefix("www.")
                if _is_valid_firm_host(host):
                    counts[host] += 2

    for url_match in re.findall(r"https?://([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", text):
        host = url_match.lower().removeprefix("www.")
        if _is_valid_firm_host(host):
            counts[host] += 1

    # Prefer corporate domain over firm microsite/blog domains (e.g. alston.com over alstonprivacy.com)
    def _is_blog_microsite(h: str) -> bool:
        return any(word in h for word in ("privacy", "blog", "news", "insight", "spotlight"))

    if firm_tokens:
        matching = [h for h, _ in counts.most_common() if any(tok in h for tok in firm_tokens)]
        non_blog = [h for h in matching if not _is_blog_microsite(h)]
        if non_blog:
            return non_blog[0]
        if matching:
            return matching[0]

    # If hosted directly on the firm's own blog/domain
    article_host = urlparse(article_url).netloc.lower().removeprefix("www.")
    if _is_valid_firm_host(article_host):
        return article_host

    # Only accept an outbound link when law firm isn't identified if it appeared heavily on a legal aggregator (like JD Supra)
    if "jdsupra.com" in article_url.lower():
        for host, count in counts.most_common():
            if not _is_blog_microsite(host) and count >= 2:
                return host
    return ""


async def _resolve_firm_domain_via_probe(client: httpx.AsyncClient, law_firm: str) -> str:
    """Zero-key fallback: probe clean firm domain guesses (e.g. 'Alston & Bird' -> alston.com)."""
    tokens = [
        t.lower()
        for t in re.findall(r"[A-Za-z]{3,}", law_firm)
        if t.lower() not in {"llp", "llc", "pllc", "law", "firm", "group", "and", "the"}
    ]
    if not tokens:
        return ""
    guesses = [f"{tokens[0]}.com"]
    if len(tokens) >= 2:
        guesses.append(f"{tokens[0]}{tokens[1]}.com")
        guesses.append(f"{tokens[0]}law.com")
    for domain in dict.fromkeys(guesses):
        try:
            resp = await client.get(
                f"https://www.{domain}",
                timeout=4.5,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if resp.status_code < 400 and tokens[0] in resp.text.lower()[:8000]:
                final_host = urlparse(str(resp.url)).netloc.lower().removeprefix("www.")
                if _is_valid_firm_host(final_host):
                    return final_host
        except Exception:
            continue
    return ""


async def _llm_refine_attribution(
    text: str,
    signal: TopicSignal,
    gemini_api_key: str,
    gemini_model: str,
) -> Optional[_AttributionSchema]:
    """Use Gemini structured output when heuristics miss author/firm attribution."""
    if not gemini_api_key:
        return None
    from google import genai

    def _call() -> Optional[_AttributionSchema]:
        client = genai.Client(
            api_key=gemini_api_key,
            http_options={"timeout": 8000, "retry_options": {"attempts": 1}},
        )
        excerpt = text if len(text) <= 9500 else f"{text[:5000]}\n\n[...middle omitted...]\n\n{text[-4500:]}"
        prompt = (
            "Extract the primary U.S. attorney author (not a firm marketing account) from this legal article excerpt. "
            "Leave candidate_name blank if no individual attorney is named.\n\n"
            f"Title: {signal.title}\nURL: {signal.url}\n\nExcerpt:\n{excerpt}"
        )
        for model_name in dict.fromkeys(["gemini-3.5-flash-lite", gemini_model]):
            try:
                interaction = client.interactions.create(
                    model=model_name,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": _AttributionSchema.model_json_schema(),
                    },
                    store=False,
                    timeout=8.0,
                )
                if interaction.output_text:
                    return _AttributionSchema.model_validate_json(interaction.output_text)
            except Exception:
                continue
        return None

    try:
        return await asyncio.wait_for(asyncio.to_thread(_call), timeout=10.0)
    except Exception:
        return None


async def _fetch_jdsupra_links(
    client: httpx.AsyncClient,
    author_url: str,
    profile_url: str,
) -> tuple[str, str]:
    """Resolve official attorney bio URL ('View Bio') and law firm domain ('Website') from JD Supra pages."""
    import asyncio

    bio_url = ""
    firm_domain = ""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"}

    async def _get_author_bio() -> str:
        if not author_url:
            return ""
        try:
            r = await client.get(author_url, headers=headers, timeout=6.0, follow_redirects=True)
            if r.status_code == 200:
                s = BeautifulSoup(r.text, "html.parser")
                for a in s.find_all("a", href=True):
                    txt = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).lower()
                    if "view bio" in txt and str(a["href"]).startswith("http"):
                        return str(a["href"])
        except Exception:
            pass
        return ""

    async def _get_firm_website() -> str:
        if not profile_url:
            return ""
        try:
            r = await client.get(profile_url, headers=headers, timeout=6.0, follow_redirects=True)
            if r.status_code == 200:
                s = BeautifulSoup(r.text, "html.parser")
                for a in s.find_all("a", href=True):
                    txt = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).lower()
                    if txt == "website" and str(a["href"]).startswith("http"):
                        host = urlparse(str(a["href"])).netloc.lower().removeprefix("www.")
                        if _is_valid_firm_host(host):
                            return host
        except Exception:
            pass
        return ""

    bio_url, firm_domain = await asyncio.gather(_get_author_bio(), _get_firm_website())
    if not firm_domain and bio_url:
        host = urlparse(bio_url).netloc.lower().removeprefix("www.")
        if _is_valid_firm_host(host):
            firm_domain = host
    return bio_url, firm_domain


_NOISE_EMAIL_DOMAINS = (
    "jdsupra.com",
    "natlawreview.com",
    "abajournal.com",
    "law.com",
    "reuters.com",
    "bloomberglaw.com",
    "einpresswire.com",
    "prnewswire.com",
    "businesswire.com",
    "globenewswire.com",
    "example.com",
    "w3.org",
    "schema.org",
)
_NOISE_EMAIL_LOCALS = {
    "info",
    "contact",
    "support",
    "help",
    "noreply",
    "no-reply",
    "webmaster",
    "admin",
    "editorial",
    "editor",
    "news",
    "press",
    "media",
    "privacy",
    "cookies",
    "marketing",
    "events",
    "hello",
    "office",
}
_COOKIE_LINE_RE = re.compile(
    r"(?:uses cookies to track usage|confirm your consent to the NLR|Accept all Cookies|Reject All Cookies|Cookie Policy|Manage Consent Settings)",
    re.I,
)


def _strip_cookie_and_preamble(raw_text: str) -> str:
    """Strip Jina Reader header preamble and cookie-consent overlay banners."""
    clean_lines: list[str] = []
    in_preamble = True
    for line in raw_text.splitlines():
        stripped = line.strip()
        if in_preamble and re.match(
            r"^(?:Title|URL Source|Published Time|Warning|Markdown Content):",
            stripped,
            re.I,
        ):
            continue
        if in_preamble and not stripped:
            continue
        in_preamble = False
        if _COOKIE_LINE_RE.search(stripped):
            continue
        clean_lines.append(line)
    return "\n".join(clean_lines)


def _extract_inline_emails(text: str) -> list[str]:
    """Extract non-generic contact emails printed anywhere on the cleaned page."""
    found: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", text):
        email = m.group(1).lower().rstrip(".,;:")
        local, domain = email.split("@", 1)
        if local in _NOISE_EMAIL_LOCALS or any(domain == d or domain.endswith(f".{d}") for d in _NOISE_EMAIL_DOMAINS):
            continue
        if email not in seen:
            seen.add(email)
            found.append(email)
    return found


async def extract_work(
    signal: TopicSignal,
    jina_api_key: str = "",
    gemini_api_key: str = "",
    gemini_model: str = "gemini-4-hydrogen",
) -> Optional[ExtractedWork]:
    """Fetch clean article/talk content and extract attorney & firm attribution."""
    async with httpx.AsyncClient() as client:
        if signal.source_type == "youtube" or extract_youtube_video_id(signal.url):
            yt_work = await fetch_youtube_work(client, signal)
            if yt_work:
                return yt_work

        markdown_text = ""
        method = "jina_reader"
        headers = {"Accept": "text/markdown", "User-Agent": "WickardCLEScout/1.0"}
        if jina_api_key:
            headers["Authorization"] = f"Bearer {jina_api_key}"

        try:
            jina_resp = await client.get(
                f"https://r.jina.ai/{signal.url}",
                headers=headers,
                timeout=14.0,
                follow_redirects=True,
            )
            if jina_resp.status_code == 200 and len(jina_resp.text.strip()) > 250:
                markdown_text = jina_resp.text.strip()
        except Exception:
            pass

        html_soup: Optional[BeautifulSoup] = None
        try:
            direct_resp = await client.get(
                signal.url,
                timeout=10.0,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"},
            )
            if direct_resp.status_code == 200 and "text/html" in direct_resp.headers.get("content-type", ""):
                html_soup = BeautifulSoup(direct_resp.text, "html.parser")
                if not signal.title or signal.title == signal.url:
                    if html_soup.title and html_soup.title.string:
                        signal.title = html_soup.title.string.strip()
                if not markdown_text:
                    method = "bs4_direct"
                    for tag in html_soup(["script", "style", "nav", "footer", "header"]):
                        tag.decompose()
                    main = html_soup.find("article") or html_soup.find("main") or html_soup.body
                    markdown_text = main.get_text("\n", strip=True) if main else ""
        except Exception:
            pass

        stripped_md = _strip_cookie_and_preamble(markdown_text)
        name, role, firm, pub_date, jds_author_url, jds_profile_url = _heuristic_attribution(
            stripped_md, html_soup, signal
        )
        known_bio_url, jds_firm_domain = await _fetch_jdsupra_links(client, jds_author_url, jds_profile_url)
        firm_domain = jds_firm_domain or _infer_firm_domain(html_soup, markdown_text, signal.url, firm)
        if (not firm_domain or any(w in firm_domain for w in ("privacy", "blog", "insight"))) and firm:
            probed = await _resolve_firm_domain_via_probe(client, firm)
            if probed:
                firm_domain = probed

    if (not name or not firm) and gemini_api_key:
        refined = await _llm_refine_attribution(stripped_md, signal, gemini_api_key, gemini_model)
        if refined:
            name = name or refined.candidate_name
            role = role or refined.candidate_role
            firm = firm or refined.law_firm
            firm_domain = firm_domain or refined.firm_domain
            pub_date = pub_date or refined.published_date

    cleaned_text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", stripped_md)
    cleaned_text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1", cleaned_text)
    cleaned_text = re.sub(r"^#{1,6}\s+", "", cleaned_text, flags=re.M)
    cleaned_text = re.sub(r"[*_`]{1,3}", "", cleaned_text)
    cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text).strip()
    inline_emails = _extract_inline_emails(cleaned_text)
    if not firm_domain and inline_emails and name:
        last_tok = name.split()[-1].lower().strip(".")
        for em in inline_emails:
            local, dom = em.split("@", 1)
            if len(last_tok) >= 3 and last_tok in local and _is_valid_firm_host(dom):
                firm_domain = dom
                break
    return ExtractedWork(
        signal=signal,
        article_title=signal.title,
        article_url=signal.url,
        full_text=cleaned_text[:25000],
        word_count=len(cleaned_text.split()),
        candidate_name=name,
        candidate_role=role,
        law_firm=firm,
        firm_domain=firm_domain,
        known_bio_url=known_bio_url,
        jdsupra_profile_url=jds_profile_url,
        inline_emails=inline_emails,
        published_date=pub_date,
        extraction_method=method,
    )
