"""Validator kho kiến thức triệu chứng (spec 2026-11-26, mục 5 và 7).

Mỗi quy tắc: một case sai ra đúng mã lỗi. Bộ mẫu `kset()` hợp lệ là case đúng
chung; mỗi test sửa đúng một chỗ trên bộ mẫu."""

from app.services.knowledge.validate import Issue, KnowledgeSet, validate


def kset() -> KnowledgeSet:
    return KnowledgeSet(
        symptoms={
            "headache": {
                "triage": {
                    "red_flags": ["rf_thunderclap_headache"],
                    "escalations": [
                        {"id": "esc_progressive", "text": "Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng",
                         "urgency": "same_day"},
                    ],
                    "default_urgency": "self_care",
                },
                "questions": [
                    {
                        "id": "q_onset",
                        "ask": "Cơn đau đến đột ngột hay tăng dần?",
                        "options": [
                            {"label": "Đột ngột, dữ dội", "leads_to": "rf_thunderclap_headache"},
                            {"label": "Tăng dần vài ngày", "leads_to": "esc_progressive"},
                            {"label": "Âm ỉ, thỉnh thoảng", "leads_to": None},
                        ],
                    }
                ],
                "self_care": ["Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng"],
                "see_doctor_if": ["Không đỡ sau 3 ngày tự chăm sóc"],
                "age_overrides": {
                    "child": {"red_flags_add": ["rf_child_lethargy"], "escalations_add": [],
                              "default_urgency": "soon"},
                },
                "sources": ["nhs_headaches"],
            }
        },
        red_flags={
            "rf_thunderclap_headache": {
                "text": "Đau đầu đột ngột, dữ dội nhất từ trước tới giờ",
                "urgency": "emergency",
                "emergency_kind": "stroke",
                "age_groups": ["adult", "child"],
                "keywords_unaccented": ["dau dau du doi dot ngot", "dau nhu bua bo"],
                "test_phrases": ["Tự nhiên đau đầu như búa bổ, chưa bao giờ đau vậy"],
                "sources": ["nhs_headaches"],
            },
            "rf_child_lethargy": {
                "text": "Trẻ li bì, khó đánh thức",
                "urgency": "emergency",
                "emergency_kind": None,
                "age_groups": ["child"],
                "keywords_unaccented": ["li bi", "kho danh thuc"],
                "test_phrases": ["bé nhà mình li bì cả buổi"],
                "sources": ["nhs_headaches"],
            },
        },
        sources={
            "nhs_headaches": {
                "title": "Headaches – NHS",
                "url": "https://www.nhs.uk/conditions/headaches/",
                "license": "OGL-3.0",
                "use": "reference",
                "accessed_at": "2026-11-20",
            }
        },
    )


def codes(ks: KnowledgeSet) -> set[str]:
    return {issue.code for issue in validate(ks)}


def headache(ks: KnowledgeSet) -> dict:
    return ks.symptoms["headache"]


def test_bo_mau_hop_le_khong_co_loi():
    assert validate(kset()) == []


# --- key và id ---------------------------------------------------------------

def test_key_trieu_chung_ngoai_danh_muc():
    ks = kset()
    ks.symptoms["dau_bung_tren"] = ks.symptoms.pop("headache")
    assert codes(ks) == {"unknown_symptom"}


def test_id_red_flag_sai_dang():
    ks = kset()
    ks.red_flags["RF-1"] = ks.red_flags.pop("rf_child_lethargy")
    headache(ks)["age_overrides"]["child"]["red_flags_add"] = ["RF-1"]
    assert codes(ks) == {"bad_red_flag_id"}


def test_trung_id_escalation_tinh_ca_age_overrides():
    ks = kset()
    headache(ks)["age_overrides"]["child"]["escalations_add"] = [
        {"id": "esc_progressive", "text": "Trẻ đau đầu tăng dần", "urgency": "same_day"},
    ]
    assert codes(ks) == {"duplicate_id"}


def test_trung_id_cau_hoi():
    ks = kset()
    q = headache(ks)["questions"][0]
    headache(ks)["questions"].append({**q, "ask": "Hỏi lại?"})
    assert codes(ks) == {"duplicate_id"}


