import json

import pytest

from praxis.intake import analyze_case
from praxis.llm.ollama_intake import OllamaError, OllamaIntakeClient, _merge_quotes, analyze_with_local_model
from test_case_intake import CONTROL


@pytest.fixture(autouse=True)
def local_env(monkeypatch):
    monkeypatch.setenv('PRAXIS_LOCAL_LLM', '1')
    monkeypatch.delenv('PRAXIS_OLLAMA_URL', raising=False)
    monkeypatch.delenv('PRAXIS_OLLAMA_MODEL', raising=False)


def test_quote_extraction_preserves_claimed_amount_and_open_checks(monkeypatch):
    quote = 'оплата не поступила'
    monkeypatch.setattr(OllamaIntakeClient, 'extract', lambda self, text: {'facts': [{'key': 'payment_status', 'quote': quote}]})
    card, state = analyze_with_local_model(CONTROL)
    assert state.status == 'applied' and state.accepted_facts == 1
    facts = {f.key: f for f in card.facts}
    assert facts['claimed_principal'].value == '350000'
    assert facts['claimed_principal'].status == 'asserted'
    assert facts['court_basis'].status == facts['pretrial_compliance'].status == 'unknown'
    assert not card.ready_for_lawsuit and all(q.status == 'open' for q in card.questions)
    source = facts['payment_status'].sources[0]
    assert CONTROL[source.start:source.end] == quote


@pytest.mark.parametrize('data', [
    {'facts': [{'key': 'payment_status', 'quote': 'Оплата получена.'}]},
    {'facts': [{'key': 'claimed_principal', 'quote': '350 000 рублей'}]},
    {'facts': [{'key': 'court_basis', 'quote': 'суд ДНР'}]},
    {'facts': [{'key': 'payment_status', 'quote': '350 000 рублей'}]},
    {'facts': [], 'ready_for_lawsuit': True},
    {'facts': 'Текст вместо списка'},
])
def test_invalid_or_invented_claims_use_visible_fallback(monkeypatch, data):
    monkeypatch.setattr(OllamaIntakeClient, 'extract', lambda self, text: data)
    card, state = analyze_with_local_model(CONTROL)
    assert state.status == 'fallback'
    assert card == analyze_case(CONTROL)


def test_unsupported_quote_is_rejected_while_valid_quote_is_preserved(monkeypatch):
    data = {'facts': [{'key': 'payment_status', 'quote': 'оплата не поступила'},
                      {'key': 'service_performance', 'quote': 'Выдуманная услуга'}]}
    monkeypatch.setattr(OllamaIntakeClient, 'extract', lambda self, text: data)
    card, state = analyze_with_local_model(CONTROL)
    assert state.status == 'partial' and state.rejected_facts == 1
    assert next(f for f in card.facts if f.key == 'payment_status').value == 'оплата не поступила'
    assert not any(f.key == 'service_performance' for f in card.facts)


def test_unavailable_model_keeps_card(monkeypatch):
    def unavailable(self, text):
        raise OllamaError('timeout')
    monkeypatch.setattr(OllamaIntakeClient, 'extract', unavailable)
    card, state = analyze_with_local_model(CONTROL)
    assert state.status == 'fallback' and card is not None


def test_disabled_and_large_inputs_never_call_model(monkeypatch):
    def forbidden(self, text):
        raise AssertionError('Model must not be called')
    monkeypatch.setattr(OllamaIntakeClient, 'extract', forbidden)
    assert analyze_with_local_model(CONTROL * 40)[1].status == 'fallback_input_limit'
    monkeypatch.setenv('PRAXIS_LOCAL_LLM', '0')
    assert analyze_with_local_model(CONTROL)[1].status == 'disabled'


@pytest.mark.parametrize('url', ['https://example.org', 'http://localhost:11434',
    'http://127.0.0.1:11434@evil.test', 'http://127.0.0.1:11434/api', 'http://127.0.0.1:11434?url=external'])
