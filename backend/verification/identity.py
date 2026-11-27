"""U.S. attorney identity verification across firm bios, vCards, JSON-LD, NY Open Data, and CourtListener."""

from __future__ import annotations

import json
import re
from typing import Optional
from urllib.parse import quote_plus, urljoin, urlparse

from bs4 import BeautifulSoup
import httpx

from backend.models import AttorneyVerification, EvidenceSource, ExtractedWork


US_STATE_NAMES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|District of Columbia|D\\.C\\.|"
    "Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|"
    "Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|"
    "New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|"
    "South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"
)

STATE_BAR_URLS: dict[str, tuple[str, str]] = {
    "California": ("California State Bar Attorney Search", "https://apps.calbar.ca.gov/attorney/LicenseeSearch/QuickSearch?FreeText={q}"),
    "New York": ("NY Unified Court System Directory", "https://iapps.courts.state.ny.us/attorneyservices/search"),
    "Texas": ("State Bar of Texas Member Search", "https://www.texasbar.com/AM/Template.cfm?Section=Find_A_Lawyer&Template=/CustomSource/MemberDirectory/Search_Form_Client.cfm"),
    "Florida": ("The Florida Bar Member Directory", "https://www.floridabar.org/directories/find-mbr/"),
    "Illinois": ("Illinois ARDC Lawyer Search", "https://www.iardc.org/Lawyer/Search"),
    "District of Columbia": ("DC Bar Member Directory", "https://www.dcbar.org/for-lawyers/find-a-lawyer"),
}


def split_name(full_name: str) -> tuple[str, str]:
    """Split an attorney's full name into (first_name, last_name), stripping brackets, roles, and suffixes."""
    cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", full_name or "")
    cleaned = cleaned.split(",")[0].strip()
    cleaned = re.sub(r",?\s*(?:Esq\.?|J\.?D\.?|LL\.?M\.?|Ph\.?D\.?|Jr\.?|Sr\.?|III|II)\b\.?", "", cleaned, flags=re.I)
    parts = [p.strip(".,") for p in cleaned.split() if p.strip(".,")]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[-1]


def parse_vcard_text(vcard_text: str) -> dict[str, str]:
    """Extract structured FN, ORG, TITLE, and EMAIL fields from a .vcf vCard payload."""
    info: dict[str, str] = {}
    for line in vcard_text.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        upper_key = key.split(";")[0].upper()
        if upper_key == "FN" and val.strip():
            info["name"] = val.strip()
        elif upper_key == "ORG" and val.strip():
            info["org"] = val.strip().rstrip(";")
        elif upper_key == "TITLE" and val.strip():
            info["title"] = val.strip()
        elif upper_key == "EMAIL" and "@" in val:
            info["email"] = val.strip()
    return info


def parse_firm_bio_html(html_text: str, page_url: str, candidate_name: str) -> dict[str, object]:
    """Extract JSON-LD Person schema, mailto links, .vcf links, title, and bar admissions from a firm bio HTML page."""
    soup = BeautifulSoup(html_text, "html.parser")
    first, last = split_name(candidate_name)
    result: dict[str, object] = {
        "matched": False,
        "title": "",
        "firm": "",
        "emails": [],
        "vcard_url": "",
        "jurisdictions": [],
        "snippet": "",
    }

    page_text = soup.get_text(" ", strip=True)
    if last and last.lower() in page_text.lower():
        result["matched"] = True

    emails: list[str] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            raw = json.loads(script.string or "{}")
            objs = raw if isinstance(raw, list) else [raw]
            for obj in objs:
                if not isinstance(obj, dict):
                    continue
                if obj.get("@type") in {"Person", "Attorney"}:
                    if obj.get("jobTitle") and not result["title"]:
                        result["title"] = str(obj["jobTitle"]).strip()
                    email_val = obj.get("email")
                    if isinstance(email_val, str) and "@" in email_val:
                        emails.append(email_val.removeprefix("mailto:").strip())
                    works_for = obj.get("worksFor")
                    if isinstance(works_for, dict) and works_for.get("name") and not result["firm"]:
                        result["firm"] = str(works_for["name"]).strip()
        except Exception:
            continue

    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip()
            if "@" in addr:
                emails.append(addr)
        elif ".vcf" in href.lower() or "vcard" in href.lower():
            if not result["vcard_url"]:
                result["vcard_url"] = urljoin(page_url, href)

    # Prioritized match: email containing candidate's last name or first initial
    prioritized: list[str] = []
    for addr in dict.fromkeys(emails):
        local = addr.split("@")[0].lower()
        if (last and last.lower() in local) or (first and first.lower() in local):
            prioritized.insert(0, addr)
        else:
            prioritized.append(addr)
    result["emails"] = prioritized

    # Detect admitted U.S. jurisdictions
    admissions_window = page_text
    adm_match = re.search(r"(?:Admitted|Admissions|Bar Admissions)[^.]{0,350}", page_text, flags=re.I)
    if adm_match:
        admissions_window = adm_match.group(0)
        result["snippet"] = adm_match.group(0)[:240]
    found_states = list(dict.fromkeys(re.findall(rf"\b({US_STATE_NAMES})\b", admissions_window)))
    result["jurisdictions"] = found_states
    if not result["snippet"]:
        result["snippet"] = page_text[:240]
    return result


