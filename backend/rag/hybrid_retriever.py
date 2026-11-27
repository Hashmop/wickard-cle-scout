"""Hybrid RAG retriever combining BM25 lexical matching, dense embeddings, and Reciprocal Rank Fusion."""

from __future__ import annotations

import hashlib
import re
from typing import Sequence

import numpy as np
from rank_bm25 import BM25Okapi

from backend.models import RetrievedChunk
from backend.rag.wickard_corpus import DocumentChunk


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


def _hashed_ngram_embedding(text: str, dims: int = 384) -> np.ndarray:
    """Deterministic lightweight vector fallback when no embedding API key is set."""
    vec = np.zeros(dims, dtype=np.float32)
    tokens = _tokenize(text)
    if not tokens:
        return vec
    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dims
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


def _embed_texts(
    texts: list[str],
    gemini_api_key: str = "",
    embed_model: str = "gemini-embedding-001",
) -> tuple[np.ndarray, str]:
    """Compute dense normalized embeddings via Gemini API or deterministic n-gram fallback."""
    if gemini_api_key and texts:
        try:
            from google import genai

            client = genai.Client(
                api_key=gemini_api_key,
                http_options={"timeout": 8000, "retry_options": {"attempts": 1}},
            )
            resp = client.models.embed_content(
                model=embed_model,
                contents=texts,
            )
            vectors = [np.asarray(emb.values, dtype=np.float32) for emb in (resp.embeddings or [])]
            if len(vectors) == len(texts):
                mat = np.vstack(vectors)
                norms = np.linalg.norm(mat, axis=1, keepdims=True)
                norms[norms == 0] = 1.0
                return mat / norms, f"gemini:{embed_model}"
        except Exception:
            pass

    fallback = np.vstack([_hashed_ngram_embedding(t) for t in texts])
    return fallback, "local_hashed_ngram"


def hybrid_retrieve(
    query: str,
    chunks: Sequence[DocumentChunk],
    gemini_api_key: str = "",
    embed_model: str = "gemini-embedding-001",
    top_k_wickard: int = 3,
    top_k_attorney: int = 4,
    rrf_k: int = 60,
) -> tuple[list[RetrievedChunk], str]:
    """Retrieve top chunks from both corpora using BM25 + Dense Cosine + Reciprocal Rank Fusion."""
    if not chunks:
        return [], "none"

    tokenized_corpus = [_tokenize(c.text + " " + c.title) for c in chunks]
    bm25 = BM25Okapi(tokenized_corpus)
    bm25_scores = bm25.get_scores(_tokenize(query))

    texts = [f"{c.title}\n{c.text}" for c in chunks]
    doc_matrix, embed_backend = _embed_texts(texts + [query], gemini_api_key=gemini_api_key, embed_model=embed_model)
    chunk_vecs = doc_matrix[:-1]
    query_vec = doc_matrix[-1]
    vec_scores = chunk_vecs @ query_vec

    # Rank descending for BM25 and vector cosine
    bm25_order = np.argsort(-bm25_scores)
    vec_order = np.argsort(-vec_scores)

    bm25_ranks = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order)}
    vec_ranks = {int(idx): rank + 1 for rank, idx in enumerate(vec_order)}

    scored: list[RetrievedChunk] = []
    for i, chunk in enumerate(chunks):
        rrf = (1.0 / (rrf_k + bm25_ranks[i])) + (1.0 / (rrf_k + vec_ranks[i]))
        scored.append(
            RetrievedChunk(
                chunk_id=chunk.chunk_id,
                corpus=chunk.corpus,
                title=chunk.title,
                source_url=chunk.source_url,
                text=chunk.text,
                bm25_score=round(float(bm25_scores[i]), 4),
                vector_score=round(float(vec_scores[i]), 4),
                rrf_score=round(float(rrf), 6),
            )
        )

    wickard_hits = sorted([c for c in scored if c.corpus == "wickard_cle"], key=lambda x: x.rrf_score, reverse=True)[:top_k_wickard]
    attorney_hits = sorted([c for c in scored if c.corpus == "attorney_work"], key=lambda x: x.rrf_score, reverse=True)[:top_k_attorney]
    combined = sorted(wickard_hits + attorney_hits, key=lambda x: x.rrf_score, reverse=True)
    return combined, embed_backend