def test_trung_red_flag_trong_danh_sach():
    ks = kset()
    headache(ks)["triage"]["red_flags"].append("rf_thunderclap_headache")
    assert codes(ks) == {"duplicate_id"}


# --- schema --------------------------------------------------------------------

def test_schema_sai_bao_loi_kem_duong_dan():
    ks = kset()
    headache(ks)["triage"]["escalations"][0]["urgency"] = "emergency"
    issues = validate(ks)
    assert [i.code for i in issues] == ["schema"]
    assert issues[0].path == "triage.escalations.0.urgency"


def test_muc_khan_mac_dinh_khong_duoc_la_cap_cuu():
    ks = kset()
    headache(ks)["triage"]["default_urgency"] = "emergency"
    assert codes(ks) == {"schema"}


def test_truong_la_bi_chan():
    ks = kset()
    headache(ks)["diagnosis"] = ["Đau nửa đầu"]
    assert codes(ks) == {"schema"}


def test_age_overrides_chi_nhan_child():
    ks = kset()
    headache(ks)["age_overrides"]["adult"] = {"red_flags_add": [], "escalations_add": []}
    assert codes(ks) == {"schema"}


def test_toi_da_3_cau_hoi():
    ks = kset()
    q = headache(ks)["questions"][0]
    headache(ks)["questions"] = [{**q, "id": f"q_{i}"} for i in range(4)]
    assert codes(ks) == {"schema"}


def test_gioi_han_do_dai_chu():
    ks = kset()
    headache(ks)["self_care"] = ["a" * 201]
    assert codes(ks) == {"schema"}


def test_red_flag_chi_la_emergency_hoac_same_day():
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["urgency"] = "soon"
    assert codes(ks) == {"schema"}


def test_emergency_kind_ngoai_4_kind_cua_app():
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["emergency_kind"] = "anaphylaxis"
    assert codes(ks) == {"schema"}


def test_moi_item_can_it_nhat_mot_nguon():
    ks = kset()
    headache(ks)["sources"] = []
    assert codes(ks) == {"schema"}


# --- tham chiếu ----------------------------------------------------------------

def test_trieu_chung_tro_toi_red_flag_khong_co():
    ks = kset()
    headache(ks)["triage"]["red_flags"].append("rf_khong_co")
    assert codes(ks) == {"unknown_red_flag"}


def test_leads_to_khong_ton_tai():
    ks = kset()
    headache(ks)["questions"][0]["options"][2]["leads_to"] = "esc_khong_co"
    assert codes(ks) == {"dangling_leads_to"}


def test_leads_to_khong_tro_vao_phan_rieng_cua_tre():
    """Câu hỏi dùng chung cho mọi nhóm tuổi: chỉ được trỏ vào phần chung."""
    ks = kset()
    headache(ks)["questions"][0]["options"][2]["leads_to"] = "rf_child_lethargy"
    assert codes(ks) == {"dangling_leads_to"}


def test_leads_to_red_flag_phai_ap_dung_moi_nhom_tuoi():
    ks = kset()
    ks.red_flags["rf_thunderclap_headache"]["age_groups"] = ["adult"]
    assert codes(ks) == {"leads_to_age"}


def test_red_flag_them_cho_tre_phai_ap_dung_cho_tre():
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["age_groups"] = ["adult"]
    assert codes(ks) == {"child_red_flag_age"}


def test_nguon_khong_ton_tai():
    ks = kset()
    headache(ks)["sources"].append("medlineplus_headache")
    ks.red_flags["rf_child_lethargy"]["sources"] = ["nhi_dong_1"]
    issues = validate(ks)
    assert {(i.code, i.kind, i.key) for i in issues} == {
        ("unknown_source", "symptom", "headache"),
        ("unknown_source", "red_flag", "rf_child_lethargy"),
    }


# --- red flag: kind, từ khoá, câu thử ---------------------------------------------

def test_emergency_kind_chi_di_voi_muc_cap_cuu():
    ks = kset()
    ks.red_flags["rf_child_lethargy"].update(urgency="same_day", emergency_kind="stroke")
    assert codes(ks) == {"kind_without_emergency"}


