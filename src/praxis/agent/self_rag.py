"""Self-RAG оркестратор — прозрачный (glass-box) луп.

    поиск → rerank → оценка достаточности → (доп-поиск/переформулировка) → ответ →
    проверка цитат

Каждый шаг пишется в `Answer.steps`, чтобы рассуждение было видимым (философия glia).
Останавливается, когда релевантность найденного достаточна, либо после `max_rounds`.
Проверку сгенерированного ответа делает Citation Verifier: у LLM-ответа каждый тезис
проверяется против норм (неподтверждённое — в unverified и не выдаётся за факт); у
экстрактивного ответа текст дословно взят из закона и грунтован по построению.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..cases.index import build_case_index, related_cases
from ..core.models import Answer, CaseDecision, Citation, Verdict
from ..generate.base import Answerer
from ..retrieve.base import Reranker, Retriever
from ..retrieve.query import parse_reference, search_query
from ..span import find_support_span
from ..verify.base import CitationVerifier
from ..verify.output import verify_output

_LOW_CONFIDENCE_NOTE = (
    "Точного ответа по корпусу не найдено. Найденные фрагменты требуют проверки."
)


@dataclass
class SelfRAGConfig:
    retrieve_pool: int = 20
    rerank_pool: int = 16  # верхний предел кандидатов на реранк (граф может добавить много)
    rerank_top_k: int = 6
    answer_top_k: int = 5
    max_rounds: int = 2
    sufficiency_score: float = 0.35  # ниже — делаем доп-раунд с переформулировкой
    relevance_floor: float = 0.15  # нормы слабее — отбрасываем из ответа как шум
    max_citations: int = 4  # верхняя граница числа норм в ответе
    # Ниже порога — честно предупреждаем, что прямого ответа нет. Калибровано по
    # cross-encoder bge-reranker-v2-m3: off-topic он оценивает ~0.50 (sigmoid логита≈0,
    # «не знаю»), релевантные нормы — 0.60–0.73. 0.55 отделяет одно от другого.
    min_confidence: float = 0.55


class SelfRAG:
    def __init__(
        self,
        retriever: Retriever,
        verifier: CitationVerifier,
        answerer: Answerer,
        reranker: Reranker | None = None,
        config: SelfRAGConfig | None = None,
        cases: list[CaseDecision] | None = None,
    ) -> None:
        self.retriever = retriever
        self.verifier = verifier
        self.answerer = answerer
        self.reranker = reranker
        self.config = config or SelfRAGConfig()
        self.case_index = build_case_index(c for c in (cases or []) if c.has_verified_source)

    def answer(self, question: str) -> Answer:
        cfg = self.config
        steps: list[str] = []
        pool: dict = {}  # provision.id -> RetrievedProvision (лучший скор)
        query = search_query(question)
        exact = parse_reference(question) is not None

        for rnd in range(1, cfg.max_rounds + 1):
            cands = self.retriever.search(query, top_k=cfg.retrieve_pool)
            cands = cands[: cfg.rerank_pool]  # ограничиваем нагрузку на реранкер (GPU)
            if self.reranker is not None and not exact:
                cands = self.reranker.rerank(query, cands, top_k=cfg.rerank_top_k)
            else:
                cands = cands[: cfg.rerank_top_k]

            for c in cands:
                cur = pool.get(c.provision.id)
                if cur is None or c.score > cur.score:
                    pool[c.provision.id] = c

            top_score = cands[0].score if cands else 0.0
            steps.append(
                f"Раунд {rnd}: «{query}» → {len(cands)} кандидатов (топ score {top_score:.2f})"
            )
            if exact:
                break
            if cands and top_score >= cfg.sufficiency_score:
                steps.append("Релевантность достаточная — формирую ответ.")
                break
            if rnd < cfg.max_rounds:
                query = self._reformulate(search_query(question), cands)
                steps.append("Релевантность низкая — переформулирую запрос и до-ищу.")

        ranked = sorted(pool.values(), key=lambda r: r.score, reverse=True)
        provisions = ranked[: cfg.answer_top_k]

        if not provisions:
            answer = self.answerer.answer(question, provisions)
            if exact:
                answer.text = "Указанный акт, статья или пункт отсутствует в загруженном корпусе. Реквизиты не заменены похожими нормами."
            answer.confidence = 0.0
            answer.steps = steps + ["Норм не найдено."]
            return answer

        if getattr(self.answerer, "synthesizes", False):
            answer = self.answerer.answer(question, provisions)
            answer.text, verified, unverified = verify_output(
                answer.text, [r.provision for r in provisions], self.verifier,
            )
            answer.verified = verified
            answer.unverified_claims = unverified
            total = len(verified) + len(unverified)
            answer.confidence = round(len(verified) / total, 3) if total else 0.0
        else:
            # Релевантность и уверенность — по реранкеру (семантика). NLI-верификатор —
            # инструмент проверки ТЕЗИСОВ, а не вопроса; на экстрактивном ответе (норма и
            # есть ответ) entailment-вердикт не применяется, verified остаётся пустым.
            # provisions уже отранжированы по скору реранкера (0..1).
            kept = [r for r in provisions if r.score >= cfg.relevance_floor]
            kept = kept[: cfg.max_citations] or provisions[:1]
            answer = self.answerer.answer(question, kept)
            answer.confidence = round(min(1.0, max(0.0, kept[0].score)), 3) if kept else 0.0
            # Честность важнее вида уверенного ответа: при низкой релевантности прямо
            # говорим, что точного ответа нет, а не выдаём слабые совпадения за факт.
            if answer.confidence < cfg.min_confidence:
                answer.text = _LOW_CONFIDENCE_NOTE + "\n\n" + answer.text

        # Подсвечиваем в каждой норме фразу, релевантную вопросу (span-level).
        answer.citations = [
            Citation(c.provision, span=find_support_span(question, c.provision.text))
            for c in answer.citations
        ]

        # Судебная практика по процитированным нормам (граф «норма → дело»).
        if self.case_index:
            answer.related_cases = related_cases(
                [(c.provision.act.id, c.provision.article_number) for c in answer.citations],
                self.case_index,
            )

        if getattr(self.answerer, "synthesizes", False):
            supported = sum(1 for vc in answer.verified if vc.verdict == Verdict.SUPPORTS)
            answer.steps = steps + [
                f"Проверка тезисов: подтверждено нормой {supported}, "
                f"без опоры {len(answer.unverified_claims)}."
            ]
        else:
            answer.steps = steps + [
                f"Найдено фрагментов для проверки: {len(answer.citations)} "
                f"(релевантность {answer.confidence:.0%})."
            ]
        return answer

    def _reformulate(self, question: str, cands) -> str:
        titles = " ".join(dict.fromkeys(c.provision.article_title for c in cands[:3]))
        return f"{question} {titles}".strip() if titles else question
