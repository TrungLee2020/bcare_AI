"""Kho kiến thức trong /v1/chat (docs/superpowers/specs/2026-11-26-kb-chat-integration-design.md).

- Nhận triệu chứng bằng chữ (`catalog.literal_matches`, cùng bộ dò với gợi ý cơ
  sở khám): câu đang hỏi trước, rồi 2 câu hỏi gần nhất. Không gọi thêm model.
- Dò red flag của toàn kho trên câu đang hỏi, khớp trọn từ trên chữ đã bỏ dấu.
- Dựng khối kiến thức (chữ thường, không markdown) cho prompt.

Không bao giờ làm hỏng lượt chat: lỗi thì log, trả None, Bụt trả lời như khi
không có kho.
"""

import logging
import re
from dataclasses import dataclass

from app import metrics
from app.config import settings
from app.services.facility import catalog
from app.services.input_filter import normalize
from app.services.knowledge import store
from app.services.knowledge.store import RedFlag, Snapshot, SymptomKnowledge

logger = logging.getLogger(__name__)

HEADER = "Kiến thức về triệu chứng do bác sĩ của bCare soạn và duyệt."
HISTORY_QUESTIONS = 2
SIGN_ORDER = ("emergency", "same_day", "soon", "routine")
SIGNS_HEADING = {
    "emergency": "Cần đi cấp cứu ngay (gọi 115) nếu có:",
    "same_day": "Cần đi khám trong hôm nay nếu có:",
    "soon": "Nên đi khám trong vài ngày tới nếu có:",
    "routine": "Nên đặt lịch khám nếu có:",
}
EXTRA_SIGN = {
    "emergency": "cần đi cấp cứu ngay",
    "same_day": "cần đi khám trong hôm nay",
    "soon": "nên đi khám trong vài ngày tới",
    "routine": "nên đặt lịch khám",
}
DEFAULT = {
    "same_day": "cần đi khám trong hôm nay",
    "soon": "nên đi khám trong vài ngày tới",
    "routine": "nên đặt lịch khám",
    "self_care": "thường có thể tự theo dõi tại nhà",
}
OUTCOME = {
    "emergency": "cấp cứu",
    "same_day": "khám trong hôm nay",
    "soon": "khám trong vài ngày tới",
    "routine": "đặt lịch khám",
}


@dataclass(frozen=True)
class KbContext:
    text: str  # khối kiến thức; "" khi chỉ khớp red flag mà không nhận ra triệu chứng nào trong kho
    symptoms: tuple[str, ...]  # key có trong khối, theo thứ tự trong khối
    red_flags: tuple[RedFlag, ...]  # red flag khớp câu đang hỏi
    version: str  # Snapshot.version
    truncated: bool = False

    @property
    def emergency(self) -> bool:
        return any(rf.urgency == "emergency" for rf in self.red_flags)

    @property
    def same_day(self) -> bool:
        return any(rf.urgency == "same_day" for rf in self.red_flags)

    @property
    def meta(self) -> dict:
        """Ghi vào meta của lượt trả lời: câu trả lời dựa trên bản kho nào."""
        return {"version": self.version, "symptoms": list(self.symptoms), "red_flags": [rf.id for rf in self.red_flags]}


async def for_question(question: str, history: list[str]) -> KbContext | None:
    """`history`: các câu hỏi trước của phiên, mới nhất trước."""
    if not (settings.kb_enabled and settings.kb_chat_enabled):
        return None
    try:
        snapshot = await store.get()
        return build(
            snapshot, question, history,
            max_symptoms=settings.kb_chat_max_symptoms, max_chars=settings.kb_chat_max_chars,
        )
    except Exception:
        metrics.incr("kb_chat_failed")
        logger.exception("Không dựng được khối kiến thức, trả lời không có kho")
        return None


def build(
    snapshot: Snapshot, question: str, history: list[str], *, max_symptoms: int, max_chars: int
) -> KbContext | None:
    keys = detect_symptoms(snapshot, question, history, max_symptoms)
    red_flags = match_red_flags(snapshot, question)
    if not keys and not red_flags:
        return None
    text, kept, truncated = render(snapshot, keys, max_chars)
    if truncated:
        metrics.incr("kb_chat_block_truncated")
    return KbContext(text, tuple(kept), tuple(red_flags), snapshot.version, truncated)