async def _find_firm_bio_url(
    client: httpx.AsyncClient,
    candidate_name: str,
    firm_domain: str,
    serper_api_key: str,
) -> str:
    """Locate the attorney's official law firm bio page via Serper or concurrent BigLaw bio URL patterns."""
    import asyncio

    if not candidate_name:
        return ""
    if serper_api_key:
        q = f'site:{firm_domain} "{candidate_name}"' if firm_domain else f'"{candidate_name}" attorney bio'
        try:
            resp = await client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": serper_api_key, "Content-Type": "application/json"},
                json={"q": q, "num": 4},
                timeout=8.0,
            )
            if resp.status_code == 200:
                for item in resp.json().get("organic", []):
                    link = item.get("link", "")
                    if link and "linkedin.com" not in link.lower():
                        return link
        except Exception:
            pass

    if firm_domain:
        first, last = split_name(candidate_name)
        if first and last:
            f_l = f"{first.lower()}-{last.lower()}"
            l_f = f"{last.lower()}-{first.lower()}"
            initial = last[0].lower()
            candidate_urls = [
                f"https://www.{firm_domain}/people/{f_l}",
                f"https://www.{firm_domain}/people/{l_f}",
                f"https://www.{firm_domain}/professionals/{f_l}",
                f"https://www.{firm_domain}/professionals/{l_f}",
                f"https://www.{firm_domain}/attorneys/{f_l}",
                f"https://www.{firm_domain}/attorneys/{l_f}",
                f"https://www.{firm_domain}/en/professionals/{initial}/{l_f}",
                f"https://www.{firm_domain}/en/professionals/{f_l}",
                f"https://www.{firm_domain}/en/people/{f_l}",
                f"https://www.{firm_domain}/lawyers/{f_l}",
            ]

            async def _probe(u: str) -> str:
                try:
                    resp = await client.get(u, timeout=5.0, follow_redirects=True)
                    if resp.status_code == 200 and last.lower() in resp.text.lower() and first.lower() in resp.text.lower():
                        return str(resp.url)
                except Exception:
                    pass
                return ""

            results = await asyncio.gather(*[_probe(u) for u in candidate_urls])
            for hit in results:
                if hit:
                    return hit
    return ""


async def query_ny_open_data(
    client: httpx.AsyncClient,
    candidate_name: str,
    law_firm: str,
) -> Optional[dict[str, str]]:
    """Query the free NY Unified Court System Open Data SODA API (eqw2-r5nb)."""
    first, last = split_name(candidate_name)
    if not first or not last:
        return None
    url = "https://data.ny.gov/resource/eqw2-r5nb.json"
    params = {
        "$limit": 5,
        "$where": f"upper(last_name)='{last.upper()}' AND upper(first_name) like '{first.upper()}%'",
    }
    try:
        resp = await client.get(url, params=params, timeout=8.0)
        if resp.status_code != 200:
            return None
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            return None
        firm_token = (law_firm.split()[0].lower() if law_firm else "")
        for row in rows:
            company = str(row.get("company_name", "")).lower()
            if not firm_token or firm_token in company:
                return row
        return rows[0]
    except Exception:
        return None


