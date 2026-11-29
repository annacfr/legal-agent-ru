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


def test_case_card_is_built_without_retrieval(monkeypatch):
    from praxis.api.schemas import AnalyzeRequest
    from test_case_intake import CONTROL

    def forbidden():
        raise AssertionError('Карточка не зависит от поиска или внешней модели')
    monkeypatch.setattr(api, 'get_pipeline', forbidden)
    out = api.analyze(AnalyzeRequest(text=CONTROL))
    data = out.model_dump(mode='json')
    assert data['status'] == 'requires_information'
    assert data['case_card']['ready_for_lawsuit'] is False
    assert data['case_card']['facts'][1]['value'] == '350000'


def test_ask_exposes_short_case_summary_even_with_empty_corpus(monkeypatch):
    from test_case_intake import CONTROL
    class EmptyPipeline:
        def answer(self, question):
            return Answer(question, 'Ничего не найдено')
    monkeypatch.setattr(api, 'get_pipeline', lambda: EmptyPipeline())
    out = api.ask(AskRequest(question=CONTROL))
    assert out.case_card and len(out.text) < 300
    assert '350 000 ₽' in out.text
    assert not out.claim_applicable


def test_local_model_state_is_returned_to_ui(monkeypatch):
    from praxis.api.schemas import AnalyzeRequest
    from praxis.llm.ollama_intake import OllamaIntakeClient
    from test_case_intake import CONTROL
    monkeypatch.setenv('PRAXIS_LOCAL_LLM', '1')
    monkeypatch.setattr(OllamaIntakeClient, 'extract', lambda self, text: {'facts': []})
    data = api.analyze(AnalyzeRequest(text=CONTROL)).model_dump(mode='json')
    assert data['local_model']['status'] == 'applied'
    assert 'thinking' not in str(data)
