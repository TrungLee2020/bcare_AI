"""Kho kiến thức trong chat: nhận triệu chứng, dò red flag, dựng khối kiến thức
(spec 2026-11-26-kb-chat-integration-design.md, mục 3 và 4)."""

import pytest

from app import metrics
from app.config import settings
from app.services.knowledge import chat, store
from tests.kb_samples import kset, snapshot

HEADACHE_BLOCK = """Kiến thức về triệu chứng do bác sĩ của bCare soạn và duyệt.

[Đau đầu]
Cần đi cấp cứu ngay (gọi 115) nếu có:
- Đau đầu đột ngột, dữ dội nhất từ trước tới giờ
Cần đi khám trong hôm nay nếu có:
- Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng
Đã hỏi rõ và không có các dấu hiệu trên: thường có thể tự theo dõi tại nhà.
Hỏi thêm nếu người dùng chưa nói rõ:
- Cơn đau đến đột ngột hay tăng dần? (Đột ngột, dữ dội → cấp cứu; Tăng dần vài ngày → khám trong hôm nay)
Tự chăm sóc:
- Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng
Nên đi khám nếu:
- Không đỡ sau 3 ngày tự chăm sóc
Riêng trẻ em (16 tuổi trở xuống):
- Thêm dấu hiệu cần đi cấp cứu ngay: Trẻ li bì, khó đánh thức
- Không có dấu hiệu nguy hiểm: nên đi khám trong vài ngày tới."""


def with_cough(ks=None):
    ks = ks or kset()
    ks.symptoms["cough"] = {
        "triage": {
            "red_flags": [],
            "escalations": [{"id": "esc_blood", "text": "Ho ra máu", "urgency": "same_day"}],
            "default_urgency": "self_care",
        },
        "questions": [],
        "self_care": ["Uống nước ấm"],
        "see_doctor_if": ["Ho kéo dài hơn 3 tuần"],
        "age_overrides": {},
        "sources": ["nhs_headaches"],
    }
    return ks


def build(question, history=(), ks=None, max_symptoms=3, max_chars=3000):
    return chat.build(snapshot(ks or with_cough()), question, list(history),
                      max_symptoms=max_symptoms, max_chars=max_chars)


# --- nhận triệu chứng ------------------------------------------------------------

def test_nhan_trieu_chung_trong_cau_dang_hoi():
    assert build("Tôi bị đau đầu mấy hôm nay").symptoms == ("headache",)


def test_bo_sung_tu_cau_hoi_truoc():
    ctx = build("Vậy có cần đi khám không?", ["Tôi đau đầu 3 hôm nay"])
    assert ctx.symptoms == ("headache",)


def test_cau_dang_hoi_truoc_lich_su_va_bo_trung():
    ctx = build("Giờ thì ho nhiều", ["Hôm qua đau đầu", "Tôi bị ho"])
    assert ctx.symptoms == ("cough", "headache")


def test_chi_lay_2_cau_hoi_gan_nhat():
    assert build("Vậy sao?", ["Ừ", "Cảm ơn", "Tôi đau đầu"]) is None


def test_toi_da_so_trieu_chung():
    ctx = build("Tôi bị ho và đau đầu", max_symptoms=1)
    assert ctx.symptoms == ("cough",)


def test_trieu_chung_chua_co_trong_kho_bi_bo():
    assert build("Tôi bị sốt cao") is None


def test_phu_dinh_khong_tinh():
    assert build("Không đau đầu nhưng ho nhiều").symptoms == ("cough",)


# --- red flag ---------------------------------------------------------------------

def test_khop_red_flag_tron_tu():
    ctx = build("Tự nhiên đau đầu như búa bổ")
    assert [rf.id for rf in ctx.red_flags] == ["rf_thunderclap_headache"]
    assert ctx.emergency and not ctx.same_day


def test_red_flag_khong_khop_giua_chu():
    assert build("Tôi đọc truyện thali bia") is None


def test_red_flag_khong_can_goi_ten_trieu_chung():
    ctx = build("Bé nhà mình li bì cả buổi")
    assert ctx.symptoms == () and ctx.text == ""
    assert [rf.id for rf in ctx.red_flags] == ["rf_child_lethargy"]


