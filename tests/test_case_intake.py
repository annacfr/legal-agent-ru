from decimal import Decimal

import pytest

from praxis.intake import analyze_case

CONTROL = (
    "ИП оказал ООО услуги на 350 000 рублей, оплата не поступила. "
    "Упомянуты договор, подписанный УПД и претензия, но дата и подтверждение её направления неизвестны. "
    "Поручено подготовить иск в Арбитражный суд ДНР, ответчик находится в Московской области."
)


@pytest.mark.parametrize('text', [CONTROL, '📄 ' + CONTROL, CONTROL.replace('350 000 рублей', '350000 ₽'),
    CONTROL.replace('350 000 рублей', '350\u00a0000,00 руб.'),
    CONTROL.replace('но дата и подтверждение её направления неизвестны', 'досудебный порядок соблюдён')])
def test_control_case_keeps_amount_as_assertion_and_questions_open(text):
    card = analyze_case(text)
    assert card is not None
    facts = {f.key: f for f in card.facts}
    principal = facts['claimed_principal']
    assert Decimal(principal.value) == Decimal('350000')
    assert principal.status == 'asserted'
    assert facts['pretrial_compliance'].status == 'unknown'
    assert facts['court_basis'].status == 'unknown'
    assert facts['requested_court'].status == 'asserted'
    assert card.ready_for_lawsuit is False
    assert {q.key for q in card.questions} >= {'pretrial_compliance', 'court_basis'}
    assert all(q.status == 'open' for q in card.questions)
    for fact in card.facts:
        for source in fact.sources:
            assert source.source_id == 'user_request'
            assert text[source.start:source.end] == source.quote
        if fact.status == 'asserted':
            assert fact.sources
    assert len(card.summary) < 300


def test_multiple_amounts_are_not_summed_or_chosen_arbitrarily():
    card = analyze_case(CONTROL + ' Проценты составляют 10 000 рублей.')
    amount = next(f for f in card.facts if f.key == 'claimed_principal')
    assert amount.status == 'conflicting' and amount.value is None
    assert any(q.key == 'claimed_principal' for q in card.questions)


def test_documents_are_mentions_not_verified_evidence():
    card = analyze_case(CONTROL)
    documents = next(f for f in card.facts if f.key == 'mentioned_documents')
    assert documents.status == 'asserted'
    assert all(s.source_id == 'user_request' for s in documents.sources)


def test_unsupported_profile_does_not_invent_a_commercial_case():
    assert analyze_case('Налоговые вычеты на ребёнка 350 000 рублей') is None


def test_missing_money_is_unknown():
    card = analyze_case('ИП оказал ООО услуги, оплата по договору не поступила.')
    assert next(f for f in card.facts if f.key == 'claimed_principal').status == 'unknown'
