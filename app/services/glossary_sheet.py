"""File Excel để duyệt bảng thuật ngữ, và ứng viên từ MedlinePlus
(docs/superpowers/specs/2026-12-19-glossary-design.md, mục 4).

Ghi: tab `terms` (mỗi dòng một mục, các ô danh sách cách nhau bằng `;`) và tab
`huong_dan`. Đọc: tab `terms` → `Glossary` (chưa validate) kèm số dòng gốc để
báo lỗi đúng chỗ người duyệt cần sửa. Dòng chưa có nghĩa tiếng Việt bị bỏ qua.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

from app.services.glossary import Glossary, Term, is_abbreviation, looks_vietnamese, tokens

MAX_SENSES = 3
COLUMNS = (
    "id", "en", *[f"{k}_{i}" for i in range(1, MAX_SENSES + 1) for k in ("vi", "when")],
    "not", "domain", "sources", "status", "author", "reviewer", "tham_khao",
)
DOMAINS = ("disease", "symptom", "test", "imaging", "drug", "hospital", "insurance", "general")
MEDLINEPLUS_AUTHOR = "MedlinePlus (tên tiếng Anh)"
AI_DRAFT_AUTHOR = "AI dịch nháp"

_GUIDE = [
    "Bảng thuật ngữ Anh–Việt cho Bụt. Mỗi dòng ở tab terms là một mục.",
    "en: các cách viết tiếng Anh, cách nhau bằng dấu ; (tên khác, viết tắt). Viết tắt viết HOA (ICU, CT).",
    "vi_1 / when_1 … vi_3 / when_3: nghĩa tiếng Việt chuẩn mà bác sĩ, phiếu kết quả, hợp đồng ở Việt Nam dùng.",
    "  when: hoàn cảnh dùng nghĩa đó (vd 'kết quả xét nghiệm'). Bắt buộc khi có từ 2 nghĩa trở lên.",
    "not: nghĩa đời thường dễ dịch nhầm, cách nhau bằng ; (vd positive → 'tích cực').",
    "Không ghi liều thuốc, không định dạng chữ (in đậm, gạch đầu dòng).",
    "Dòng chưa có vi_1 sẽ bị bỏ qua khi nhập (chưa dịch).",
    "Duyệt: kiểm tra nghĩa, sửa nếu cần, điền reviewer (tên mình) và đổi status thành approved.",
    "  Người duyệt phải khác người soạn (cột author). Thuật ngữ y khoa: bác sĩ duyệt. Thuật ngữ bảo hiểm: bên bảo hiểm duyệt.",
    "  Cột vi của các dòng author 'AI dịch nháp' do model đề xuất: phải kiểm tra kỹ trước khi duyệt.",
    "tham_khao: đường dẫn để người duyệt đọc thêm (không lưu vào bảng).",
]


def _split(cell) -> list[str]:
    if cell is None:
        return []
    return [p.strip() for p in re.split(r"[;\n]", str(cell)) if p.strip()]


def _cell(value) -> str:
    return "" if value is None else str(value).strip()


@dataclass
class Row:
    term: Term
    reference: str = ""  # đường dẫn tham khảo cho người duyệt


def write_workbook(path: Path, rows: list[Row]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "terms"
    ws.append(list(COLUMNS))
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        t = row.term
        senses = []
        for i in range(MAX_SENSES):
            s = t.senses[i] if i < len(t.senses) else None
            senses += [s.vi if s else "", s.when if s else ""]
        ws.append([
            t.id, "; ".join(t.en), *senses, "; ".join(t.not_), t.domain, "; ".join(t.sources),
            t.status, t.author, t.reviewer, row.reference,
        ])
    widths = {"A": 24, "B": 36, "C": 30, "D": 22, "E": 24, "F": 18, "G": 18, "H": 14, "I": 18}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "C2"
    last = max(len(rows) + 1, 2) + 200
    status_col = chr(ord("A") + COLUMNS.index("status"))
    domain_col = chr(ord("A") + COLUMNS.index("domain"))
    for col, values in ((status_col, ("draft", "approved")), (domain_col, DOMAINS)):
        dv = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=False)
        ws.add_data_validation(dv)
        dv.add(f"{col}2:{col}{last}")

    guide = wb.create_sheet("huong_dan")
    for line in _GUIDE:
        guide.append([line])
    guide.column_dimensions["A"].width = 130
    for row in guide.iter_rows():
        row[0].alignment = Alignment(wrap_text=True)
    path = Path(path)
    wb.save(path)
    return path


@dataclass
class ReadResult:
    data: dict  # {"terms": [...]}: đưa vào Glossary.model_validate
    origins: dict[str, str]  # id → "terms!5"
    skipped_untranslated: int
    errors: list[str]


def read_workbook(path: Path) -> ReadResult:
    wb = load_workbook(path, read_only=True, data_only=True)
    if "terms" not in wb.sheetnames:
        return ReadResult({"terms": []}, {}, 0, ["thiếu tab 'terms'"])
    rows = wb["terms"].iter_rows(values_only=True)
    header = [_cell(h) for h in next(rows, ())]
    missing = [c for c in COLUMNS if c != "tham_khao" and c not in header]
    if missing:
        return ReadResult({"terms": []}, {}, 0, [f"tab terms thiếu cột: {', '.join(missing)}"])
    col = {name: header.index(name) for name in header if name}
    terms, origins, errors, skipped = [], {}, [], 0
    for n, values in enumerate(rows, start=2):
        get = lambda name: values[col[name]] if col[name] < len(values) else None  # noqa: E731
        term_id = _cell(get("id"))
        if not term_id:
            continue
        if not _cell(get("vi_1")):
            skipped += 1
            continue
        senses = []
        for i in range(1, MAX_SENSES + 1):
            vi, when = _cell(get(f"vi_{i}")), _cell(get(f"when_{i}"))
            if vi:
                senses.append({"vi": vi, "when": when} if when else {"vi": vi})
            elif when:
                errors.append(f"terms!{n}: when_{i} có nhưng vi_{i} trống")
        if term_id in origins:
            errors.append(f"terms!{n}: id {term_id} trùng với {origins[term_id]}")
        origins[term_id] = f"terms!{n}"
        terms.append({
            "id": term_id,
            "en": _split(get("en")),
            "senses": senses,
            "not": _split(get("not")),
            "domain": _cell(get("domain")) or "general",
            "sources": _split(get("sources")),
            "status": _cell(get("status")) or "draft",
            "author": _cell(get("author")),
            "reviewer": _cell(get("reviewer")),
        })
    return ReadResult({"terms": terms}, origins, skipped, errors)


# --- ứng viên từ MedlinePlus ----------------------------------------------------

def _slug(text: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", text.lower())).strip("_")[:48]


def medlineplus_candidates(xml_path: Path, existing: Glossary) -> list[Row]:
    """Chủ đề tiếng Anh của MedlinePlus Health Topics XML (public domain) chưa có
    trong bảng: tên + "also called" + "see reference", trạng thái draft, chưa có
    nghĩa tiếng Việt. Bỏ cách viết đã thuộc mục khác hoặc trùng âm tiết tiếng Việt."""
    taken = {tuple(w.lower() for w in tokens(v)) for t in existing.terms for v in t.en}
    taken_ids = {t.id for t in existing.terms}
    rows: list[Row] = []
    root = ET.parse(xml_path).getroot()
    for topic in root.findall("health-topic"):
        if topic.get("language") != "English":
            continue
        title = topic.get("title", "").strip()
        names = [title] + [e.text or "" for e in topic.findall("also-called")] + [
            e.text or "" for e in topic.findall("see-reference")
        ]
        variants: list[str] = []
        for name in names:
            name = name.strip()
            words = tokens(name)
            if not name or not name.isascii() or not words:
                continue
            key = tuple(w.lower() for w in words)
            if key in taken:
                continue
            if len(words) == 1 and not is_abbreviation(name) and looks_vietnamese(words[0]):
                continue
            taken.add(key)
            variants.append(name)
        if not variants:
            continue
        term_id = f"mlp_{_slug(title)}"
        if term_id in taken_ids:
            continue
        taken_ids.add(term_id)
        term = Term.model_validate({
            "id": term_id,
            "en": variants,
            "senses": [{"vi": "?"}],  # placeholder: ghi ra ô trống
            "domain": "disease",
            "sources": [f"medlineplus:{topic.get('id')}"],
            "status": "draft",
            "author": MEDLINEPLUS_AUTHOR,
        })
        term.senses[0].vi = ""
        rows.append(Row(term, topic.get("url", "")))
    return rows
