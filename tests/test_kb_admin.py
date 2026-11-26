"""Nhập file vào DB và duyệt / publish (spec mục 6)."""

import pytest
from sqlalchemy import func, select

from app.db.models import KbAuditLog, KbItem, KbItemVersion, KbSource
from app.db.session import db_session
from app.services.knowledge import admin
from app.services.knowledge.sheet import read_workbook
from tests.kb_workbook import AUTHOR, sample_rows, write_workbook

REVIEWER = "BS. Bình"
SYMPTOM = ("symptom", "headache")
RF_ADULT = ("red_flag", "rf_thunderclap_headache")
RF_CHILD = ("red_flag", "rf_child_lethargy")


def parsed(tmp_path, rows=None, name="kb.xlsx"):
    return read_workbook(write_workbook(tmp_path / name, rows or sample_rows()))


async def do_import(tmp_path, rows=None, dry_run=False, name="kb.xlsx"):
    async with db_session() as db:
        return await admin.import_workbook(db, parsed(tmp_path, rows, name), actor="Trung", dry_run=dry_run)


async def count(model) -> int:
    async with db_session() as db:
        return await db.scalar(select(func.count()).select_from(model))


async def versions(kind_key) -> list[tuple[int, str]]:
    async with db_session() as db:
        rows = await db.execute(
            select(KbItemVersion.version, KbItemVersion.status)
            .where(KbItemVersion.kind == kind_key[0], KbItemVersion.key == kind_key[1])
            .order_by(KbItemVersion.version)
        )
        return [tuple(r) for r in rows]


async def published(kind_key) -> int | None:
    async with db_session() as db:
        item = await db.get(KbItem, kind_key)
        return item.published_version if item else None


async def approve(kind_key, version=1, reviewer=REVIEWER):
    async with db_session() as db:
        await admin.approve(db, *kind_key, version=version, reviewer=reviewer)


async def publish_all(tmp_path):
    await do_import(tmp_path)
    for item in (RF_ADULT, RF_CHILD, SYMPTOM):
        await approve(item)


def changed_self_care(text="Chườm mát trán"):
    rows = sample_rows()
    rows["symptoms"][0] = rows["symptoms"][0][:3] + (text,) + rows["symptoms"][0][4:]
    return rows


# --- import ------------------------------------------------------------------

async def test_import_tao_ban_nhap_dau_tien(db_maker, tmp_path):
    result = await do_import(tmp_path)
    assert result.errors == []
    assert sorted(result.created) == [("red_flag", "rf_child_lethargy", 1), ("red_flag", "rf_thunderclap_headache", 1),
                                      ("symptom", "headache", 1)]
    assert await versions(SYMPTOM) == [(1, "draft")]
    assert await published(SYMPTOM) is None
    assert await count(KbSource) == 1
    async with db_session() as db:
        v = await db.get(KbItemVersion, ("symptom", "headache", 1))
        log = (await db.scalars(select(KbAuditLog).where(KbAuditLog.key == "headache"))).one()
    assert v.author == AUTHOR and v.origin == "kb.xlsx · symptoms!2" and len(v.content_hash) == 64
    assert (log.action, log.actor, log.version) == ("import", "Trung", 1)


async def test_import_lai_dung_file_cu_khong_sinh_ban_moi(db_maker, tmp_path):
    await do_import(tmp_path)
    result = await do_import(tmp_path)
    assert result.created == []
    assert len(result.unchanged) == 3
    assert await count(KbItemVersion) == 3


async def test_doi_noi_dung_chi_sinh_ban_moi_cho_item_doi(db_maker, tmp_path):
    await do_import(tmp_path)
    result = await do_import(tmp_path, changed_self_care())
    assert result.created == [("symptom", "headache", 2)]
    assert await versions(SYMPTOM) == [(1, "draft"), (2, "draft")]


