"""Ràng buộc DB của kho kiến thức triệu chứng (spec 2026-11-26, mục 4).

Các ràng buộc này là lớp chặn cuối: script import / publish đã kiểm trước,
nhưng ai ghi thẳng vào DB cũng không tạo được bản approved thiếu người duyệt
hay phiên bản mồ côi."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.db.models import KbAuditLog, KbItem, KbItemVersion, KbSource
from app.db.session import db_session

NOW = datetime(2026, 11, 26, tzinfo=timezone.utc)


def version_row(**overrides) -> dict:
    row = {
        "kind": "symptom", "key": "headache", "version": 1, "content": {"triage": {}},
        "content_hash": "a" * 64, "status": "draft", "author": "BS. A", "origin": "kb.xlsx!symptoms:2",
    }
    row.update(overrides)
    return row


async def add_item(kind="symptom", key="headache"):
    async with db_session() as db:
        await db.execute(insert(KbItem).values(kind=kind, key=key))
        await db.commit()


async def insert_version(**overrides):
    async with db_session() as db:
        await db.execute(insert(KbItemVersion).values(**version_row(**overrides)))
        await db.commit()


async def test_luu_ban_nhap_va_ban_da_duyet(db_maker):
    await add_item()
    await insert_version()
    await insert_version(version=2, status="approved", reviewer="BS. B", reviewed_at=NOW)
    async with db_session() as db:
        rows = (await db.execute(select(KbItemVersion.version, KbItemVersion.status))).all()
    assert sorted(rows) == [(1, "draft"), (2, "approved")]


async def test_ban_approved_bat_buoc_co_nguoi_duyet_va_ngay_duyet(db_maker):
    await add_item()
    with pytest.raises(IntegrityError):
        await insert_version(status="approved", reviewer="BS. B", reviewed_at=None)
    with pytest.raises(IntegrityError):
        await insert_version(status="approved", reviewer=None, reviewed_at=NOW)


async def test_status_ngoai_danh_sach_bi_chan(db_maker):
    await add_item()
    with pytest.raises(IntegrityError):
        await insert_version(status="published")


async def test_kind_ngoai_danh_sach_bi_chan(db_maker):
    with pytest.raises(IntegrityError):
        await add_item(kind="disease")


async def test_khong_trung_phien_ban(db_maker):
    await add_item()
    await insert_version()
    with pytest.raises(IntegrityError):
        await insert_version(content_hash="b" * 64)


async def test_phien_ban_phai_thuoc_mot_item(db_maker):
    with pytest.raises(IntegrityError):
        await insert_version(key="khong_co")


async def test_cung_key_khac_kind_la_hai_item(db_maker):
    await add_item(kind="symptom", key="x")
    await add_item(kind="red_flag", key="x")
    async with db_session() as db:
        assert len((await db.execute(select(KbItem))).all()) == 2


async def test_nguon_chi_nhan_use_reference_hoac_adapted(db_maker):
    base = {"title": "Headaches", "url": "https://www.nhs.uk/conditions/headaches/",
            "license": "OGL-3.0", "accessed_at": date(2026, 11, 20)}
    async with db_session() as db:
        await db.execute(insert(KbSource).values(id="nhs_headaches", use="reference", **base))
        await db.commit()
    with pytest.raises(IntegrityError):
        async with db_session() as db:
            await db.execute(insert(KbSource).values(id="nhs_2", use="copied", **base))
            await db.commit()


async def test_audit_log_tu_tang_id_va_chan_action_la(db_maker):
    async with db_session() as db:
        for action in ("import", "publish"):
            await db.execute(insert(KbAuditLog).values(
                actor="BS. B", action=action, kind="symptom", key="headache", version=1,
            ))
        await db.commit()
        ids = (await db.scalars(select(KbAuditLog.id).order_by(KbAuditLog.id))).all()
    assert len(ids) == 2 and ids[0] < ids[1]
    with pytest.raises(IntegrityError):
        async with db_session() as db:
            await db.execute(insert(KbAuditLog).values(
                actor="x", action="delete", kind="symptom", key="headache",
            ))
            await db.commit()
