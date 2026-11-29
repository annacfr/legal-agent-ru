"""Проверки границы API без необязательного HTTP-клиента."""

import importlib

import pytest

pytest.importorskip("fastapi")

from praxis.api.schemas import AskRequest, ClaimRequest  # noqa: E402
from praxis.core.models import Answer  # noqa: E402
from praxis.cases.sample import SAMPLE_CASES  # noqa: E402

api = importlib.import_module("praxis.api.app")


@pytest.mark.parametrize("question", [
    "ИП против ООО, услуги на 350 000 рублей, претензия, суд ДНР, ответчик в Московской области.",
    "Составь иск, досудебный порядок соблюдён.",
    "Составь потребительский иск.",
])
def test_lawsuit_route_does_not_retrieve_or_generate(monkeypatch, question):
    def forbidden():
        raise AssertionError("Запрос сведений не должен запускать поиск или внешнюю модель")
    monkeypatch.setattr(api, "get_pipeline", forbidden)
    result = api.lawsuit(ClaimRequest(question=question))
    assert result.status == "requires_information"
    assert not result.applicable and result.text == ""
    assert result.questions


def test_sample_cases_are_filtered_at_api_boundary(monkeypatch):
    class Pipeline:
        def answer(self, question):
            return Answer(question, "Тест", related_cases=SAMPLE_CASES)
    monkeypatch.setattr(api, "get_pipeline", lambda: Pipeline())
    result = api.ask(AskRequest(question="Тест"))
    assert result.related_cases == []
    assert result.practice_status == "no_verified_sources"