async def query_courtlistener(
    client: httpx.AsyncClient,
    candidate_name: str,
    api_token: str,
) -> Optional[dict[str, object]]:
    """Query CourtListener REST v4 docket search if a free token is configured."""
    if not api_token or not candidate_name:
        return None
    try:
        resp = await client.get(
            "https://www.courtlistener.com/api/rest/v4/search/",
            headers={"Authorization": f"Token {api_token}"},
            params={"q": f'"{candidate_name}"', "type": "d"},
            timeout=8.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            count = int(data.get("count", 0))
            if count > 0:
                first_hit = (data.get("results") or [{}])[0]
                return {
                    "count": count,
                    "case_name": first_hit.get("caseName", ""),
                    "court": first_hit.get("court", ""),
                    "absolute_url": urljoin("https://www.courtlistener.com", str(first_hit.get("absolute_url", ""))),
                }
    except Exception:
        return None
    return None


async def _collect_peer_emails_zero_key(
    client: httpx.AsyncClient,
    firm_domain: str,
    jdsupra_profile_url: str,
    target_name: str,
) -> list[str]:
    """Discover up to 3 colleague emails from JD Supra firm profile or firm directory to verify email naming pattern."""
    import asyncio

    if not firm_domain:
        return []
    bio_links: list[str] = []
    if jdsupra_profile_url:
        try:
            p_resp = await client.get(jdsupra_profile_url, timeout=6.0, follow_redirects=True)
            if p_resp.status_code == 200:
                psoup = BeautifulSoup(p_resp.text, "html.parser")
                author_urls = []
                for a in psoup.find_all("a", href=True):
                    href = str(a["href"])
                    if "/authors/" in href:
                        full = urljoin("https://www.jdsupra.com", href)
                        if target_name.lower() not in a.get_text(" ", strip=True).lower():
                            author_urls.append(full)
                for au in list(dict.fromkeys(author_urls))[:3]:
                    ar = await client.get(au, timeout=5.0, follow_redirects=True)
                    if ar.status_code == 200:
                        asoup = BeautifulSoup(ar.text, "html.parser")
                        for link in asoup.find_all("a", href=True):
                            ltxt = re.sub(r"\s+", " ", link.get_text(" ", strip=True)).lower()
                            if "bio" in ltxt and firm_domain in str(link["href"]).lower():
                                bio_links.append(str(link["href"]))
                                break
        except Exception:
            pass

    if not bio_links:
        for path in ("people", "professionals", "attorneys", "our-people"):
            try:
                dir_resp = await client.get(f"https://www.{firm_domain}/{path}", timeout=5.0, follow_redirects=True)
                if dir_resp.status_code == 200:
                    dsoup = BeautifulSoup(dir_resp.text, "html.parser")
                    for a in dsoup.find_all("a", href=True):
                        href = urljoin(str(dir_resp.url), str(a["href"]))
                        if firm_domain in href.lower() and any(seg in href.lower() for seg in ("/people/", "/professionals/", "/attorneys/")):
                            if href != str(dir_resp.url) and target_name.split()[-1].lower() not in href.lower():
                                bio_links.append(href)
                    if bio_links:
                        break
            except Exception:
                continue

    found_emails: list[str] = []

    async def _scrape_peer(url: str) -> None:
        try:
            r = await client.get(url, timeout=5.0, follow_redirects=True)
            if r.status_code == 200:
                parsed = parse_firm_bio_html(r.text, str(r.url), "")
                for em in parsed["emails"]:  # type: ignore[attr-defined]
                    if firm_domain in str(em).lower():
                        found_emails.append(str(em).lower())
                if not found_emails and parsed.get("vcard_url"):
                    vr = await client.get(str(parsed["vcard_url"]), timeout=5.0, follow_redirects=True)
                    if vr.status_code == 200:
                        v = parse_vcard_text(vr.text)
                        if v.get("email") and firm_domain in v["email"].lower():
                            found_emails.append(v["email"].lower())
            else:
                jr = await client.get(f"https://r.jina.ai/{url}", timeout=8.0, follow_redirects=True)
                if jr.status_code == 200:
                    for found_em in re.findall(rf"[a-zA-Z0-9._%+-]+@{re.escape(firm_domain)}", jr.text, re.I):
                        found_emails.append(found_em.lower())
        except Exception:
            pass

    await asyncio.gather(*[_scrape_peer(u) for u in list(dict.fromkeys(bio_links))[:3]])
    return list(dict.fromkeys(found_emails))


async def verify_attorney_identity(
    work: ExtractedWork,
    serper_api_key: str = "",
    courtlistener_token: str = "",
) -> tuple[AttorneyVerification, list[str], list[str]]:
    """Verify U.S. attorney identity across firm bio, .vcf/JSON-LD, NY Open Data, CourtListener, and bar search links."""
    name = work.candidate_name.strip()
    firm = work.law_firm.strip()
    domain = work.firm_domain.strip()
    evidence: list[EvidenceSource] = [
        EvidenceSource(
            label=f"Primary Article/Talk Byline ({work.signal.source_name})",
            url=work.article_url,
            source_type="article_byline",
            status="found",
            snippet=work.full_text[:200],
        )
    ]
    discovered_emails: list[str] = []
    peer_emails: list[str] = []
    jurisdictions: list[str] = []
    title = work.candidate_role
    bar_number = ""
    bio_url = work.known_bio_url.strip()

    if not name:
        return (
            AttorneyVerification(
                candidate_name="Unattributed Author (Needs Review)",
                is_us_attorney=False,
                identity_status="needs_review",
                law_firm=firm,
                firm_domain=domain,
                evidence_sources=evidence,
                reviewer_checklist=[
                    "Article byline did not resolve to an individual attorney name automatically.",
                    "Open the primary article link above to confirm the individual speaker.",
                ],
            ),
            [],
            [],
        )

    async with httpx.AsyncClient(headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"}) as client:
        if not bio_url:
            bio_url = await _find_firm_bio_url(client, name, domain, serper_api_key)
        if bio_url:
            if not domain:
                domain = urlparse(bio_url).netloc.lower().removeprefix("www.")
            try:
                bio_resp = await client.get(bio_url, timeout=10.0, follow_redirects=True)
                if bio_resp.status_code == 200:
                    parsed_bio = parse_firm_bio_html(bio_resp.text, str(bio_resp.url), name)
                    if parsed_bio["matched"]:
                        title = str(parsed_bio["title"] or title)
                        firm = str(parsed_bio["firm"] or firm)
                        jurisdictions = list(parsed_bio["jurisdictions"])  # type: ignore[arg-type]
                        discovered_emails.extend(parsed_bio["emails"])  # type: ignore[arg-type]
                        evidence.append(
                            EvidenceSource(
                                label="Official Law Firm Bio Page",
                                url=str(bio_resp.url),
                                source_type="firm_bio",
                                status="verified",
                                snippet=str(parsed_bio["snippet"]),
                            )
                        )
                        vcard_url = str(parsed_bio["vcard_url"] or "")
                        if vcard_url:
                            try:
                                vcf_resp = await client.get(vcard_url, timeout=8.0, follow_redirects=True)
                                if vcf_resp.status_code == 200:
                                    vcf_data = parse_vcard_text(vcf_resp.text)
                                    if vcf_data.get("email"):
                                        discovered_emails.insert(0, vcf_data["email"])
                                    if vcf_data.get("title") and not title:
                                        title = vcf_data["title"]
                                    evidence.append(
                                        EvidenceSource(
                                            label="Firm-Hosted vCard (.vcf Contact File)",
                                            url=vcard_url,
                                            source_type="vcard",
                                            status="verified",
                                            snippet=f"{vcf_data.get('name', name)} | {vcf_data.get('title', '')} | {vcf_data.get('email', '')}",
                                        )
                                    )
                            except Exception:
                                pass
                else:
                    # Fallback via Jina Reader when firm sites block direct requests (e.g. Cloudflare 403)
                    jina_bio = await client.get(
                        f"https://r.jina.ai/{bio_url}",
                        headers={"Accept": "text/markdown"},
                        timeout=12.0,
                        follow_redirects=True,
                    )
                    _, last_tok = split_name(name)
                    if jina_bio.status_code == 200 and last_tok and last_tok.lower() in jina_bio.text.lower():
                        bio_txt = jina_bio.text
                        if domain:
                            for found_em in re.findall(rf"[a-zA-Z0-9._%+-]+@{re.escape(domain)}", bio_txt, re.I):
                                if last_tok.lower() in found_em.lower():
                                    discovered_emails.append(found_em.lower())
                        role_m = re.search(r"\b(Partner|Member|Counsel|Associate|Shareholder|Attorney)\b", bio_txt[:2000], re.I)
                        if role_m and not title:
                            title = role_m.group(1)
                        found_states = list(dict.fromkeys(re.findall(rf"\b({US_STATE_NAMES})\b", bio_txt[:5000])))
                        for st in found_states:
                            if st not in jurisdictions:
                                jurisdictions.append(st)
                        evidence.append(
                            EvidenceSource(
                                label="Official Law Firm Bio Page",
                                url=bio_url,
                                source_type="firm_bio",
                                status="verified",
                                snippet=bio_txt[:240],
                            )
                        )
            except Exception:
                pass

        if not discovered_emails and domain:
            peer_emails = await _collect_peer_emails_zero_key(
                client, domain, work.jdsupra_profile_url, name
            )

        # NY Open Data authoritative check (free SODA API)
        ny_record = await query_ny_open_data(client, name, firm)
        if ny_record:
            status_val = str(ny_record.get("status", ""))
            reg_num = str(ny_record.get("registration_number", ""))
            bar_number = reg_num or bar_number
            if "New York" not in jurisdictions:
                jurisdictions.append("New York")
            if ny_record.get("email_address"):
                discovered_emails.append(str(ny_record["email_address"]).strip())
            evidence.append(
                EvidenceSource(
                    label=f"NY Unified Court System Open Data (Reg #{reg_num})",
                    url=f"https://data.ny.gov/resource/eqw2-r5nb.json?registration_number={reg_num}" if reg_num else "https://data.ny.gov/resource/eqw2-r5nb.json",
                    source_type="ny_open_data",
                    status="verified" if "registered" in status_val.lower() else "needs_review",
                    snippet=f"Status: {status_val} | Firm: {ny_record.get('company_name', '')} | Admitted: {ny_record.get('year_admitted', '')}",
                )
            )

        # CourtListener federal docket check (optional token)
        cl_hit = await query_courtlistener(client, name, courtlistener_token)
        if cl_hit:
            evidence.append(
                EvidenceSource(
                    label=f"CourtListener Federal Dockets ({cl_hit['count']} matches)",
                    url=str(cl_hit.get("absolute_url") or f"https://www.courtlistener.com/?q={quote_plus(name)}&type=d"),
                    source_type="courtlistener",
                    status="verified",
                    snippet=f"Sample case: {cl_hit.get('case_name', '')} ({cl_hit.get('court', '')})",
                )
            )

    # Always supply clickable official state bar audit link(s)
    if jurisdictions:
        for state in jurisdictions[:2]:
            if state in STATE_BAR_URLS:
                label, tmpl = STATE_BAR_URLS[state]
                evidence.append(
                    EvidenceSource(
                        label=label,
                        url=tmpl.format(q=quote_plus(name)),
                        source_type="state_bar",
                        status="found",
                        snippet=f"Direct lookup link for {state} admission check.",
                    )
                )
    else:
        evidence.append(
            EvidenceSource(
                label="State Bar & Licensing Lookup Query",
                url=f"https://www.google.com/search?q={quote_plus(f'{name} {firm} state bar admitted')}",
                source_type="state_bar",
                status="needs_review",
                snippet="Verify active U.S. state bar standing before sending invitation.",
            )
        )

    has_verified_source = any(src.status == "verified" for src in evidence)
    is_us_attorney = has_verified_source or bool(work.known_bio_url) or bool(
        re.search(r"\b(Partner|Member|Counsel|Attorney|Associate|LLP|PLLC|Bar)\b", f"{title} {firm}", re.I)
    )
    identity_status = "verified" if has_verified_source else ("likely_attorney" if is_us_attorney else "needs_review")

    checklist = [
        f"Confirm '{name}' is listed as active {title or 'attorney'} at {firm or 'firm'} via primary sources.",
    ]
    if jurisdictions:
        checklist.append(f"Admissions detected: {', '.join(jurisdictions)} — spot-check standing via linked bar directory.")
    else:
        checklist.append("Bar jurisdiction not parsed from article/bio — click the State Bar lookup link to confirm U.S. admission.")

    verification = AttorneyVerification(
        candidate_name=name,
        is_us_attorney=is_us_attorney,
        identity_status=identity_status,  # type: ignore[arg-type]
        title=title,
        law_firm=firm,
        firm_domain=domain,
        jurisdiction=", ".join(jurisdictions),
        bar_number=bar_number,
        firm_bio_url=bio_url,
        evidence_sources=evidence,
        reviewer_checklist=checklist,
    )
    return (
        verification,
        list(dict.fromkeys(e.lower() for e in discovered_emails if "@" in e)),
        list(dict.fromkeys(e.lower() for e in peer_emails if "@" in e)),
    )
