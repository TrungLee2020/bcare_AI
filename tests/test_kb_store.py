"""Loader kho kiến thức: nạp bản đang publish vào bộ nhớ (spec mục 8)."""

import pytest
from sqlalchemy import update

from app import metrics
from app.config import settings
from app.db.models import KbItem, KbItemVersion
from app.db.session import db_session
from app.services.knowledge import admin, store
from app.services.knowledge.sheet import read_workbook
from tests.kb_workbook import sample_rows, write_workbook

REVIEWER = "BS. Bình"


@pytest.fixture(autouse=True)
def kb_settings():
    before = (settings.kb_enabled, settings.kb_refresh_seconds)
    settings.kb_enabled, settings.kb_refresh_seconds = True, 3600
    store.reset()
    yield
    settings.kb_enabled, settings.kb_refresh_seconds = before
    store.reset()


async def import_rows(tmp_path, rows, name="kb.xlsx"):
    async with db_session() as db:
        result = await admin.import_workbook(db, read_workbook(write_workbook(tmp_path / name, rows)), actor="Trung")
    assert result.errors == []
    return result


async def approve(kind, key, version=1):
    async with db_session() as db:
        await admin.approve(db, kind, key, version=version, reviewer=REVIEWER)


async def publish_sample(tmp_path):
    await import_rows(tmp_path, sample_rows())
    await approve("red_flag", "rf_thunderclap_headache")
    await approve("red_flag", "rf_child_lethargy")
    await approve("symptom", "headache")


def ids(items) -> list[str]:
    return [i.id for i in items]


async def test_tat_co_thi_khong_doc_db(monkeypatch):
    settings.kb_enabled = False

    async def boom(_db):
        raise AssertionError("không được đọc DB khi KB_ENABLED=false")

    monkeypatch.setattr(store, "_read", boom)
    assert await store.get_symptom("headache", "adult") is None
    assert (await store.get()).version == ""


async def test_nguoi_lon_chi_thay_phan_chung(db_maker, tmp_path):
    await publish_sample(tmp_path)
    s = await store.get_symptom("headache", "adult")
    assert s.name == "Đau đầu" and s.age_group == "adult"
    assert ids(s.red_flags) == ["rf_thunderclap_headache"]
    assert s.red_flags[0].emergency_kind == "stroke"
    assert s.red_flags[0].keywords_unaccented == ("dau dau du doi dot ngot", "dau nhu bua bo")
    assert ids(s.escalations) == ["esc_progressive"]
    assert s.default_urgency == "self_care"
    assert [q.id for q in s.questions] == ["q_onset"]
    assert s.self_care == ("Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng", "Uống đủ nước, ngủ đủ giấc")
    assert [(src.id, src.url) for src in s.sources] == [("nhs_headaches", "https://www.nhs.uk/conditions/headaches/")]


async def test_tre_em_gop_them_phan_rieng(db_maker, tmp_path):
    await publish_sample(tmp_path)
    s = await store.get_symptom("headache", "child")
    assert ids(s.red_flags) == ["rf_thunderclap_headache", "rf_child_lethargy"]
    assert s.default_urgency == "soon"


async def test_red_flag_chi_ap_dung_dung_nhom_tuoi(db_maker, tmp_path):
    """Red flag chỉ cho người lớn nằm ở phần chung thì trẻ em không thấy."""
    rows = sample_rows()
    rows["red_flags"].append((
        "rf_chest_radiating", "Đau ngực lan ra tay trái, vã mồ hôi", "emergency", "chest_pain", "adult",
        "dau nguc lan", "đau ngực lan ra tay trái", "nhs_headaches", "BS. An",
    ))
    rows["symptom_links"].append(("headache", "red_flag", "all", "rf_chest_radiating", None, None))
    await import_rows(tmp_path, rows)
    for key in ("rf_thunderclap_headache", "rf_child_lethargy", "rf_chest_radiating"):
        await approve("red_flag", key)
    await approve("symptom", "headache")
    assert "rf_chest_radiating" in ids((await store.get_symptom("headache", "adult")).red_flags)
    assert "rf_chest_radiating" not in ids((await store.get_symptom("headache", "child")).red_flags)


