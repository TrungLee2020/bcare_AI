"""Nhập file vào DB và duyệt / publish kho kiến thức (spec mục 6).

Mọi hàm nhận một AsyncSession và chỉ flush; commit hay rollback do người gọi
(db_session() commit khi thoát bình thường, rollback khi có exception).

Quy tắc:
- Import: có lỗi (sheet hoặc validate) thì không ghi gì. Item có nội dung
  khác bản mới nhất thành một bản draft mới; nội dung y hệt thì bỏ qua.
- Mọi thay đổi bản đang publish (approve, rollback, retire) đều validate lại
  toàn bộ bộ đang publish sau thay đổi. Nhờ vậy không publish được triệu chứng
  trỏ tới red flag chưa publish, không gỡ được red flag đang được dùng, và
  không sửa được red flag làm hỏng triệu chứng đang dùng nó.
"""

import difflib
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KbAuditLog, KbItem, KbItemVersion, KbSource
from app.services.knowledge.schemas import RedFlagContent, SourceRecord, SymptomContent
from app.services.knowledge.sheet import ParsedSheet
from app.services.knowledge.validate import KnowledgeSet, validate

CONTENT_MODELS: dict[str, type[BaseModel]] = {"symptom": SymptomContent, "red_flag": RedFlagContent}

ItemRef = tuple[str, str]  # (kind, key)
VersionRef = tuple[str, str, int]  # (kind, key, version)


class PublishError(Exception):
    def __init__(self, message: str, issues: list[str] | None = None):
        super().__init__(message)
        self.issues = issues or []


@dataclass
class ImportResult:
    errors: list[str] = field(default_factory=list)
    created: list[VersionRef] = field(default_factory=list)
    unchanged: list[ItemRef] = field(default_factory=list)
    sources_changed: list[str] = field(default_factory=list)
    # diff của bản mới so với bản đang publish (rỗng: chưa có bản publish)
    diffs: dict[VersionRef, str] = field(default_factory=dict)


def content_hash(content: dict) -> str:
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def render(content: dict | None) -> str:
    return "" if content is None else json.dumps(content, ensure_ascii=False, indent=2)


def diff(old: dict | None, new: dict | None, label: str) -> str:
    lines = difflib.unified_diff(
        render(old).splitlines(), render(new).splitlines(),
        fromfile=f"{label} (đang publish)", tofile=f"{label} (bản mới)", lineterm="",
    )
    return "\n".join(lines)


# --- import -------------------------------------------------------------------

async def import_workbook(db: AsyncSession, parsed: ParsedSheet, *, actor: str, dry_run: bool = False) -> ImportResult:
    result = ImportResult()
    if parsed.errors:
        result.errors = [str(e) for e in parsed.errors]
        return result

    latest = await latest_versions(db)
    db_sources = {s.id: s for s in (await db.scalars(select(KbSource))).all()}

    # Bộ để validate: phần đang có trong DB (bản mới nhất), đè bằng phần trong file.
    ks = _knowledge({ref: v.content for ref, v in latest.items()}, {sid: _source_dict(s) for sid, s in db_sources.items()})
    ks.symptoms.update(parsed.knowledge.symptoms)
    ks.red_flags.update(parsed.knowledge.red_flags)
    ks.sources.update(parsed.knowledge.sources)
    if issues := validate(ks):
        result.errors = [f"{parsed.locate(i) or 'DB'} · {i}" for i in issues]
        return result

    published = await published_contents(db)
    new_versions: list[KbItemVersion] = []
    for (kind, key), item in parsed.items.items():
        raw = (parsed.knowledge.symptoms if kind == "symptom" else parsed.knowledge.red_flags)[key]
        content = CONTENT_MODELS[kind].model_validate(raw).model_dump(mode="json")
        digest = content_hash(content)
        prev = latest.get((kind, key))
        if prev is not None and prev.content_hash == digest:
            result.unchanged.append((kind, key))
            continue
        version = prev.version + 1 if prev else 1
        result.created.append((kind, key, version))
        result.diffs[(kind, key, version)] = diff(published.get((kind, key)), content, f"{kind} {key}")
        new_versions.append(KbItemVersion(
            kind=kind, key=key, version=version, content=content, content_hash=digest, status="draft",
            author=item.author, origin=item.origin,
        ))

    new_sources: list[SourceRecord] = []
    for sid, raw in parsed.knowledge.sources.items():
        record = SourceRecord.model_validate(raw)
        if sid not in db_sources or _source_dict(db_sources[sid]) != record.model_dump(mode="json"):
            result.sources_changed.append(sid)
            new_sources.append((sid, record))

    if dry_run:
        return result

    for sid, record in new_sources:
        fields = record.model_dump()
        if sid in db_sources:
            for name, value in fields.items():
                setattr(db_sources[sid], name, value)
        else:
            db.add(KbSource(id=sid, **fields))
    for v in new_versions:
        if (v.kind, v.key) not in latest:
            db.add(KbItem(kind=v.kind, key=v.key))
    await db.flush()
    for v in new_versions:
        db.add(v)
        db.add(KbAuditLog(actor=actor, action="import", kind=v.kind, key=v.key, version=v.version, note=v.origin))
    await db.flush()
    return result


