"""
Ghép 3 lớp của Phase 3 lại: lọc input -> gọi OpenAI -> validate output.

Tách khỏi consumer để test được toàn bộ logic trả lời mà không cần Kafka.
"""

import logging

from app.config import settings
from app.db.repository import ConversationContext
from app.schemas import ChatAnswer, ChatRequestMessage, ChatResponseMessage
from app import metrics
from app.services import cost, glossary, input_filter, openai_client, output_validator
from app.services.knowledge import chat as kb_chat

logger = logging.getLogger(__name__)

BLOCKED_ANSWER = ChatAnswer(
    answer=(
        "Mình chỉ hỗ trợ các câu hỏi về sức khoẻ và quyền lợi bảo hiểm thôi nhé. "
        "Bạn có thể hỏi mình về triệu chứng, cách chăm sóc sức khoẻ tại nhà, "
        "hoặc các điều khoản trong hợp đồng bảo hiểm."
    ),
    out_of_scope=True,
    refusal_reason="injection",
    should_see_doctor=False,
    follow_up_questions=[],
)


async def answer_question(
    message: ChatRequestMessage,
    context: ConversationContext | None = None,
    model: str | None = None,
    document_context: str | None = None,
) -> ChatResponseMessage:
    """
    Sinh câu trả lời cho 1 request, có thể kèm ngữ cảnh hội thoại (Phase 4). Lỗi gọi OpenAI được ném lên cho consumer
    (retry/backoff/dead-letter là việc của Phase 5).
    """
    version = settings.prompt_version
    model = model or settings.openai_model

    # Kho kiến thức do bác sĩ duyệt (KB_CHAT_ENABLED). Dò cả khi câu hỏi sắp bị
    # chặn: câu bị chặn mà khớp red flag cấp cứu vẫn phải được bảo đi cấp cứu.
    kb = await kb_chat.for_question(message.content, _previous_questions(context))

    def _response(
        answer: ChatAnswer, status: str, detail: str = "", usage: dict | None = None
    ) -> ChatResponseMessage:
        metrics.incr(f"answers_{status}")
        return ChatResponseMessage(
            request_id=message.request_id,
            user_id=message.user_id,
            session_id=message.session_id,
            status=status,
            answer=answer,
            prompt_version=version,
            model=model,
            detail=detail,
            usage=usage or {},
            kb=kb.meta if kb else {},
        )

    verdict = input_filter.check(message.content)
    if verdict.blocked:
        # Chặn trước khi gọi API: vừa đỡ tốn tiền, vừa không cho người dùng
        # dùng chính model để dò xem filter nào đang chạy.
        # Quota VẪN bị trừ (đã trừ ở tầng API) — nếu hoàn lại thì việc thử
        # injection trở thành miễn phí và không giới hạn.
        logger.warning(
            "Chặn injection request_id=%s user_id=%s reasons=%s matches=%s",
            message.request_id,
            message.user_id,
            verdict.reasons,
            verdict.matches,
        )
        metrics.incr("input_blocked")
        # Câu bị chặn mà có dấu hiệu cấp cứu thì vẫn phải bảo người ta đi cấp
        # cứu: chặn nhầm một câu thật là chuyện có thể xảy ra (xem
        # input_filter), và cái giá của việc im lặng ở đây quá đắt.
        blocked = (
            output_validator.EMERGENCY_FALLBACK_ANSWER
            if output_validator.mentions_emergency(message.content) or (kb and kb.emergency)
            else BLOCKED_ANSWER
        )
        return _response(blocked, "blocked", ",".join(verdict.reasons))

    health_context = message.health_context
    if health_context and input_filter.check(health_context).blocked:
        # Hồ sơ cũng là chữ người dùng tự gõ. Có dấu hiệu injection thì bỏ hồ
        # sơ, vẫn trả lời câu hỏi — không chặn cả lượt vì một ô ghi chú.
        logger.warning("Bỏ health_context có dấu hiệu injection request_id=%s", message.request_id)
        metrics.incr("health_context_dropped")
        health_context = None

    if document_context and input_filter.check(document_context).blocked:
        logger.warning("Bỏ document_context có dấu hiệu injection request_id=%s", message.request_id)
        metrics.incr("document_context_dropped")
        document_context = None

    hints = glossary.hints_for(message.content)
    if hints:
        logger.info(
            "glossary request_id=%s terms=%s version=%s", message.request_id, hints.term_ids, hints.version
        )

    if kb:
        _record_kb(message, kb)

    generation = await openai_client.generate(
        message.content, version, context, model, health_context, document_context,
        hints.text if hints else None, kb.text if kb else None,
    )
    usage = cost.record(generation.usage, model)

    outcome = output_validator.validate(generation.answer, version, message.content)
    if not outcome.ok:
        logger.warning(
            "Câu trả lời không qua validate request_id=%s reasons=%s",
            message.request_id,
            outcome.reasons,
        )
        metrics.incr("output_blocked")
        answer = output_validator.EMERGENCY_FALLBACK_ANSWER if kb and kb.emergency else outcome.answer
        return _response(answer, "blocked", outcome.detail, usage)

    # Phần code bảo đảm, không phụ thuộc model: red flag cấp cứu khớp câu hỏi
    # thì câu đầu phải bảo đi cấp cứu; khám trong ngày thì bật should_see_doctor.
    outcome.answer = output_validator.with_emergency_lead(
        message.content, outcome.answer, version, force=bool(kb and kb.emergency)
    )
    if kb and kb.same_day and not outcome.answer.should_see_doctor:
        outcome.answer = outcome.answer.model_copy(update={"should_see_doctor": True})

    claims = output_validator.absolute_claims(outcome.answer.answer)
    if claims:
        metrics.incr("answer_absolute_claim")
        for name in claims:
            metrics.incr(f"answer_absolute_claim_{name}")
        # Không log câu trả lời: chỉ tên mẫu, để biết prompt cần sửa ở đâu.
        logger.info("Câu trả lời có cụm tuyệt đối request_id=%s patterns=%s", message.request_id, claims)

    return _response(outcome.answer, "ok", usage=usage)