async def test_snapshot_giu_moi_red_flag_dang_publish(db_maker, tmp_path):
    """Chat dò red flag trên toàn kho, không chỉ trong triệu chứng đã nhận ra."""
    await publish_sample(tmp_path)
    red_flags = (await store.get()).red_flags
    assert sorted(red_flags) == ["rf_child_lethargy", "rf_thunderclap_headache"]
    assert red_flags["rf_child_lethargy"].urgency == "emergency"


async def test_ban_nhap_chua_duoc_dung(db_maker, tmp_path):
    await import_rows(tmp_path, sample_rows())
    assert await store.get_symptom("headache", "adult") is None
    assert await store.get_symptom("cough", "adult") is None


async def test_lam_moi_theo_chu_ky(db_maker, tmp_path):
    await publish_sample(tmp_path)
    assert (await store.get_symptom("headache", "adult")).self_care[0] == "Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng"
    version_before = (await store.get()).version

    rows = sample_rows()
    rows["symptoms"][0] = rows["symptoms"][0][:3] + ("Chườm mát trán",) + rows["symptoms"][0][4:]
    await import_rows(tmp_path, rows)
    await approve("symptom", "headache", version=2)

    # Chưa hết chu kỳ: vẫn bản cũ, không đọc lại DB.
    assert (await store.get_symptom("headache", "adult")).self_care == ("Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng",
                                                                       "Uống đủ nước, ngủ đủ giấc")
    settings.kb_refresh_seconds = 0
    assert (await store.get_symptom("headache", "adult")).self_care == ("Chườm mát trán",)
    assert (await store.get()).version != version_before


async def test_doc_db_loi_thi_giu_ban_cu(db_maker, tmp_path, monkeypatch):
    await publish_sample(tmp_path)
    assert await store.get_symptom("headache", "adult") is not None

    async def broken(_db):
        raise ConnectionError("db down")

    monkeypatch.setattr(store, "_read", broken)
    settings.kb_refresh_seconds = 0
    metrics.reset()
    assert await store.get_symptom("headache", "adult") is not None
    assert metrics.snapshot()["kb_refresh_failed"] == 1


async def test_lan_dau_doc_loi_thi_kho_rong_khong_nem_loi(db_maker, monkeypatch):
    async def broken(_db):
        raise ConnectionError("db down")

    monkeypatch.setattr(store, "_read", broken)
    assert await store.get_symptom("headache", "adult") is None


async def test_item_hong_bi_bo_rieng_va_keo_theo_trieu_chung_dung_no(db_maker, tmp_path):
    """Bản đang publish có thể hỏng khi code / danh mục đổi sau khi duyệt."""
    await publish_sample(tmp_path)
    async with db_session() as db:
        await db.execute(
            update(KbItemVersion)
            .where(KbItemVersion.kind == "red_flag", KbItemVersion.key == "rf_child_lethargy")
            .values(content={"text": "hỏng"})
        )
    metrics.reset()
    assert await store.get_symptom("headache", "adult") is None
    snap = metrics.snapshot()
    assert snap["kb_item_skipped"] == 2


async def test_bo_qua_trieu_chung_khong_con_trong_danh_muc(db_maker, tmp_path):
    """Key bị bỏ khỏi symptom_tags / extra_symptoms sau khi đã publish."""
    await publish_sample(tmp_path)
    async with db_session() as db:
        published = await db.get(KbItemVersion, ("symptom", "headache", 1))
        db.add(KbItem(kind="symptom", key="dau_bung_tren", published_version=1))
        await db.flush()
        db.add(KbItemVersion(
            kind="symptom", key="dau_bung_tren", version=1, content=published.content,
            content_hash=published.content_hash, status="approved", author="BS. An", reviewer=REVIEWER,
            reviewed_at=published.reviewed_at, origin="test",
        ))
    metrics.reset()
    snapshot = await store.get()
    assert snapshot.symptom("dau_bung_tren", "adult") is None
    assert snapshot.symptom("headache", "adult") is not None
    assert metrics.snapshot()["kb_item_skipped"] == 1