# --- duyệt / publish ---------------------------------------------------------------

async def approve(db: AsyncSession, kind: str, key: str, *, version: int, reviewer: str) -> None:
    reviewer = reviewer.strip()
    v = await _version(db, kind, key, version)
    if v.status != "draft":
        raise PublishError(f"chỉ duyệt được bản draft; {kind} {key} bản {version} đang là {v.status}")
    if not reviewer:
        raise PublishError("thiếu tên người duyệt")
    if reviewer.casefold() == v.author.strip().casefold():
        raise PublishError(f"người duyệt phải khác người soạn ({v.author})")
    await _check_published_set(db, {(kind, key): v.content})

    now = _now()
    v.status, v.reviewer, v.reviewed_at = "approved", reviewer, now
    await _point(db, kind, key, version, reviewer, now)
    db.add(KbAuditLog(actor=reviewer, action="approve", kind=kind, key=key, version=version))
    db.add(KbAuditLog(actor=reviewer, action="publish", kind=kind, key=key, version=version))
    await db.flush()


async def reject(db: AsyncSession, kind: str, key: str, *, version: int, reviewer: str, note: str) -> None:
    if not note.strip():
        raise PublishError("cần ghi lý do từ chối")
    v = await _version(db, kind, key, version)
    if v.status != "draft":
        raise PublishError(f"chỉ từ chối được bản draft; {kind} {key} bản {version} đang là {v.status}")
    v.status, v.reviewer, v.reviewed_at = "rejected", reviewer.strip(), _now()
    db.add(KbAuditLog(actor=reviewer.strip(), action="reject", kind=kind, key=key, version=version, note=note.strip()))
    await db.flush()


async def rollback(db: AsyncSession, kind: str, key: str, *, version: int, actor: str) -> None:
    v = await _version(db, kind, key, version)
    if v.status != "approved":
        raise PublishError(f"chỉ quay về được bản approved; {kind} {key} bản {version} đang là {v.status}")
    item = await db.get(KbItem, (kind, key))
    if item.published_version == version:
        raise PublishError(f"{kind} {key} đang dùng bản {version} rồi")
    await _check_published_set(db, {(kind, key): v.content})
    await _point(db, kind, key, version, actor.strip(), _now())
    db.add(KbAuditLog(actor=actor.strip(), action="rollback", kind=kind, key=key, version=version))
    await db.flush()