def test_red_flag_chi_do_tren_cau_dang_hoi():
    ctx = build("Vậy có sao không?", ["Đau đầu như búa bổ"])
    assert ctx.symptoms == ("headache",) and ctx.red_flags == ()


def test_red_flag_kham_trong_ngay():
    ks = kset()
    ks.red_flags["rf_stiff_neck"] = {
        "text": "Cứng cổ kèm sốt", "urgency": "same_day", "emergency_kind": None, "age_groups": ["adult", "child"],
        "keywords_unaccented": ["cung co"], "test_phrases": ["bị cứng cổ"], "sources": ["nhs_headaches"],
    }
    ctx = build("Bị cứng cổ từ sáng", ks=ks)
    assert ctx.same_day and not ctx.emergency


# --- khối kiến thức -----------------------------------------------------------------

def test_khoi_kien_thuc_dung_noi_dung_va_thu_tu():
    assert build("Đau đầu quá").text == HEADACHE_BLOCK


def test_red_flag_rieng_nguoi_lon_co_nhan():
    ks = kset()
    ks.red_flags["rf_chest"] = {
        "text": "Đau ngực lan ra tay trái", "urgency": "emergency", "emergency_kind": "chest_pain",
        "age_groups": ["adult"], "keywords_unaccented": ["dau nguc lan"], "test_phrases": ["đau ngực lan ra tay"],
        "sources": ["nhs_headaches"],
    }
    ks.symptoms["headache"]["triage"]["red_flags"].append("rf_chest")
    text = build("Đau đầu quá", ks=ks).text
    assert text.endswith("Riêng người lớn:\n- Thêm dấu hiệu cần đi cấp cứu ngay: Đau ngực lan ra tay trái")
    assert "- Đau ngực lan ra tay trái\n" not in text


def test_khong_co_phan_tre_em_khi_khong_khac_nguoi_lon():
    text = build("Tôi bị ho").text
    assert "Riêng trẻ em" not in text and "Hỏi thêm" not in text
    assert "[Ho]\nCần đi khám trong hôm nay nếu có:\n- Ho ra máu\n" in text


def test_vuot_tran_bo_trieu_chung_tu_cuoi_khong_cat_giua():
    full = build("Ho và đau đầu").text
    ctx = build("Ho và đau đầu", max_chars=len(full) - 1)
    assert ctx.symptoms == ("cough",) and ctx.truncated
    assert "[Đau đầu]" not in ctx.text and ctx.text.endswith("- Ho kéo dài hơn 3 tuần")


def test_meta_ghi_ban_kho_trieu_chung_va_red_flag():
    ctx = build("Đau đầu như búa bổ")
    assert ctx.meta == {"version": "7", "symptoms": ["headache"], "red_flags": ["rf_thunderclap_headache"]}


# --- lấy từ loader ----------------------------------------------------------------------

@pytest.fixture
def chat_settings():
    keys = ("kb_enabled", "kb_chat_enabled", "kb_chat_max_symptoms", "kb_chat_max_chars")
    before = {k: getattr(settings, k) for k in keys}
    settings.kb_enabled, settings.kb_chat_enabled = True, True
    yield
    for k, v in before.items():
        setattr(settings, k, v)


async def test_tat_co_chat_thi_khong_doc_kho(chat_settings, monkeypatch):
    settings.kb_chat_enabled = False

    async def boom():
        raise AssertionError("không được đọc kho khi KB_CHAT_ENABLED=false")

    monkeypatch.setattr(store, "get", boom)
    assert await chat.for_question("Đau đầu quá", []) is None


async def test_lay_snapshot_tu_loader(chat_settings, monkeypatch):
    snap = snapshot(with_cough())

    async def fake_get():
        return snap

    monkeypatch.setattr(store, "get", fake_get)
    assert (await chat.for_question("Đau đầu quá", [])).symptoms == ("headache",)


async def test_loi_khi_dung_khoi_thi_bo_qua(chat_settings, monkeypatch):
    async def fake_get():
        return snapshot(with_cough())

    def broken(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(store, "get", fake_get)
    monkeypatch.setattr(chat, "build", broken)
    metrics.reset()
    assert await chat.for_question("Đau đầu quá", []) is None
    assert metrics.snapshot()["kb_chat_failed"] == 1
