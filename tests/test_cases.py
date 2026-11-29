from praxis.cases import SAMPLE_CASES, build_case_index, load_practice, related_cases
from praxis.cases.wikisource import parse_plenum_points
from praxis.pipeline import build_pipeline


def test_parse_plenum_points_splits_numbered():
    text = (
        "Вводный абзац без номера.\n"
        "1. Первый пункт про статью 10 ГК РФ.\n"
        "Продолжение первого пункта.\n"
        "2. Второй пункт про статью 15 ГК РФ."
    )
    points = parse_plenum_points(text)
    assert [n for n, _ in points] == [1, 2]
    assert "Продолжение первого пункта" in points[0][1]  # многострочный пункт склеен
    assert points[1][1].startswith("Второй пункт")


def test_case_index_and_related():
    index = build_case_index(SAMPLE_CASES)
    assert ("gk-rf-1", "450") in index
    cases = related_cases([("gk-rf-1", "450")], index)
    assert cases
    assert all("450" in c.cited_articles for c in cases)


def test_related_cases_dedupe_and_limit():
    index = build_case_index(SAMPLE_CASES)
    cases = related_cases([("gk-rf-1", "450"), ("gk-rf-1", "431")], index, limit=10)
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids))  # без дублей


def test_case_index_is_act_scoped():
    # (act_id, статья) не путает ст.450 разных кодексов
    index = build_case_index(SAMPLE_CASES)
    assert ("uk-rf", "450") not in index  # образец — только ГК


def test_pipeline_does_not_attach_sample_cases(monkeypatch):
    monkeypatch.delenv("PRAXIS_CORPUS_DIR", raising=False)
    answer = build_pipeline().answer("Можно ли расторгнуть договор через суд при нарушении?")
    assert answer.related_cases == []


def test_pipeline_cases_can_be_disabled():
    answer = build_pipeline(use_cases=False).answer("Что такое свобода договора?")
    assert answer.related_cases == []


def test_missing_practice_has_no_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("PRAXIS_CORPUS_DIR", str(tmp_path))
    assert load_practice() == []


def test_only_records_with_verification_metadata_are_loaded(monkeypatch, tmp_path):
    import json
    from dataclasses import asdict

    row = asdict(SAMPLE_CASES[0])
    row['cited_articles'] = list(row['cited_articles'])
    checked = dict(row, id="checked-fixture", number="test-fixture", document_kind="plenum_resolution",
                   source_url="https://example.org/synthetic-fixture", verified_at="2026-01-01",
                   verification_status="verified")
    rows = [row, checked, dict(checked, source_url=""), dict(checked, verified_at="invalid"),
            dict(checked, verification_status="unverified"), dict(checked, document_kind="unknown")]
    (tmp_path / 'practice.json').write_text(json.dumps(rows), encoding='utf-8')
    monkeypatch.setenv("PRAXIS_CORPUS_DIR", str(tmp_path))
    cases = load_practice()
    assert len(cases) == 1
    assert cases[0].document_kind == "plenum_resolution"
    assert cases[0].source_url == checked['source_url']
