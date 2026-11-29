"""Публикация только тезисов, принятых верификатором.

Качество самого верификатора проверяется отдельно. Эта граница не позволяет
вернуть отвергнутый тезис в основном тексте или потерять его при пустом поиске.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from ..core.models import Citation, Provision, Verdict, VerifiedClaim
from .base import CitationVerifier

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
NO_VERIFIED_TEXT = "Не удалось подтвердить ответ по найденным источникам. Требуется проверка."


def verify_output(
    text: str, provisions: Sequence[Provision], verifier: CitationVerifier,
) -> tuple[str, list[VerifiedClaim], list[str]]:
    verified: list[VerifiedClaim] = []
    unverified: list[str] = []
    for sentence in (s.strip() for s in _SENTENCE_RE.split(text)):
        if not sentence:
            continue
        results = [verifier.verify(sentence, Citation(p)) for p in provisions]
        supported = [r for r in results if r.verdict == Verdict.SUPPORTS]
        if supported:
            verified.append(max(supported, key=lambda r: r.score))
        else:
            unverified.append(sentence)
    public_text = " ".join(v.claim for v in verified) or NO_VERIFIED_TEXT
    return public_text, verified, unverified