def test_only_explicit_loopback_endpoint_is_allowed(url):
    with pytest.raises(OllamaError):
        OllamaIntakeClient(base_url=url)


def test_cloud_model_is_rejected():
    with pytest.raises(OllamaError):
        OllamaIntakeClient(model='qwen3.5:cloud')


def test_request_disables_thinking_and_unloads_model(monkeypatch):
    calls = []
    def fake_request(self, path, payload=None):
        calls.append((path, payload))
        if path == '/api/tags':
            return {'models': [{'name': 'qwen3.5:4b'}]}
        return {'done': True, 'done_reason': 'stop',
                'message': {'content': json.dumps({'facts': []}), 'thinking': 'НЕ ПОКАЗЫВАТЬ'}}
    monkeypatch.setattr(OllamaIntakeClient, '_request', fake_request)
    assert OllamaIntakeClient().extract(CONTROL) == {'facts': []}
    payload = calls[1][1]
    assert payload['think'] is False and payload['stream'] is False
    assert payload['keep_alive'] == 0 and payload['format']['type'] == 'object'


def test_incomplete_json_is_not_used(monkeypatch):
    def fake_request(self, path, payload=None):
        if path == '/api/tags':
            return {'models': [{'name': 'qwen3.5:4b'}]}
        return {'done': True, 'done_reason': 'length', 'message': {'content': '{'}}
    monkeypatch.setattr(OllamaIntakeClient, '_request', fake_request)
    with pytest.raises(OllamaError):
        OllamaIntakeClient().extract(CONTROL)


def test_quoted_deadline_remains_an_assertion():
    text = CONTROL + ' По договору срок оплаты — до 15.12.2026.'
    card = analyze_case(text)
    assert _merge_quotes(card, text, {'facts': [{'key': 'payment_due', 'quote': 'По договору срок оплаты — до 15.12.2026.'}]}) == (1, 0)
    due = next(f for f in card.facts if f.key == 'payment_due')
    assert due.status == 'asserted' and due.sources


def test_amount_is_not_accepted_as_payment_deadline():
    text = CONTROL + ' Оплата составляет 350 000 рублей.'
    card = analyze_case(text)
    assert _merge_quotes(card, text, {'facts': [{'key': 'payment_due', 'quote': 'Оплата составляет 350 000 рублей.'}]}) == (0, 1)
    assert next(f for f in card.facts if f.key == 'payment_due').status == 'unknown'


def test_busy_model_does_not_queue_another_generation(monkeypatch):
    from praxis.llm.ollama_intake import _LOCK
    def forbidden(self, text):
        raise AssertionError('Модель уже занята')
    monkeypatch.setattr(OllamaIntakeClient, 'extract', forbidden)
    _LOCK.acquire()
    try:
        card, state = analyze_with_local_model(CONTROL)
    finally:
        _LOCK.release()
    assert state.status == 'fallback_busy' and card is not None


def test_schema_violation_does_not_commit_preceding_fact():
    card = analyze_case(CONTROL)
    data = {'facts': [{'key': 'payment_status', 'quote': 'оплата не поступила'},
                      {'key': 'court_basis', 'quote': 'суд ДНР'}]}
    with pytest.raises(OllamaError):
        _merge_quotes(card, CONTROL, data)
    assert card == analyze_case(CONTROL)


def test_payment_deadline_is_not_mistaken_for_contract_date():
    text = CONTROL + ' Договор от 01.12.2026. По договору срок оплаты — до 15.12.2026.'
    card = analyze_case(text)
    assert _merge_quotes(card, text, {'facts': [{'key': 'contract_date', 'quote': 'По договору срок оплаты — до 15.12.2026.'}]}) == (0, 1)
    assert not any(f.key == 'contract_date' for f in card.facts)
    assert _merge_quotes(card, text, {'facts': [{'key': 'contract_date', 'quote': 'Договор от 01.12.2026.'}]}) == (1, 0)