def test_cau_thu_phai_chua_tu_khoa_cua_chinh_red_flag():
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["test_phrases"].append("bé sốt cao")
    assert codes(ks) == {"phrase_without_keyword"}


def test_tu_khoa_chi_khop_tron_tu():
    """'li bi' không được khớp giữa chữ 'thali bia'."""
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["test_phrases"] = ["thali bia"]
    assert codes(ks) == {"phrase_without_keyword"}


def test_tu_khoa_phai_viet_khong_dau():
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["keywords_unaccented"] = ["li bì", "kho danh thuc"]
    assert codes(ks) == {"keyword_not_unaccented"}


# --- nguồn và license --------------------------------------------------------------

def test_license_ngoai_danh_sach():
    ks = kset()
    ks.sources["nhs_headaches"]["license"] = "OGL"
    assert codes(ks) == {"unknown_license"}


def test_adapted_chi_voi_license_cho_thuong_mai_va_phai_sinh():
    for license in ("CC-BY-NC-ND-4.0", "CC-BY-NC-4.0", "CC-BY-ND-4.0", "proprietary"):
        ks = kset()
        ks.sources["nhs_headaches"].update(license=license, use="adapted")
        assert codes(ks) == {"license_not_adaptable"}, license
    ks = kset()
    ks.sources["nhs_headaches"]["use"] = "adapted"
    assert validate(ks) == []


def test_license_nc_nd_van_dung_de_tham_khao():
    ks = kset()
    ks.sources["nhs_headaches"]["license"] = "CC-BY-NC-ND-4.0"
    assert validate(ks) == []


def test_tai_lieu_bo_y_te_chua_duoc_adapted_khi_phap_che_chua_xac_nhan():
    ks = kset()
    ks.sources["nhs_headaches"].update(license="vn-legal-doc", use="adapted")
    assert codes(ks) == {"license_not_adaptable"}


def test_url_nguon_phai_la_http():
    ks = kset()
    ks.sources["nhs_headaches"]["url"] = "nhs.uk/conditions/headaches"
    assert codes(ks) == {"schema"}


# --- chữ hiển thị --------------------------------------------------------------

def test_lieu_thuoc_bi_chan():
    for text in ("Uống paracetamol 500mg mỗi 6 giờ", "Uống 2 viên trước khi ngủ", "Ngậm 1 gói, 3 lần/ngày"):
        ks = kset()
        headache(ks)["self_care"] = [text]
        assert codes(ks) == {"dose_in_text"}, text
    ks = kset()
    headache(ks)["see_doctor_if"] = ["Đã uống 1 g thuốc hạ sốt mà không đỡ"]
    assert codes(ks) == {"dose_in_text"}


def test_so_ngay_va_nhiet_do_khong_phai_lieu_thuoc():
    ks = kset()
    headache(ks)["see_doctor_if"] = ["Sốt trên 39 độ hoặc kéo dài quá 3 ngày"]
    assert validate(ks) == []


def test_markdown_bi_chan():
    for text in ("**Nghỉ ngơi** đủ", "- Nghỉ ngơi", "Xem [NHS](https://nhs.uk)", "# Nghỉ"):
        ks = kset()
        headache(ks)["self_care"] = [text]
        assert codes(ks) == {"markdown"}, text
    ks = kset()
    ks.red_flags["rf_child_lethargy"]["text"] = "Trẻ *li bì*"
    assert codes(ks) == {"markdown"}


# --- đầu ra ----------------------------------------------------------------

def test_bao_het_loi_khong_dung_o_loi_dau():
    ks = kset()
    headache(ks)["triage"]["red_flags"].append("rf_khong_co")
    ks.sources["nhs_headaches"]["license"] = "OGL"
    assert codes(ks) == {"unknown_red_flag", "unknown_license"}


def test_issue_in_ra_du_de_tim_cho_sua():
    issue = Issue(kind="symptom", key="headache", path="triage.red_flags", code="unknown_red_flag",
                  message="red flag 'rf_khong_co' không có trong kho")
    assert str(issue) == "symptom headache · triage.red_flags · unknown_red_flag: red flag 'rf_khong_co' không có trong kho"
