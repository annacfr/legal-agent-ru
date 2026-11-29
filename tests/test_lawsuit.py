import pytest

from praxis.core.models import Act, ActKind, Answer, Citation, Provision
from praxis.tasks import build_lawsuit


@pytest.mark.parametrize("act_id", ["gk-rf", "gk-rf-1", "zozpp", "uk-rf"])
@pytest.mark.parametrize("pretrial", ["Претензия упомянута.", "Дата претензии неизвестна.", "Нет подтверждения направления.", "Нет сведений о получении."])
def test_citations_and_pretrial_mentions_do_not_unlock_lawsuit(act_id, pretrial):
    act = Act(id=act_id, kind=ActKind.CODE, title="Тест", short_title="Тест")
    p = Provision("test", act, "781", "Оплата услуг", "", "Текст", 0)
    answer = Answer(question="ИП против ООО, 350 000 рублей. " + pretrial, text="Ответ", citations=[Citation(p)], confidence=1.0)
    result = build_lawsuit(answer)
    assert result.status == "requires_information"
    assert not result.applicable
    assert result.text == ""
    assert result.based_on == []
    assert any("претензия" in q for q in result.questions)
    assert any("основания" in q and "суд" in q for q in result.questions)


def test_lawsuit_without_search_returns_questions():
    result = build_lawsuit()
    assert not result.applicable
    assert result.questions
