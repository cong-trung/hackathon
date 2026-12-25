"""BM25F ranking and bilingual synonym expansion for chat retrieval.

Pure Python, no dependencies. Field text is pre-weighted at index time (BM25F);
the IDF is the Lucene non-negative form so tiny CSVs (2-5 rows) still score > 0.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._\-/]*")

# "revision / superseded / history" style questions may look at old tickets.
HISTORY_RE = re.compile(
    r"\b(revision|revisions|revised|superseded|history|previous|older|chain|"
    r"lich su|phien ban)\b"
)

# Token-level synonym groups (query-time expansion only, lower weight).
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("nogo", "n-reviewed"),
    ("completion", "decision"),
    ("waiting_me", "me_review"),
    ("revised", "revision"),
    ("xrb", "excursion"),
)

_SYNONYM_WEIGHT = 0.55


def fold(text: object) -> str:
    """Casefold + strip diacritics (hành động -> hanh dong)."""
    folded = unicodedata.normalize("NFKD", str(text or "").casefold())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return folded.replace("đ", "d")


def index_tokens(text: object) -> list[str]:
    """Folded index tokens: whole tokens plus sub-tokens split on _ - / ."""
    folded = fold(text)
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(folded):
        raw = raw.strip("._-/")
        if not raw:
            continue
        if raw not in tokens:
            tokens.append(raw)
        for part in _SPLIT_RE.split(raw):
            if part and part != raw and part not in tokens:
                tokens.append(part)
    return tokens


def expand_query(tokens: list[str], text: str = "") -> list[tuple[str, float]]:
    """Query terms with weights: literal tokens 1.0, synonym expansions 0.55."""
    weighted: dict[str, float] = {}
    for token in tokens:
        if token:
            weighted[token] = max(weighted.get(token, 0.0), 1.0)
    folded = fold(text)
    for group in SYNONYM_GROUPS:
        matched = any(alias in tokens for alias in group) or any(
            alias in folded for alias in group
        )
        if matched:
            for alias in group:
                weighted.setdefault(alias, _SYNONYM_WEIGHT)
    if "no go" in folded or "no-go" in folded:
        weighted.setdefault("nogo", _SYNONYM_WEIGHT)
    return list(weighted.items())


@dataclass
class IndexedDoc:
    doc_id: str
    section: str
    source_file: str
    row: dict[str, Any]
    fields: dict[str, str] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


class BM25Index:
    """BM25F over pre-weighted field text with Lucene-style non-negative IDF."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.docs: list[IndexedDoc] = []
        self.tf: list[dict[str, float]] = []
        self.doc_len: list[float] = []
        self.df: dict[str, int] = {}
        self.avgdl: float = 1.0

    def build(
        self, docs: list[IndexedDoc], weights: dict[str, float]
    ) -> "BM25Index":
        self.docs = list(docs)
        self.tf = []
        self.doc_len = []
        self.df = {}
        for doc in self.docs:
            tf: dict[str, float] = {}
            for name, weight in weights.items():
                text = doc.fields.get(name, "")
                if not text:
                    continue
                for token in index_tokens(text):
                    tf[token] = tf.get(token, 0.0) + weight
            self.tf.append(tf)
            self.doc_len.append(max(1.0, sum(tf.values())))
            for token in tf:
                self.df[token] = self.df.get(token, 0) + 1
        self.avgdl = (
            sum(self.doc_len) / len(self.doc_len) if self.doc_len else 1.0
        )
        return self

    def idf(self, term: str) -> float:
        total = len(self.docs)
        df = self.df.get(term, 0)
        return math.log((total - df + 0.5) / (df + 0.5) + 1.0)

    def search(
        self, query: list[tuple[str, float]], limit: int = 20
    ) -> list[tuple[float, IndexedDoc]]:
        if not self.docs or not query:
            return []
        scores = [0.0] * len(self.docs)
        for term, weight in query:
            if not weight or term not in self.df:
                continue
            idf = self.idf(term)
            for index, tf in enumerate(self.tf):
                freq = tf.get(term)
                if not freq:
                    continue
                denom = freq + self.k1 * (
                    1 - self.b + self.b * self.doc_len[index] / self.avgdl
                )
                scores[index] += weight * idf * (freq * (self.k1 + 1)) / denom
        ranked = [
            (score, self.docs[index])
            for index, score in enumerate(scores)
            if score > 0
        ]
        ranked.sort(key=lambda item: item[0], reverse=True)
        return ranked[:limit]
