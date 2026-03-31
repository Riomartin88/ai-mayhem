"""Simple local retrieval service for chunk-level evidence lookup."""

from __future__ import annotations

import re

from app.models.schemas import DocumentChunk
from app.services.interfaces import RetrievalServiceProtocol
from app.services.store import InMemoryStore


class RetrievalService(RetrievalServiceProtocol):
    """Keyword-overlap retrieval baseline for local MVP."""

    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def retrieve_for_query(self, matter_id: str, query: str, top_k: int = 8) -> list[DocumentChunk]:
        """Retrieve top-k chunks by lexical overlap score."""
        matter = self.store.get_matter(matter_id)
        if matter is None:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        scored: list[tuple[int, DocumentChunk]] = []
        for source_doc in matter.source_documents:
            chunks = self.store.get_chunks_for_file(source_doc.id)
            for chunk in chunks:
                chunk_terms = self._tokenize(chunk.text)
                score = len(query_terms.intersection(chunk_terms))
                if score > 0:
                    scored.append((score, chunk))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:top_k]]

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        """Tokenize lowercased alphanumeric words for overlap ranking."""
        return set(re.findall(r"[a-zA-Z0-9]{2,}", text.lower()))