def detect_symptoms(snapshot: Snapshot, question: str, history: list[str], limit: int) -> list[str]:
    keys: list[str] = []
    for text in [question, *history[:HISTORY_QUESTIONS]]:
        for key, _ in catalog.literal_matches(text):
            if key not in keys and snapshot.symptom(key, "adult") is not None:
                keys.append(key)
    return keys[:limit]


def match_red_flags(snapshot: Snapshot, question: str) -> list[RedFlag]:
    text = normalize(question)
    return [
        rf for rf in snapshot.red_flags.values()
        if any(re.search(rf"\b{re.escape(keyword)}\b", text) for keyword in rf.keywords_unaccented)
    ]


def render(snapshot: Snapshot, keys: list[str], max_chars: int) -> tuple[str, list[str], bool]:
    """(khối, key đã đưa vào, có bỏ bớt không). Vượt trần thì bỏ triệu chứng từ
    cuối (triệu chứng lấy từ lịch sử nằm cuối), không cắt giữa một triệu chứng."""
    sections: list[str] = []
    kept: list[str] = []
    for key in keys:
        section = _section(snapshot.symptom(key, "adult"), snapshot.symptom(key, "child"))
        if len("\n\n".join([HEADER, *sections, section])) > max_chars:
            return _join(sections), kept, True
        sections.append(section)
        kept.append(key)
    return _join(sections), kept, False


def _join(sections: list[str]) -> str:
    return "\n\n".join([HEADER, *sections]) if sections else ""


def _section(adult: SymptomKnowledge, child: SymptomKnowledge) -> str:
    adult_ids = {rf.id for rf in adult.red_flags}
    child_ids = {rf.id for rf in child.red_flags}
    base_escalation_ids = {e.id for e in adult.escalations}
    common = [rf for rf in adult.red_flags if rf.id in child_ids]
    adult_only = [rf for rf in adult.red_flags if rf.id not in child_ids]
    child_only = [rf for rf in child.red_flags if rf.id not in adult_ids]
    child_escalations = [e for e in child.escalations if e.id not in base_escalation_ids]

    lines = [f"[{adult.name}]"]
    signs = [(rf.urgency, rf.text) for rf in common] + [(e.urgency, e.text) for e in adult.escalations]
    for urgency in SIGN_ORDER:
        texts = [text for u, text in signs if u == urgency]
        if texts:
            lines.append(SIGNS_HEADING[urgency])
            lines += [f"- {text}" for text in texts]
    default = DEFAULT[adult.default_urgency]
    lines.append(f"Đã hỏi rõ và không có các dấu hiệu trên: {default}." if signs else f"Thông thường: {default}.")

    # Validator bảo đảm leads_to trỏ vào phần chung, áp dụng cho mọi nhóm tuổi.
    targets = {rf.id: rf.urgency for rf in adult.red_flags} | {e.id: e.urgency for e in adult.escalations}
    if adult.questions:
        lines.append("Hỏi thêm nếu người dùng chưa nói rõ:")
        for q in adult.questions:
            outcomes = [f"{o.label} → {OUTCOME[targets[o.leads_to]]}" for o in q.options if o.leads_to in targets]
            lines.append(f"- {q.ask}" + (f" ({'; '.join(outcomes)})" if outcomes else ""))
    if adult.self_care:
        lines.append("Tự chăm sóc:")
        lines += [f"- {text}" for text in adult.self_care]
    if adult.see_doctor_if:
        lines.append("Nên đi khám nếu:")
        lines += [f"- {text}" for text in adult.see_doctor_if]

    child_lines = [f"- Thêm dấu hiệu {EXTRA_SIGN[rf.urgency]}: {rf.text}" for rf in child_only]
    child_lines += [f"- Thêm dấu hiệu {EXTRA_SIGN[e.urgency]}: {e.text}" for e in child_escalations]
    if child.default_urgency != adult.default_urgency:
        child_lines.append(f"- Không có dấu hiệu nguy hiểm: {DEFAULT[child.default_urgency]}.")
    if child_lines:
        lines += ["Riêng trẻ em (16 tuổi trở xuống):", *child_lines]
    if adult_only:
        lines.append("Riêng người lớn:")
        lines += [f"- Thêm dấu hiệu {EXTRA_SIGN[rf.urgency]}: {rf.text}" for rf in adult_only]
    return "\n".join(lines)
