from collections import defaultdict
from pathlib import Path

import pytest

from praxis.ingest import build_provisions
from praxis.ingest.corpus import load_corpus_dir
from praxis.ingest.schema import RawAct, RawArticle
from praxis.core.models import ActKind
from praxis.pipeline import build_pipeline
from praxis.retrieve.query import parse_reference


@pytest.fixture(scope='module')
def full_corpus():
    return [p for act in load_corpus_dir(Path(__file__).resolve().parents[1] / 'corpus') for p in build_provisions(act)]


@pytest.fixture(scope='module')
def pipeline(full_corpus):
    return build_pipeline(full_corpus, use_dense=False, use_graph=False, use_cases=False, use_glia=False)


@pytest.mark.parametrize('query,unit', [('ст. 781 ГК РФ',''),('статья 781 ГК РФ',''),
    ('п. 1 ст. 781 ГК РФ','п. 1'),('ГК РФ статья 781 пункт 1','п. 1')])
def test_exact_reference_survives_answer_ranking(pipeline, query, unit):
    hits = pipeline.retriever.search(query)
    assert hits and hits[0].method == 'exact'
    assert all(h.provision.act.id == 'gk-rf' and h.provision.article_number == '781' for h in hits)
    answer = pipeline.answer(query)
    assert answer.citations and answer.citations[0].provision.article_number == '781'
    if unit:
        assert all(c.provision.path == unit for c in answer.citations)


@pytest.mark.parametrize('query', ['ст. 999999 ГК РФ', 'п. 99 ст. 781 ГК РФ', 'ст. 781 АПК РФ'])
def test_missing_reference_has_no_thematic_fallback(pipeline, query):
    assert pipeline.retriever.search(query) == []
    answer = pipeline.answer(query)
    assert answer.citations == []
    assert 'отсутствует' in answer.text


def test_same_article_number_keeps_act_identity(pipeline):
    for act in ['ГК РФ', 'НК РФ']:
        hits = pipeline.retriever.search('ст. 10 ' + act)
        assert hits and all(h.provision.act.short_title == act for h in hits)


def test_unit_kind_is_not_interchangeable(pipeline):
    assert pipeline.retriever.search('ч. 1 ст. 781 ГК РФ') == []


def test_corpus_has_no_id_collisions(full_corpus):
    ids = defaultdict(list)
    for p in full_corpus:
        ids[p.id].append(p)
    assert all(len(ps) == 1 for ps in ids.values())


def test_path_and_version_changes_have_distinct_ids():
    act = RawAct('test', ActKind.CODE, 'Test', 'Test', [RawArticle('1','Test',points=[('п. 1','A'),('ч. 1','B'),('п. 1','C')])], edition='2026-01-01')
    first = build_provisions(act)
    assert len({p.id for p in first}) == 3
    act.edition = '2026-02-01'
    assert not {p.id for p in first} & {p.id for p in build_provisions(act)}


@pytest.mark.parametrize('query', ['оплата оказанных услуг по договору',
    'ИП оказал ООО услуги на 350 000 рублей, оплата не поступила. Договор, УПД, претензия, суд ДНР.',
    'ИП оказал ООО услуги на 900 000 рублей, оплата не поступила. Договор, УПД, претензия, суд ДНР.'])
def test_services_profile_ignores_money_and_procedural_noise(pipeline, query):
    answer = pipeline.answer(query)
    assert answer.citations
    assert all(c.provision.act.id == 'gk-rf' for c in answer.citations)
    assert any(c.provision.article_number in {'779','781'} for c in answer.citations)
    assert len(answer.text) < 1000


def test_unknown_and_ambiguous_reference_is_not_parsed_as_single():
    assert parse_reference('ст. 10 ГК РФ и ст. 11 НК РФ') is None


def test_tax_question_is_not_forced_into_civil_services_profile():
    from praxis.retrieve.query import is_services_debt
    assert not is_services_debt('НДС при оплате оказанных услуг по договору')