async def retire(db: AsyncSession, kind: str, key: str, *, actor: str) -> None:
    item = await db.get(KbItem, (kind, key))
    if item is None or item.published_version is None:
        raise PublishError(f"{kind} {key} chưa được publish")
    await _check_published_set(db, {(kind, key): None})
    old = item.published_version
    item.published_version = item.published_at = item.published_by = None
    db.add(KbAuditLog(actor=actor.strip(), action="retire", kind=kind, key=key, version=old))
    await db.flush()


# --- đọc ---------------------------------------------------------------------

async def latest_versions(db: AsyncSession) -> dict[ItemRef, KbItemVersion]:
    newest = (
        select(KbItemVersion.kind, KbItemVersion.key, func.max(KbItemVersion.version).label("version"))
        .group_by(KbItemVersion.kind, KbItemVersion.key)
        .subquery()
    )
    rows = await db.scalars(select(KbItemVersion).join(newest, and_(
        KbItemVersion.kind == newest.c.kind, KbItemVersion.key == newest.c.key,
        KbItemVersion.version == newest.c.version,
    )))
    return {(v.kind, v.key): v for v in rows}


async def published_contents(db: AsyncSession) -> dict[ItemRef, dict]:
    rows = await db.scalars(select(KbItemVersion).join(KbItem, and_(
        KbItem.kind == KbItemVersion.kind, KbItem.key == KbItemVersion.key,
        KbItem.published_version == KbItemVersion.version,
    )))
    return {(v.kind, v.key): v.content for v in rows}


async def status(db: AsyncSession) -> list[tuple[str, str, int | None, int, str]]:
    """(kind, key, bản đang publish, bản mới nhất, trạng thái bản mới nhất)."""
    latest = await latest_versions(db)
    items = {(i.kind, i.key): i for i in (await db.scalars(select(KbItem))).all()}
    return [
        (kind, key, items[(kind, key)].published_version, v.version, v.status)
        for (kind, key), v in sorted(latest.items())
    ]


async def get_version(db: AsyncSession, kind: str, key: str, version: int | None = None) -> tuple[KbItemVersion, str]:
    """Một bản (mặc định bản mới nhất) và diff của nó so với bản đang publish."""
    if version is None:
        latest = (await latest_versions(db)).get((kind, key))
        if latest is None:
            raise PublishError(f"{kind} {key} không có trong kho")
        version = latest.version
    v = await _version(db, kind, key, version)
    current = (await published_contents(db)).get((kind, key))
    return v, diff(current, v.content, f"{kind} {key}")


# --- helpers ---------------------------------------------------------------------

async def _version(db: AsyncSession, kind: str, key: str, version: int) -> KbItemVersion:
    v = await db.get(KbItemVersion, (kind, key, version))
    if v is None:
        raise PublishError(f"{kind} {key} không có bản {version}")
    return v


async def _point(db: AsyncSession, kind: str, key: str, version: int, by: str, now: datetime) -> None:
    item = await db.get(KbItem, (kind, key))
    item.published_version, item.published_at, item.published_by = version, now, by


async def _check_published_set(db: AsyncSession, changes: dict[ItemRef, dict | None]) -> None:
    contents = await published_contents(db)
    for ref, content in changes.items():
        if content is None:
            contents.pop(ref, None)
        else:
            contents[ref] = content
    sources = {s.id: _source_dict(s) for s in (await db.scalars(select(KbSource))).all()}
    if issues := validate(_knowledge(contents, sources)):
        raise PublishError(f"không publish được: {len(issues)} lỗi", [str(i) for i in issues])


def _knowledge(contents: dict[ItemRef, dict], sources: dict[str, dict]) -> KnowledgeSet:
    return KnowledgeSet(
        symptoms={key: c for (kind, key), c in contents.items() if kind == "symptom"},
        red_flags={key: c for (kind, key), c in contents.items() if kind == "red_flag"},
        sources=sources,
    )


def _source_dict(s: KbSource) -> dict:
    return {"title": s.title, "url": s.url, "license": s.license, "use": s.use, "accessed_at": s.accessed_at.isoformat()}


def _now() -> datetime:
    return datetime.now(timezone.utc)
