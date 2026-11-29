"""Реквизиты ищутся точно; узкий профиль услуг — в гражданском корпусе."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

from ..core.models import Provision, RetrievedProvision
from .base import Retriever
from .bm25 import BM25Retriever
from .query import canonical_act, is_services_debt, parse_reference, search_query


class StructuredRetriever:
    def __init__(self, base: Retriever, provisions: Iterable[Provision]):
        self.base = base
        self.by_article: dict[tuple[str, str], list[Provision]] = defaultdict(list)
        corpus = list(provisions)
        for p in corpus:
            self.by_article[(canonical_act(p.act.id), p.article_number)].append(p)
        self.civil = BM25Retriever(p for p in corpus if canonical_act(p.act.id) == "gk-rf")

    def search(self, query: str, top_k: int = 5) -> list[RetrievedProvision]:
        ref = parse_reference(query)
        if ref:
            provisions = self.by_article.get((ref.act_id, ref.article), [])
            if ref.unit:
                pattern = rf"(?:^|\s){ref.unit}\.\s*{re.escape(ref.number)}(?:\s|$)"
                provisions = [p for p in provisions if re.search(pattern, p.path)]
            return [RetrievedProvision(p, 1.0, "exact") for p in provisions[:top_k]]
        if is_services_debt(query):
            return self.civil.search(search_query(query), top_k=top_k)
        return self.base.search(query, top_k=top_k)
