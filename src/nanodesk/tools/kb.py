"""Keyword retrieval over markdown files.

Deliberately simple so the repo runs with no external services. The roadmap swaps
it for pgvector (or Vertex AI Search) behind the same ``search`` interface, and the
eval suite measures whether that swap improves grounding.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_STOPWORDS = {
    "a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "um", "uma", "para",
    "por", "com", "no", "na", "nos", "nas", "que", "qual", "quais", "eu", "meu", "minha",
    "voce", "voces", "tem", "ha", "se", "ao", "the", "is", "of", "to", "and",
}


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _stems(text: str) -> frozenset[str]:
    # A 5-char prefix is a crude Portuguese stemmer ("promoção"/"promoções" -> "promo").
    words = re.findall(r"[a-z0-9]+", _normalize(text))
    return frozenset(w[:5] for w in words if w not in _STOPWORDS and len(w) > 1)


@dataclass(frozen=True)
class Chunk:
    source: str
    title: str
    text: str
    stems: frozenset[str]


def _split(path: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    title, lines = path.stem, []
    for line in path.read_text(encoding="utf-8").splitlines() + ["## "]:
        if line.startswith("## "):
            body = "\n".join(lines).strip()
            if body:
                chunks.append(Chunk(path.name, title, body, _stems(title + " " + body)))
            title, lines = line[3:].strip() or path.stem, []
        elif not line.startswith("# "):
            lines.append(line)
    return chunks


class KnowledgeBase:
    def __init__(self, chunks: Iterable[Chunk] = ()):
        self.chunks = list(chunks)

    @classmethod
    def from_paths(cls, paths: Iterable[Path | str]) -> KnowledgeBase:
        chunks: list[Chunk] = []
        for raw in paths:
            path = Path(raw)
            files = sorted(path.glob("*.md")) if path.is_dir() else [path]
            for f in files:
                chunks.extend(_split(f))
        return cls(chunks)

    def search(self, query: str, k: int = 3) -> list[dict[str, str]]:
        q = _stems(query)
        scored = [(len(q & c.stems), c) for c in self.chunks]
        best = sorted((s for s in scored if s[0] > 0), key=lambda s: -s[0])[:k]
        return [{"source": c.source, "title": c.title, "text": c.text[:800]} for _, c in best]
