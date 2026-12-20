"""Kho kiến thức đang publish, nạp vào bộ nhớ (spec mục 8).

Làm mới kiểu "lười" như facility/facilities.py: lượt đọc đầu tiên sau khi bản
trong bộ nhớ quá KB_REFRESH_SECONDS thì đọc lại toàn bộ bản đang publish (vài
trăm dòng). Không có tác vụ nền.

Không bao giờ ném lỗi ra người gọi: kho chỉ bổ sung cho câu trả lời.
- Đọc DB lỗi: giữ bản cũ (lần đầu thì kho rỗng), thử lại sau một chu kỳ.
- Item đang publish nhưng không còn hợp lệ (danh mục triệu chứng hoặc schema
  đổi sau khi duyệt): bỏ riêng item đó, kéo theo triệu chứng trỏ tới red flag
  bị bỏ. Ghi log kb_item_skipped để người duyệt sửa.
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import metrics
from app.config import settings
from app.db.models import KbAuditLog, KbSource
from app.db.session import db_session
from app.services.facility import catalog
from app.services.knowledge import admin
from app.services.knowledge.schemas import (
    AGE_GROUPS, Escalation, Question, RedFlagContent, SourceRecord, SymptomContent,
)
from app.services.knowledge.validate import KnowledgeSet, validate

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RedFlag:
    id: str
    text: str
    urgency: str
    emergency_kind: str | None
    keywords_unaccented: tuple[str, ...]


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str


@dataclass(frozen=True)
class SymptomKnowledge:
    """Một triệu chứng cho một nhóm tuổi: đã gộp age_overrides, đã lọc red flag
    theo age_groups, đã thay id red flag / nguồn bằng nội dung."""

    key: str
    name: str
    age_group: str
    default_urgency: str
    red_flags: tuple[RedFlag, ...]
    escalations: tuple[Escalation, ...]
    questions: tuple[Question, ...]
    self_care: tuple[str, ...]
    see_doctor_if: tuple[str, ...]
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class Snapshot:
    # (key, age_group) → nội dung đã gộp
    symptoms: Mapping[tuple[str, str], SymptomKnowledge] = field(default_factory=lambda: MappingProxyType({}))
    # Mọi red flag hợp lệ đang publish, kể cả red flag chưa gắn vào triệu chứng
    # nào: chat dò red flag trên câu hỏi mà không cần biết triệu chứng.
    red_flags: Mapping[str, RedFlag] = field(default_factory=lambda: MappingProxyType({}))
    # id lớn nhất trong kb_audit_log lúc đọc: mọi approve / rollback / retire
    # đều thêm một dòng, nên giá trị này cho biết đang dùng trạng thái nào.
    version: str = ""
    checked_at: float = 0.0

    def symptom(self, key: str, age_group: str) -> SymptomKnowledge | None:
        return self.symptoms.get((key, age_group))


EMPTY = Snapshot()
_snapshot: Snapshot | None = None
_lock = asyncio.Lock()


def reset() -> None:
    """Dùng cho test."""
    global _snapshot
    _snapshot = None


async def get_symptom(key: str, age_group: str) -> SymptomKnowledge | None:
    return (await get()).symptom(key, age_group)


async def get() -> Snapshot:
    global _snapshot
    if not settings.kb_enabled:
        return EMPTY
    if _fresh(_snapshot):
        return _snapshot
    async with _lock:
        current = _snapshot
        if _fresh(current):
            return current
        try:
            async with db_session() as db:
                contents, sources, version = await _read(db)
            _snapshot = build(contents, sources, version)
            metrics.incr("kb_reloads")
        except Exception:
            metrics.incr("kb_refresh_failed")
            logger.exception("Không đọc được kho kiến thức, dùng bản cũ (version=%s)",
                             current.version if current else "-")
            # Thử lại sau một chu kỳ, không phải ở mọi lượt đọc.
            base = current or EMPTY
            _snapshot = Snapshot(base.symptoms, base.red_flags, base.version, time.monotonic())
        return _snapshot


def _fresh(snapshot: Snapshot | None) -> bool:
    return snapshot is not None and time.monotonic() - snapshot.checked_at < settings.kb_refresh_seconds


async def _read(db: AsyncSession) -> tuple[dict[admin.ItemRef, dict], dict[str, dict], str]:
    contents = await admin.published_contents(db)
    sources = {s.id: admin.source_dict(s) for s in (await db.scalars(select(KbSource))).all()}
    version = await db.scalar(select(func.max(KbAuditLog.id)))
    return contents, sources, str(version or "")


def build(contents: dict[admin.ItemRef, dict], sources: dict[str, dict], version: str) -> Snapshot:
    """Dựng snapshot từ nội dung đang publish. Bỏ item không hợp lệ cho tới khi
    phần còn lại hợp lệ với nhau."""
    contents = dict(contents)
    while True:
        ks = KnowledgeSet(
            symptoms={k: c for (kind, k), c in contents.items() if kind == "symptom"},
            red_flags={k: c for (kind, k), c in contents.items() if kind == "red_flag"},
            sources=sources,
        )
        broken: dict[admin.ItemRef, str] = {}
        for issue in validate(ks):
            if issue.kind != "source":
                broken.setdefault((issue.kind, issue.key), f"{issue.code}: {issue.message}")
        if not broken:
            break
        for (kind, key), reason in broken.items():
            metrics.incr("kb_item_skipped")
            logger.error("kb_item_skipped kind=%s key=%s reason=%s", kind, key, reason)
            contents.pop((kind, key))

    red_flags = {k: RedFlagContent.model_validate(c) for (kind, k), c in contents.items() if kind == "red_flag"}
    resolved = {
        rid: RedFlag(rid, rf.text, rf.urgency, rf.emergency_kind, tuple(rf.keywords_unaccented))
        for rid, rf in sorted(red_flags.items())
    }
    parsed_sources = {sid: SourceRecord.model_validate(raw) for sid, raw in sources.items()}
    merged: dict[tuple[str, str], SymptomKnowledge] = {}
    for (kind, key), content in contents.items():
        if kind != "symptom":
            continue
        symptom = SymptomContent.model_validate(content)
        for age_group in AGE_GROUPS:
            merged[(key, age_group)] = _merge(key, symptom, age_group, red_flags, resolved, parsed_sources)
    return Snapshot(MappingProxyType(merged), MappingProxyType(resolved), version, time.monotonic())


def _merge(
    key: str, s: SymptomContent, age_group: str,
    red_flags: dict[str, RedFlagContent], resolved: dict[str, RedFlag], sources: dict[str, SourceRecord],
) -> SymptomKnowledge:
    override = s.age_overrides.get(age_group)
    rf_ids = list(s.triage.red_flags) + (list(override.red_flags_add) if override else [])
    escalations = list(s.triage.escalations) + (list(override.escalations_add) if override else [])
    default = (override.default_urgency if override else None) or s.triage.default_urgency
    return SymptomKnowledge(
        key=key,
        name=catalog.symptom_name(key),
        age_group=age_group,
        default_urgency=default,
        red_flags=tuple(resolved[rid] for rid in rf_ids if age_group in red_flags[rid].age_groups),
        escalations=tuple(escalations),
        questions=tuple(s.questions),
        self_care=tuple(s.self_care),
        see_doctor_if=tuple(s.see_doctor_if),
        sources=tuple(Source(sid, sources[sid].title, sources[sid].url) for sid in s.sources),
    )
