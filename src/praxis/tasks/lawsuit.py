"""Допуск к подготовке иска до появления проверяемой карточки дела."""
from __future__ import annotations
from dataclasses import dataclass, field
from ..core.models import Answer

@dataclass
class LawsuitResult:
    applicable: bool = False
    text: str = ""
    based_on: list[str] = field(default_factory=list)
    note: str = "Для подготовки проекта иска требуются сведения и проверка материалов дела."
    disclaimer: str = "Проект иска доступен после проверки фактов и процессуальных условий."
    status: str = "requires_information"
    questions: list[str] = field(default_factory=lambda: [
        "Кто стороны спора и каков их статус? Предоставьте договор и приложения.",
        "Какова заявленная сумма долга, срок оплаты и какие документы подтверждают исполнение?",
        "Когда и как направлена претензия? Есть ли подтверждение направления, сведения о получении и ответ?",
        "Какой суд указан в поручении и каковы основания его выбора? Предоставьте условие договора о подсудности и адрес ответчика.",
    ])

def build_lawsuit(answer: Answer | None = None) -> LawsuitResult:
    """Поисковый ответ не подтверждает факты и не разрешает сборку иска.

    Аргумент сохранён для совместимости вызовов. До появления карточки дела
    с проверенными сведениями строковый интерфейс всегда возвращает вопросы.
    """
    return LawsuitResult()
