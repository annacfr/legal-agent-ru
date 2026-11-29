"""Первичная карточка из слов пользователя; документы и право не проверены."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from .retrieve.query import is_commercial_case

FactStatus = Literal["asserted", "unknown", "conflicting"]


@dataclass(frozen=True)
class SourceRef:
    source_id: str
    start: int
    end: int
    quote: str


@dataclass
class Fact:
    key: str
    label: str
    value: str | None = None
    status: FactStatus = "unknown"
    sources: list[SourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class OpenQuestion:
    key: str
    text: str
    status: Literal["open"] = "open"


@dataclass
class CaseCard:
    profile: str
    summary: str
    facts: list[Fact]
    questions: list[OpenQuestion]
    status: Literal["requires_information"] = "requires_information"
    ready_for_lawsuit: bool = False
    currency: str = "RUB"


def analyze_case(text: str) -> CaseCard | None:
    if not is_commercial_case(text):
        return None

    def sources(pattern: str) -> list[SourceRef]:
        return [SourceRef("user_request", m.start(), m.end(), m.group())
                for m in re.finditer(pattern, text, re.I)]

    def stated(key: str, label: str, pattern: str) -> Fact:
        refs = sources(pattern)
        return Fact(key, label, "; ".join(dict.fromkeys(s.quote for s in refs)) or None,
                    "asserted" if refs else "unknown", refs)

    amounts = sources(r"(?<![\d.,])\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d{1,2})?\s*(?:₽|руб(?:лей|ля|ль|\.)?\b)")
    values = {str(Decimal(re.sub(r"[^\d,.]", "", s.quote).replace(",", "."))) for s in amounts}
    amount = Fact("claimed_principal", "Заявленная сумма долга",
                  next(iter(values)) if len(values) == 1 else None,
                  "asserted" if len(values) == 1 else "conflicting" if values else "unknown", amounts)
    facts = [
        stated("participants", "Участники по поручению", r"\b(?:ИП|ООО|ПАО|АО)\b"),
        amount,
        stated("requested_court", "Суд, указанный в поручении",
               r"(?:арбитражн\w*\s+суд\w*\s+[^,.;!?\n]{1,70}|суд\w*\s+(?:ДНР|Донецкой\s+Народной\s+Республики))"),
        stated("defendant_region", "Указанный регион ответчика", r"ответчик[^.\n]{0,60}?Московск\w*\s+област\w*"),
        stated("mentioned_documents", "Упомянутые материалы", r"\b(?:договор\w*|приложени\w*|УПД|сч[её]т\w*|претензи\w*)\b"),
        Fact("payment_due", "Срок оплаты"),
        Fact("pretrial_compliance", "Соблюдение досудебного порядка"),
        Fact("court_basis", "Основания выбора суда"),
    ]
    questions = [
        OpenQuestion("performance", "Предоставьте договор, приложения и УПД: нужно проверить объём услуг, приёмку и срок оплаты."),
        OpenQuestion("pretrial_compliance", "Когда и как направлена претензия? Нужны подтверждение направления, сведения о получении и ответ."),
        OpenQuestion("court_basis", "Чем обоснован выбор суда? Нужны условие договора о подсудности и адрес ответчика."),
    ]
    if amount.status != "asserted":
        questions.insert(0, OpenQuestion("claimed_principal", "Уточните основной долг отдельно от платежей, процентов и санкций."))
    money = f"{Decimal(amount.value):,.2f}".replace(",", " ").replace(".00", "") + " ₽" if amount.value else "не уточнена"
    summary = f"Предварительно: задолженность за услуги между ИП и организацией. Заявленная сумма — {money}. Факты требуют проверки по документам."
    return CaseCard("commercial_services_debt", summary, facts, questions)
