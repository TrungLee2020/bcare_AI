"""Đọc file Google Sheet (.xlsx) của bác sĩ thành nội dung kho (spec mục 6)."""

from openpyxl import load_workbook

from app.services.knowledge.sheet import COLUMNS, read_workbook, write_template
from app.services.knowledge.validate import validate
from tests.kb_workbook import AUTHOR, sample_rows, write_workbook

EXPECTED_HEADACHE = {
    "triage": {
        "red_flags": ["rf_thunderclap_headache"],
        "escalations": [
            {"id": "esc_progressive", "text": "Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng", "urgency": "same_day"},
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
    "self_care": ["Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng", "Uống đủ nước, ngủ đủ giấc"],
    "see_doctor_if": ["Không đỡ sau 3 ngày tự chăm sóc"],
    "age_overrides": {"child": {"red_flags_add": ["rf_child_lethargy"], "escalations_add": [], "default_urgency": "soon"}},
    "sources": ["nhs_headaches"],
}


def read(tmp_path, rows=None, headers=None):
    return read_workbook(write_workbook(tmp_path / "kb.xlsx", rows or sample_rows(), headers))


def test_doc_file_mau_ra_dung_noi_dung(tmp_path):
    parsed = read(tmp_path)
    assert parsed.errors == []
    ks = parsed.knowledge
    assert ks.symptoms == {"headache": EXPECTED_HEADACHE}
    assert ks.red_flags["rf_thunderclap_headache"] == {
        "text": "Đau đầu đột ngột, dữ dội nhất từ trước tới giờ",
        "urgency": "emergency",
        "emergency_kind": "stroke",
        "age_groups": ["adult", "child"],
        "keywords_unaccented": ["dau dau du doi dot ngot", "dau nhu bua bo"],
        "test_phrases": ["Tự nhiên đau đầu như búa bổ, chưa bao giờ đau vậy"],
        "sources": ["nhs_headaches"],
    }
    assert ks.red_flags["rf_child_lethargy"]["emergency_kind"] is None
    assert ks.red_flags["rf_child_lethargy"]["age_groups"] == ["child"]
    assert ks.sources["nhs_headaches"]["accessed_at"] == "2026-11-20"
    assert validate(ks) == []


def test_ghi_nhan_nguoi_soan_va_noi_nhap(tmp_path):
    parsed = read(tmp_path)
    item = parsed.items[("symptom", "headache")]
    assert item.author == AUTHOR
    assert item.origin == "kb.xlsx · symptoms!2"
    assert parsed.items[("red_flag", "rf_child_lethargy")].origin == "kb.xlsx · red_flags!3"


def test_danh_sach_tach_bang_cham_phay_hoac_xuong_dong(tmp_path):
    rows = sample_rows()
    rows["symptoms"][0] = ("headache", "self_care", None, "Nghỉ ngơi;  Uống đủ nước \n\n Ngủ đủ giấc ;",
                           None, "nhs_headaches", AUTHOR)
    parsed = read(tmp_path, rows)
    assert parsed.knowledge.symptoms["headache"]["self_care"] == ["Nghỉ ngơi", "Uống đủ nước", "Ngủ đủ giấc"]


def test_khong_co_override_cho_tre_thi_khong_tao_age_overrides(tmp_path):
    rows = sample_rows()
    rows["symptoms"][0] = rows["symptoms"][0][:2] + (None,) + rows["symptoms"][0][3:]
    rows["symptom_links"] = [r for r in rows["symptom_links"] if r[2] != "child"]
    parsed = read(tmp_path, rows)
    assert parsed.knowledge.symptoms["headache"]["age_overrides"] == {}


def test_cot_them_va_dong_trong_bi_bo_qua(tmp_path):
    rows = sample_rows()
    headers = {"sources": COLUMNS["sources"] + ("ghi_chu",)}
    rows["sources"] = [rows["sources"][0] + ("nguồn chính",), (None,) * 7]
    parsed = read(tmp_path, rows, headers)
    assert parsed.errors == []
    assert list(parsed.knowledge.sources) == ["nhs_headaches"]


def test_thieu_tab_bao_loi(tmp_path):
    rows = sample_rows()
    del rows["questions"]
    assert [str(e) for e in read(tmp_path, rows).errors] == ["questions: thiếu tab"]


def test_thieu_cot_bao_loi(tmp_path):
    headers = {"red_flags": tuple(c for c in COLUMNS["red_flags"] if c != "author")}
    rows = sample_rows()
    rows["red_flags"] = [r[:-1] for r in rows["red_flags"]]
    assert [str(e) for e in read(tmp_path, rows, headers).errors] == ["red_flags: thiếu cột author"]


def test_link_toi_trieu_chung_khong_co_trong_tab_symptoms(tmp_path):
    rows = sample_rows()
    rows["symptom_links"].append(("cough", "red_flag", "all", "rf_thunderclap_headache", None, None))
    errors = [str(e) for e in read(tmp_path, rows).errors]
    assert errors == ["symptom_links!5: triệu chứng 'cough' không có trong tab symptoms"]


def test_gia_tri_ngoai_dropdown_bao_dung_dong(tmp_path):
    rows = sample_rows()
    rows["symptom_links"][2] = ("headache", "red_flag", "tre_em", "rf_child_lethargy", None, None)
    rows["red_flags"][1] = rows["red_flags"][1][:4] + ("nguoi_lon",) + rows["red_flags"][1][5:]
    errors = {str(e) for e in read(tmp_path, rows).errors}
    assert errors == {
        "symptom_links!4: age_group phải là một trong: all, child",
        "red_flags!3: age_groups phải là một trong: all, adult, child",
    }


def test_trung_key_va_thieu_nguoi_soan(tmp_path):
    rows = sample_rows()
    rows["red_flags"].append(rows["red_flags"][0])
    rows["symptoms"][0] = rows["symptoms"][0][:-1] + (None,)
    errors = {str(e) for e in read(tmp_path, rows).errors}
    assert errors == {
        "red_flags!4: id 'rf_thunderclap_headache' bị trùng (đã có ở dòng 2)",
        "symptoms!2: thiếu author",
    }


def test_cau_hoi_ghi_ask_khac_nhau_o_hai_dong(tmp_path):
    rows = sample_rows()
    rows["questions"][1] = ("headache", "q_onset", "Đau từ bao giờ?", "Tăng dần vài ngày", "esc_progressive")
    errors = [str(e) for e in read(tmp_path, rows).errors]
    assert errors == ["questions!3: câu hỏi 'q_onset' đã ghi ask khác ở dòng 2"]


def located(parsed) -> set[tuple[str, str]]:
    return {(issue.code, parsed.locate(issue)) for issue in validate(parsed.knowledge)}


def test_loi_validate_tro_ve_dung_dong_trong_sheet(tmp_path):
    rows = sample_rows()
    rows["symptom_links"][1] = rows["symptom_links"][1][:5] + ("emergency",)
    assert located(read(tmp_path, rows)) == {("schema", "symptom_links!3")}

    rows = sample_rows()
    rows["questions"][2] = rows["questions"][2][:4] + ("esc_khong_co",)
    assert located(read(tmp_path, rows)) == {("dangling_leads_to", "questions!4")}

    rows = sample_rows()
    rows["sources"][0] = rows["sources"][0][:3] + ("OGL",) + rows["sources"][0][4:]
    assert located(read(tmp_path, rows)) == {("unknown_license", "sources!2")}


def test_loi_cap_item_tro_ve_dong_cua_item(tmp_path):
    rows = sample_rows()
    rows["symptoms"][0] = ("dau_bung_tren",) + rows["symptoms"][0][1:]
    rows["symptom_links"] = [("dau_bung_tren",) + r[1:] for r in rows["symptom_links"]]
    rows["questions"] = [("dau_bung_tren",) + r[1:] for r in rows["questions"]]
    parsed = read(tmp_path, rows)
    [issue] = validate(parsed.knowledge)
    assert (issue.code, parsed.locate(issue)) == ("unknown_symptom", "symptoms!2")


def test_file_mau_doc_lai_khong_loi_va_co_dropdown(tmp_path):
    path = write_template(tmp_path / "mau.xlsx")
    parsed = read_workbook(path)
    assert parsed.errors == []
    assert parsed.knowledge.symptoms == {} and parsed.knowledge.red_flags == {}

    wb = load_workbook(path)
    assert {"huong_dan", "danh_muc", *COLUMNS} <= set(wb.sheetnames)
    ranges = {str(dv.sqref): dv.formula1 for dv in wb["symptoms"].data_validations.dataValidation}
    assert ranges["A2:A500"] == "danh_muc!$A$2:$A$61"
    keys = [c.value for c in wb["danh_muc"]["A"][1:] if c.value]
    assert len(keys) == 60 and "headache" in keys and "toothache" in keys
