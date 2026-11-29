"""Судебная практика и граф «норма ↔ дело».

Записи без метаданных проверки не допускаются в обычную выдачу.
Условные дела доступны только как явно импортируемые тестовые данные.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from ..core.models import CaseDecision
from .index import build_case_index, related_cases
from .sample import SAMPLE_CASES

__all__ = ["SAMPLE_CASES", "build_case_index", "load_practice", "related_cases"]


def load_practice() -> list[CaseDecision]:
    """Проверенные записи из practice.json; без них — пустой список."""
    corpus_dir = os.environ.get("PRAXIS_CORPUS_DIR")
    if corpus_dir:
        path = Path(corpus_dir) / "practice.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            cases = [
                CaseDecision(
                    id=d["id"],
                    court=d["court"],
                    number=d["number"],
                    date=d["date"],
                    summary=d["summary"],
                    act_id=d.get("act_id", ""),
                    cited_articles=frozenset(d.get("cited_articles", [])),
                    document_kind=d.get("document_kind", "unknown"),
                    source_url=d.get("source_url", ""),
                    verified_at=d.get("verified_at", ""),
                    verification_status=d.get("verification_status", "unverified"),
                )
                for d in data
            ]
            return [case for case in cases if case.has_verified_source]
    return []
