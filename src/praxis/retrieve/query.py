"""Разбор реквизитов и узкого профиля поиска без внешних моделей."""

from __future__ import annotations

import re
from dataclasses import dataclass

_ACTS = {
    "gk-rf": r"\bгк\s*(?:рф)?\b|гражданск\w*\s+кодекс\w*",
    "nk-rf": r"\bнк\s*(?:рф)?\b|налогов\w*\s+кодекс\w*",
    "tk-rf": r"\bтк\s*(?:рф)?\b|трудов\w*\s+кодекс\w*",
    "uk-rf": r"\bук\s*(?:рф)?\b|уголовн\w*\s+кодекс\w*",
    "zhk-rf": r"\bжк\s*(?:рф)?\b|жилищн\w*\s+кодекс\w*",
    "koap-rf": r"\bкоап\s*(?:рф)?\b",
    "apk-rf": r"\bапк\s*(?:рф)?\b|арбитражн\w*\s+процессуальн\w*\s+кодекс\w*",
    "gpk-rf": r"\bгпк\s*(?:рф)?\b|гражданск\w*\s+процессуальн\w*\s+кодекс\w*",
    "zozpp": r"\bзозпп\b|закон\w*\s+о\s+защите\s+прав\s+потребител\w*",
}
_ARTICLE = re.compile(r"\b(?:ст\.?|стать[яеию])\s*(\d+(?:\.\d+)*)", re.I)
_UNIT = re.compile(r"\b(п\.|пункт[а-я]*|ч\.|част[а-я]*)\s*(\d+(?:\.\d+)*)", re.I)


@dataclass(frozen=True)
class Reference:
    act_id: str
    article: str
    unit: str = ""
    number: str = ""


def canonical_act(act_id: str) -> str:
    return re.sub(r"-\d+$", "", act_id)


def parse_reference(query: str) -> Reference | None:
    articles = _ARTICLE.findall(query)
    acts = [key for key, pattern in _ACTS.items() if re.search(pattern, query, re.I)]
    if len(articles) != 1 or len(acts) != 1:
        return None
    units = _UNIT.findall(query)
    if len(units) > 1:
        return None
    unit, number = units[0] if units else ("", "")
    return Reference(acts[0], articles[0], "п" if unit.lower().startswith("п") else "ч" if unit else "", number)


def is_services_debt(text: str) -> bool:
    if re.search(r"налог|\bндс\b|\bндфл\b|вычет|потребител|зозпп", text, re.I):
        return False
    return bool(
        re.search(r"услуг", text, re.I)
        and re.search(r"долг|задолж|не\s+опла|не\s+поступ|оплат|взыска", text, re.I)
        and re.search(r"договор|\bип\b|\bооо\b", text, re.I)
    )


def is_commercial_case(text: str) -> bool:
    return bool(is_services_debt(text) and re.search(r"\bип\b", text, re.I)
                and re.search(r"\b(?:ооо|ао|пао)\b|организац|юридическ", text, re.I))


def search_query(text: str) -> str:
    if parse_reference(text):
        return text
    if is_services_debt(text):
        return "оплата оказанных услуг по договору возмездного оказания услуг взыскание задолженности"
    return text
