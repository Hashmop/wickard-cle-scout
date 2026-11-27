"""Unit tests for legal feed discovery, YouTube URL parsing, and heuristic extraction."""

from backend.discovery.extractor import (
    _heuristic_attribution,
    _infer_firm_domain,
    _is_valid_firm_host,
    extract_youtube_video_id,
    parse_author_attribution_string,
)
from backend.discovery.feeds import deduplicate_signals, parse_rss_entries, score_signal_relevance, topic_matches_text
from backend.models import TopicSignal


SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>JD Supra Legal News</title>
    <item>
      <title>State AI Preemption and Litigation Risk - Sterling Vance LLP</title>
      <link>https://www.jdsupra.com/legalnews/state-ai-preemption-12345/</link>
      <description>By Jane Doe of Sterling Vance LLP. New AI statutes raise preemption questions.</description>
      <pubDate>Thu, 26 Nov 2026 10:00:00 GMT</pubDate>
    </item>
    <item>
      <title>State AI Preemption and Litigation Risk - Sterling Vance LLP</title>
      <link>https://www.jdsupra.com/legalnews/state-ai-preemption-12345/#dup</link>
      <description>Duplicate entry with fragment.</description>
    </item>
  </channel>
</rss>
"""


def test_parse_rss_and_deduplicate():
    entries = parse_rss_entries(SAMPLE_RSS, source_name="JD Supra", source_type="rss")
    assert len(entries) == 2
    assert entries[0].raw_author_hint == "Jane Doe"
    assert entries[0].firm_hint == "Sterling Vance LLP"
    deduped = deduplicate_signals(entries)
    assert len(deduped) == 1


def test_score_signal_relevance_prefers_attorney_ai_content():
    sig_jdsupra = TopicSignal(
        title="AI Preemption Ethics Update",
        url="https://www.jdsupra.com/legalnews/ai-preemption/",
        source_name="JD Supra",
        source_type="rss",
        raw_author_hint="Jane Doe",
    )
    sig_generic = TopicSignal(
        title="Tax Filing Deadline Reminder",
        url="https://example.org/news",
        source_name="Other",
        source_type="federal_register",
    )
    assert score_signal_relevance(sig_jdsupra, "AI preemption", "AI Regulation & Legal Ethics") > score_signal_relevance(
        sig_generic, "AI preemption", "AI Regulation & Legal Ethics"
    )


def test_youtube_id_parsing():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/abc123XYZ") == "abc123XYZ"
    assert extract_youtube_video_id("https://www.jdsupra.com/legalnews/123") is None


def test_heuristic_attribution_and_firm_domain():
    sig = TopicSignal(
        title="Generative AI Ethics",
        url="https://www.jdsupra.com/legalnews/gen-ai-ethics/",
        source_name="JD Supra",
        source_type="rss",
    )
    text = "By Sarah Connor\nPartner at Acme Legal LLP\nVisit https://www.acmelegal.com/people/sarah-connor for more."
    name, role, firm, *_ = _heuristic_attribution(text, None, sig)
    domain = _infer_firm_domain(None, text, sig.url, firm)
    assert name == "Sarah Connor"
    assert role == "Partner"
    assert "Acme Legal LLP" in firm
    assert domain == "acmelegal.com"
    assert _is_valid_firm_host("abajournal.com") is False
    assert _is_valid_firm_host("abajournal.co") is False
    assert _is_valid_firm_host("rebrand.ly") is False
    assert _is_valid_firm_host("alston.com") is True


def test_parse_coauthors_prefers_attorney_and_handles_typos():
    raw = "Robert Q. Klamser, Chief Innovation Officer, Stretto [Sponsored Post] and Erik B. Weinick, Member, Otterbourg [Sponsored Post]"
    name, role, firm = parse_author_attribution_string(raw)
    assert name == "Erik B. Weinick"
    assert role == "Member"
    assert firm == "Otterbourg"

    sig_safety = TopicSignal(
        title="AI Safety and Governance for General Counsel",
        url="https://www.jdsupra.com/legalnews/ai-safety-123/",
        source_name="JD Supra",
        source_type="rss",
    )
    sig_other = TopicSignal(
        title="Corporate Restructuring News",
        url="https://www.lawnext.com/2026/11/restructuring.html",
        source_name="LawNext",
        source_type="rss",
        raw_author_hint=raw,
    )
    assert score_signal_relevance(sig_safety, "AI Saftey", "AI Regulation & Legal Ethics") > score_signal_relevance(
        sig_other, "AI Saftey", "AI Regulation & Legal Ethics"
    )


def test_specific_topic_query_beats_generic_practice_area():
    sig_war = TopicSignal(
        title="Autonomous Weapons and Military AI Procurement Rules",
        url="https://www.natlawreview.com/article/military-ai-rules",
        source_name="Serper Legal Search",
        source_type="serper",
        summary="Pentagon defense contracting rules for autonomous AI systems.",
    )
    sig_generic_ai = TopicSignal(
        title="Pennsylvania Passes Synthetic Content Disclosure Law",
        url="https://www.jdsupra.com/legalnews/pa-synthetic-123/",
        source_name="JD Supra",
        source_type="rss",
        raw_author_hint="Jane Doe",
    )
    assert topic_matches_text("AI war", sig_war.title + " " + sig_war.summary) is True
    assert topic_matches_text("AI war", sig_generic_ai.title) is False
    assert score_signal_relevance(sig_war, "AI war", "AI Regulation & Legal Ethics") > score_signal_relevance(
        sig_generic_ai, "AI war", "AI Regulation & Legal Ethics"
    )
