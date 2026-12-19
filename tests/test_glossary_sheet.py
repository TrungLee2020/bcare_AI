import json

from openpyxl import load_workbook

from app.services import glossary
from app.services.glossary_sheet import COLUMNS, Row, medlineplus_candidates, read_workbook, write_workbook
from scripts import glossary as cli

XML = """<?xml version="1.0" encoding="UTF-8"?>
<health-topics total="4">
 <health-topic title="Stroke" url="https://medlineplus.gov/stroke.html" id="8" language="English">
  <also-called>Brain attack</also-called><also-called>CVA</also-called>
  <full-summary>x</full-summary>
 </health-topic>
 <health-topic title="Gout" url="https://medlineplus.gov/gout.html" id="99" language="English">
  <also-called>Gouty arthritis</also-called><see-reference>Podagra</see-reference>
  <full-summary>x</full-summary>
 </health-topic>
 <health-topic title="Lung Cancer" url="https://medlineplus.gov/lungcancer.html" id="77" language="English">
  <also-called>Lung</also-called>
  <full-summary>x</full-summary>
 </health-topic>
 <health-topic title="Gota" url="https://medlineplus.gov/spanish/gout.html" id="1099" language="Spanish">
  <full-summary>x</full-summary>
 </health-topic>
</health-topics>
"""


def test_ung_vien_medlineplus_bo_cach_viet_da_co_va_trung_tieng_viet(tmp_path):
    path = tmp_path / "mplus.xml"
    path.write_text(XML, encoding="utf-8")
    existing = glossary.load_file()  # đã có stroke, brain attack, CVA
    rows = medlineplus_candidates(path, existing)
    assert [r.term.id for r in rows] == ["mlp_gout", "mlp_lung_cancer"]
    assert rows[0].term.en == ["Gout", "Gouty arthritis", "Podagra"]
    assert rows[0].term.sources == ["medlineplus:99"]
    assert rows[0].term.status == "draft" and rows[0].term.senses[0].vi == ""
    assert rows[0].reference == "https://medlineplus.gov/gout.html"
    assert rows[1].term.en == ["Lung Cancer"]  # "Lung" = "lưng" không dấu: bỏ


def test_khu_hoi_export_import_giu_nguyen_bang(tmp_path, monkeypatch):
    original = json.loads(glossary.GLOSSARY_PATH.read_text(encoding="utf-8"))
    out = tmp_path / "review.xlsx"
    assert cli.main(["export", "--out", str(out)]) == 0
    target = tmp_path / "glossary.json"
    monkeypatch.setattr(glossary, "GLOSSARY_PATH", target)
    assert cli.main(["import", str(out)]) == 0
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["terms"] == original["terms"]


def _sheet(tmp_path, rows: list[list]) -> object:
    path = tmp_path / "x.xlsx"
    write_workbook(path, [])
    wb = load_workbook(path)
    for r in rows:
        wb["terms"].append(r + [""] * (len(COLUMNS) - len(r)))
    wb.save(path)
    return path


def _row(**cells) -> list:
    return [cells.get(c, "") for c in COLUMNS]


def test_import_bao_loi_theo_dong_va_khong_ghi(tmp_path, monkeypatch, capsys):
    path = _sheet(tmp_path, [
        _row(id="ok", en="stroke", vi_1="đột quỵ", domain="disease", sources="curated", status="draft", author="A"),
        _row(id="bad", en="lung", vi_1="phổi", domain="disease", sources="curated", status="approved", author="A"),
        _row(id="later", en="gout", domain="disease", sources="curated"),  # chưa dịch: bỏ qua
    ])
    target = tmp_path / "glossary.json"
    monkeypatch.setattr(glossary, "GLOSSARY_PATH", target)
    assert cli.main(["import", str(path)]) == 1
    out = capsys.readouterr().out
    assert "terms!3" in out and "âm tiết tiếng Việt" in out and "reviewer" in out
    assert "bỏ qua 1 dòng chưa dịch" in out
    assert not target.exists()


def test_doc_nhieu_nghia_va_danh_sach(tmp_path):
    path = _sheet(tmp_path, [
        _row(id="discharge", en="discharge; Discharges", vi_1="dịch tiết", when_1="vùng kín",
             vi_2="xuất viện", when_2="rời bệnh viện", **{"not": "xả; thải"}, domain="symptom",
             sources="curated", status="draft", author="A"),
    ])
    result = read_workbook(path)
    assert result.errors == []
    g = glossary.parse({"version": "t", **result.data})
    t = g.terms[0]
    assert t.en == ["discharge", "Discharges"] and t.not_ == ["xả", "thải"]
    assert [(s.vi, s.when) for s in t.senses] == [("dịch tiết", "vùng kín"), ("xuất viện", "rời bệnh viện")]


def test_ghi_cot_tham_khao(tmp_path):
    term = glossary.load_file().terms[0]
    path = write_workbook(tmp_path / "r.xlsx", [Row(term, "https://example.org")])
    ws = load_workbook(path)["terms"]
    header = [c.value for c in ws[1]]
    assert header == list(COLUMNS)
    assert ws.cell(row=2, column=COLUMNS.index("tham_khao") + 1).value == "https://example.org"