async def test_import_co_loi_khong_ghi_gi_va_bao_dung_dong(db_maker, tmp_path):
    rows = sample_rows()
    rows["symptom_links"][1] = rows["symptom_links"][1][:5] + ("emergency",)
    result = await do_import(tmp_path, rows)
    assert result.created == []
    assert len(result.errors) == 1 and result.errors[0].startswith("symptom_links!3 · symptom headache")
    assert await count(KbItem) == 0 and await count(KbSource) == 0 and await count(KbAuditLog) == 0


async def test_dry_run_khong_ghi_gi(db_maker, tmp_path):
    result = await do_import(tmp_path, dry_run=True)
    assert len(result.created) == 3
    assert await count(KbItem) == 0 and await count(KbSource) == 0


async def test_file_chi_co_trieu_chung_dung_duoc_red_flag_da_co_trong_db(db_maker, tmp_path):
    await do_import(tmp_path)
    rows = changed_self_care()
    rows["red_flags"] = []
    result = await do_import(tmp_path, rows, name="chi_trieu_chung.xlsx")
    assert result.errors == []
    assert result.created == [("symptom", "headache", 2)]


async def test_import_cap_nhat_nguon(db_maker, tmp_path):
    await do_import(tmp_path)
    rows = sample_rows()
    rows["sources"][0] = rows["sources"][0][:1] + ("Headaches (NHS)",) + rows["sources"][0][2:]
    await do_import(tmp_path, rows)
    async with db_session() as db:
        assert (await db.get(KbSource, "nhs_headaches")).title == "Headaches (NHS)"


async def test_import_bao_diff_so_voi_ban_dang_publish(db_maker, tmp_path):
    await publish_all(tmp_path)
    result = await do_import(tmp_path, changed_self_care())
    diff = result.diffs[("symptom", "headache", 2)]
    assert '-    "Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng",' in diff
    assert '+    "Chườm mát trán"' in diff


# --- approve ------------------------------------------------------------------

async def test_duyet_red_flag_roi_trieu_chung_thi_publish(db_maker, tmp_path):
    await publish_all(tmp_path)
    assert [await published(i) for i in (RF_ADULT, RF_CHILD, SYMPTOM)] == [1, 1, 1]
    async with db_session() as db:
        v = await db.get(KbItemVersion, ("symptom", "headache", 1))
        item = await db.get(KbItem, SYMPTOM)
        actions = (await db.scalars(
            select(KbAuditLog.action).where(KbAuditLog.key == "headache").order_by(KbAuditLog.id)
        )).all()
    assert (v.status, v.reviewer) == ("approved", REVIEWER) and v.reviewed_at is not None
    assert item.published_by == REVIEWER and item.published_at is not None
    assert actions == ["import", "approve", "publish"]


async def test_khong_duyet_trieu_chung_khi_red_flag_chua_publish(db_maker, tmp_path):
    await do_import(tmp_path)
    with pytest.raises(admin.PublishError) as exc:
        await approve(SYMPTOM)
    assert any("unknown_red_flag" in issue for issue in exc.value.issues)
    assert await published(SYMPTOM) is None
    assert await versions(SYMPTOM) == [(1, "draft")]


async def test_nguoi_duyet_phai_khac_nguoi_soan(db_maker, tmp_path):
    await do_import(tmp_path)
    with pytest.raises(admin.PublishError, match="khác người soạn"):
        await approve(RF_ADULT, reviewer="  bs. an ")


async def test_chi_duyet_ban_nhap(db_maker, tmp_path):
    await publish_all(tmp_path)
    with pytest.raises(admin.PublishError, match="draft"):
        await approve(SYMPTOM)
    with pytest.raises(admin.PublishError, match="không có"):
        await approve(SYMPTOM, version=9)


def adult_only_red_flag_without_question():
    """Red flag đổi sang chỉ người lớn, triệu chứng bỏ câu hỏi trỏ tới nó: bản mới
    nhất của cả hai hợp lệ với nhau, nên import qua."""
    rows = sample_rows()
    rows["red_flags"][0] = rows["red_flags"][0][:4] + ("adult",) + rows["red_flags"][0][5:]
    rows["questions"] = []
    return rows