def _previous_questions(context: ConversationContext | None) -> list[str]:
    """Câu hỏi trước của phiên, mới nhất trước (để nhận triệu chứng người dùng
    nói từ lượt trước mà câu đang hỏi không nhắc lại)."""
    if context is None:
        return []
    return [m.content for m in reversed(context.recent) if m.role == "user" and m.content]


def _record_kb(message: ChatRequestMessage, kb: kb_chat.KbContext) -> None:
    if kb.text:
        metrics.incr("kb_chat_block_added")
    if kb.emergency:
        metrics.incr("kb_chat_red_flag_emergency")
    if kb.same_day:
        metrics.incr("kb_chat_red_flag_same_day")
    # Không log câu hỏi.
    logger.info(
        "kb_chat request_id=%s symptoms=%s red_flags=%s version=%s chars=%s",
        message.request_id, list(kb.symptoms), [rf.id for rf in kb.red_flags], kb.version, len(kb.text),
    )


ERROR_ANSWER = ChatAnswer(
    answer=(
        "Xin lỗi, hệ thống đang gặp sự cố nên chưa trả lời được câu hỏi của bạn. "
        "Lượt hỏi này không bị tính, bạn vui lòng thử lại sau ít phút nhé."
    ),
    out_of_scope=False,
    refusal_reason="",
    should_see_doctor=False,
    follow_up_questions=[],
)


PROCESSING_ANSWER = ChatAnswer(
    answer="Mình đang tìm câu trả lời cho bạn, chờ một chút nhé...",
    out_of_scope=False,
    refusal_reason="",
    should_see_doctor=False,
    follow_up_questions=[],
)
