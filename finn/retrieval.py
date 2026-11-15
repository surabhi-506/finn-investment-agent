"""Keyword retrieval (BM25) over page-tagged chunks.

Deliberately not embeddings: the corpus per company is a handful of documents, queries share
vocabulary with the source ("capex", "margin", "guidance"), and BM25 costs nothing to build,
needs no model call and no vector store. Embeddings would be the next step for paraphrased
questions across many companies.
"""
from __future__ import annotations
import math
import re
from collections import Counter

STOP = set("the a an and or of to in for on at by is are was were be been this that with as it its from "
           "we our will have has had not but which their they you your what how why does do did over "
           "about into than then there company".split())


def tokens(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9%]+", s.lower()) if w not in STOP and len(w) > 1]


def chunk(doc: dict, label: str, size: int = 1100, overlap: int = 150) -> list[dict]:
    out = []
    for p in doc["pages"]:
        t = p["text"]
        i = 0
        while i < len(t):
            piece = t[i:i + size]
            if len(piece) > 80:
                out.append({"doc": label, "url": doc.get("url"), "page": p["page"], "text": piece})
            i += size - overlap
    return out


def rank(query: str, chunks: list[dict], k: int = 8) -> list[dict]:
    q = tokens(query)
    if not q or not chunks:
        return []
    toks = [tokens(c["text"]) for c in chunks]
    df = Counter(t for ts in toks for t in set(ts))
    n = len(chunks)
    avg = sum(len(t) for t in toks) / n or 1
    scored = []
    for c, ts in zip(chunks, toks):
        tf = Counter(ts)
        s = 0.0
        for term in set(q):
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            s += idf * tf[term] * 2.2 / (tf[term] + 1.2 * (0.25 + 0.75 * len(ts) / avg))
        if s > 0:
            scored.append((s, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:k]]