async def test_import_chan_thay_doi_lam_hong_ban_moi_nhat(db_maker, tmp_path):
    await do_import(tmp_path)
    rows = sample_rows()
    rows["red_flags"][0] = rows["red_flags"][0][:4] + ("adult",) + rows["red_flags"][0][5:]
    result = await do_import(tmp_path, rows)
    assert len(result.errors) == 1 and "leads_to_age" in result.errors[0]
    assert result.errors[0].startswith("questions!2 · symptom headache")

    # File chỉ có red flag: triệu chứng bị hỏng nằm trong DB.
    rows["symptoms"], rows["symptom_links"], rows["questions"] = [], [], []
    result = await do_import(tmp_path, rows, name="chi_red_flag.xlsx")
    assert len(result.errors) == 1 and result.errors[0].startswith("DB · symptom headache")


async def test_red_flag_moi_lam_hong_trieu_chung_dang_publish_thi_khong_duyet(db_maker, tmp_path):
    await publish_all(tmp_path)
    result = await do_import(tmp_path, adult_only_red_flag_without_question())
    assert sorted(result.created) == [("red_flag", "rf_thunderclap_headache", 2), ("symptom", "headache", 2)]

    # Triệu chứng đang publish (bản 1) vẫn có câu hỏi trỏ tới red flag này.
    with pytest.raises(admin.PublishError) as exc:
        await approve(RF_ADULT, version=2)
    assert any("leads_to_age" in issue for issue in exc.value.issues)
    assert await published(RF_ADULT) == 1

    # Publish triệu chứng bỏ câu hỏi trước thì red flag mới qua.
    await approve(SYMPTOM, version=2)
    await approve(RF_ADULT, version=2)
    assert await published(RF_ADULT) == 2


# --- reject / rollback / retire ------------------------------------------------

async def test_tu_choi_can_ly_do(db_maker, tmp_path):
    await do_import(tmp_path)
    async with db_session() as db:
        with pytest.raises(admin.PublishError, match="lý do"):
            await admin.reject(db, *SYMPTOM, version=1, reviewer=REVIEWER, note=" ")
    async with db_session() as db:
        await admin.reject(db, *SYMPTOM, version=1, reviewer=REVIEWER, note="Thiếu dấu hiệu sốt cao")
    assert await versions(SYMPTOM) == [(1, "rejected")]


async def test_rollback_chi_ve_ban_approved(db_maker, tmp_path):
    await publish_all(tmp_path)
    await do_import(tmp_path, changed_self_care())
    await approve(SYMPTOM, version=2)
    await do_import(tmp_path, changed_self_care("Ngủ sớm"))
    async with db_session() as db:
        with pytest.raises(admin.PublishError, match="approved"):
            await admin.rollback(db, *SYMPTOM, version=3, actor=REVIEWER)
    async with db_session() as db:
        await admin.rollback(db, *SYMPTOM, version=1, actor=REVIEWER)
    assert await published(SYMPTOM) == 1


async def test_khong_go_red_flag_dang_duoc_trieu_chung_dung(db_maker, tmp_path):
    await publish_all(tmp_path)
    async with db_session() as db:
        with pytest.raises(admin.PublishError) as exc:
            await admin.retire(db, *RF_CHILD, actor=REVIEWER)
    assert any("unknown_red_flag" in issue for issue in exc.value.issues)
    async with db_session() as db:
        await admin.retire(db, *SYMPTOM, actor=REVIEWER)
    async with db_session() as db:
        await admin.retire(db, *RF_CHILD, actor=REVIEWER)
    assert await published(SYMPTOM) is None and await published(RF_CHILD) is None


async def test_status_liet_ke_ban_moi_nhat_va_ban_dang_dung(db_maker, tmp_path):
    await publish_all(tmp_path)
    await do_import(tmp_path, changed_self_care())
    async with db_session() as db:
        rows = await admin.status(db)
    assert ("symptom", "headache", 1, 2, "draft") in rows
    assert ("red_flag", "rf_child_lethargy", 1, 1, "approved") in rows
