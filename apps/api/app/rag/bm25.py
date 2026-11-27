"""BM25 retrieval over parsed corpus chunks.

In-memory implementation for Phase 0 (no Supabase/pgvector required).
Loads from corpus/parsed/*.json and builds an inverted index on first use.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ScoredPassage:
    chunk_id: str
    source_id: str
    section_path: str
    text: str
    score: float
    page_from: int
    page_to: int
    token_count: int
    is_recommendation: bool
    tags: dict


# Clinical stopwords: too common to be useful in BM25
_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
    "being", "have", "has", "had", "do", "does", "did", "will", "would",
    "could", "should", "may", "might", "shall", "can", "not", "no", "nor",
    "so", "if", "than", "that", "this", "these", "those", "it", "its",
    "as", "up", "out", "about", "into", "through", "during", "before",
    "after", "above", "below", "between", "each", "all", "both", "such",
    "other", "some", "any", "more", "most", "also", "which", "who", "whom",
    "what", "when", "where", "how", "there", "their", "they", "them", "then",
    "we", "our", "us", "he", "she", "his", "her", "my", "your",
    "et", "al", "ie", "eg", "vs",
    "patients", "patient", "persons", "stroke", "studies", "study",
    "results", "group", "groups", "treatment", "based", "associated",
    "compared", "significantly", "reported", "found", "showed",
    "however", "including", "included", "using", "used",
})

_TOKENIZE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*", re.IGNORECASE)

# Common clinical acronym expansions for query matching
_SYNONYMS: dict[str, list[str]] = {
    "cimt": ["constraint-induced", "constraint", "induced", "movement", "therapy"],
    "fes": ["functional", "electrical", "stimulation"],
    "bbs": ["berg", "balance", "scale"],
    "tug": ["timed", "up", "go"],
    "10mwt": ["10-metre", "10-meter", "walk", "test", "10m"],
    "6mwt": ["6-minute", "walk", "test", "6min"],
    "fma": ["fugl-meyer", "fugl", "meyer", "assessment"],
    "fma-ue": ["fugl-meyer", "upper", "extremity"],
    "arat": ["action", "research", "arm", "test"],
    "nihss": ["national", "institutes", "health", "stroke", "scale"],
    "mrs": ["modified", "rankin", "scale"],
    "mcid": ["minimal", "clinically", "important", "difference"],
    "mdc": ["minimal", "detectable", "change"],
    "adl": ["activities", "daily", "living"],
    "iadl": ["instrumental", "activities", "daily", "living"],
    "bws": ["body", "weight", "supported"],
    "bws-tt": ["body", "weight", "supported", "treadmill"],
    "ragt": ["robot", "robotic", "assisted", "gait", "training"],
    "vr": ["virtual", "reality"],
    "cor": ["class", "recommendation"],
    "loe": ["level", "evidence"],
    "tpa": ["alteplase", "thrombolytic", "tissue", "plasminogen"],
    "bp": ["blood", "pressure"],
    "dvt": ["deep", "vein", "thrombosis"],
    "pe": ["pulmonary", "embolism"],
}


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKENIZE.findall(text)]


def _expand_query(tokens: list[str]) -> list[str]:
    expanded = list(tokens)
    for tok in tokens:
        if tok in _SYNONYMS:
            expanded.extend(_SYNONYMS[tok])
    return expanded


@dataclass
class _DocEntry:
    idx: int
    source_id: str
    section_path: str
    text: str
    page_from: int
    page_to: int
    token_count: int
    is_recommendation: bool
    chunk_hash: str
    term_freqs: dict[str, int]
    doc_len: int


class BM25Index:
    """BM25 index over corpus chunks."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs: list[_DocEntry] = []
        self.df: dict[str, int] = {}  # document frequency per term
        self.avgdl: float = 0.0
        self._loaded = False

    def load_from_parsed(self, parsed_dir: str | Path) -> None:
        parsed_dir = Path(parsed_dir)
        json_files = sorted(parsed_dir.glob("*.json"))
        if not json_files:
            raise FileNotFoundError(f"No parsed JSON files in {parsed_dir}")

        self.docs = []
        self.df = {}

        for jf in json_files:
            with open(jf, encoding="utf-8") as f:
                data = json.load(f)

            source_id = data["source_id"]
            for chunk in data["chunks"]:
                tokens = _tokenize(chunk["text"])
                tokens = [t for t in tokens if t not in _STOPWORDS]

                tf: dict[str, int] = {}
                for t in tokens:
                    tf[t] = tf.get(t, 0) + 1

                entry = _DocEntry(
                    idx=len(self.docs),
                    source_id=source_id,
                    section_path=chunk["section_path"],
                    text=chunk["text"],
                    page_from=chunk["page_from"],
                    page_to=chunk["page_to"],
                    token_count=chunk["token_count"],
                    is_recommendation=chunk["is_recommendation"],
                    chunk_hash=chunk["chunk_hash"],
                    term_freqs=tf,
                    doc_len=len(tokens),
                )
                self.docs.append(entry)

                for term in tf:
                    self.df[term] = self.df.get(term, 0) + 1

        total_len = sum(d.doc_len for d in self.docs)
        self.avgdl = total_len / max(len(self.docs), 1)
        self._loaded = True

    def search(
        self,
        query: str,
        top_k: int = 50,
        boost_recommendations: bool = True,
    ) -> list[ScoredPassage]:
        if not self._loaded:
            raise RuntimeError("Index not loaded. Call load_from_parsed() first.")

        query_tokens = _tokenize(query)
        query_tokens = [t for t in query_tokens if t not in _STOPWORDS]
        query_tokens = _expand_query(query_tokens)

        n = len(self.docs)
        scores: list[float] = [0.0] * n

        for term in query_tokens:
            if term not in self.df:
                continue
            df_t = self.df[term]
            idf = math.log((n - df_t + 0.5) / (df_t + 0.5) + 1.0)

            for doc in self.docs:
                tf = doc.term_freqs.get(term, 0)
                if tf == 0:
                    continue
                norm_tf = (tf * (self.k1 + 1)) / (
                    tf + self.k1 * (1 - self.b + self.b * doc.doc_len / self.avgdl)
                )
                scores[doc.idx] += idf * norm_tf

        if boost_recommendations:
            for doc in self.docs:
                if doc.is_recommendation and scores[doc.idx] > 0:
                    scores[doc.idx] *= 1.15

        ranked = sorted(range(n), key=lambda i: scores[i], reverse=True)
        results: list[ScoredPassage] = []
        for i in ranked[:top_k]:
            if scores[i] <= 0:
                break
            doc = self.docs[i]
            results.append(
                ScoredPassage(
                    chunk_id=doc.chunk_hash,
                    source_id=doc.source_id,
                    section_path=doc.section_path,
                    text=doc.text,
                    score=round(scores[i], 4),
                    page_from=doc.page_from,
                    page_to=doc.page_to,
                    token_count=doc.token_count,
                    is_recommendation=doc.is_recommendation,
                    tags={},
                )
            )

        return results


_index: BM25Index | None = None


def get_index(parsed_dir: str | Path | None = None) -> BM25Index:
    global _index
    if _index is None:
        _index = BM25Index()
        if parsed_dir is None:
            parsed_dir = Path(__file__).resolve().parents[4] / "corpus" / "parsed"
        _index.load_from_parsed(parsed_dir)
    return _index
