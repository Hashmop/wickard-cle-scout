"""Wickard CLE corpus loader and provenance-preserving text chunker."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from backend.config import DATA_DIR


@dataclass
class RawDocument:
    """Source document prior to chunking."""

    doc_id: str
    corpus: Literal["wickard_cle", "attorney_work"]
    title: str
    source_url: str
    text: str


@dataclass
class DocumentChunk:
    """Chunked passage retaining exact corpus and URL provenance."""

    chunk_id: str
    corpus: Literal["wickard_cle", "attorney_work"]
    title: str
    source_url: str
    text: str


def load_wickard_cle_documents(seed_path: Path | None = None) -> list[RawDocument]:
    """Load curated Wickard.ai CLE themes, curriculum pillars, and speaker guidelines."""
    path = seed_path or (DATA_DIR / "wickard_cle_seed.json")
    items = json.loads(path.read_text(encoding="utf-8"))
    docs: list[RawDocument] = []
    for item in items:
        docs.append(
            RawDocument(
                doc_id=str(item["id"]),
                corpus="wickard_cle",
                title=str(item["title"]),
                source_url=str(item.get("source_url", "https://wickard.ai")),
                text=str(item["content"]),
            )
        )
    return docs


def chunk_document(doc: RawDocument, max_words: int = 140, overlap_words: int = 25) -> list[DocumentChunk]:
    """Split a document into overlapping word-bounded chunks preserving metadata."""
    cleaned = re.sub(r"\s+", " ", doc.text).strip()
    if not cleaned:
        return []
    words = cleaned.split(" ")
    if len(words) <= max_words:
        return [
            DocumentChunk(
                chunk_id=f"{doc.doc_id}#c0",
                corpus=doc.corpus,
                title=doc.title,
                source_url=doc.source_url,
                text=cleaned,
            )
        ]

    chunks: list[DocumentChunk] = []
    step = max(max_words - overlap_words, 20)
    idx = 0
    chunk_num = 0
    while idx < len(words):
        window = " ".join(words[idx : idx + max_words]).strip()
        if window:
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{doc.doc_id}#c{chunk_num}",
                    corpus=doc.corpus,
                    title=doc.title,
                    source_url=doc.source_url,
                    text=window,
                )
            )
            chunk_num += 1
        if idx + max_words >= len(words):
            break
        idx += step
    return chunks
