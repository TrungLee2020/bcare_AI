"""File Google Sheet (.xlsx) bác sĩ dùng để soạn kho kiến thức (spec mục 6).

Đọc: 5 tab dữ liệu → `KnowledgeSet` (cùng dạng validate.py nhận), kèm người
soạn, dòng gốc của từng item và bảng "đường dẫn trong content → dòng" để báo
lỗi validate về đúng ô bác sĩ cần sửa.

Ghi: file mẫu có sẵn tiêu đề cột, dropdown và tab hướng dẫn.

Tab khác (huong_dan, danh_muc, tab ghi chú riêng) và cột khác bị bỏ qua.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.services.facility import catalog
from app.services.facility.interpret import EMERGENCY_KINDS
from app.services.knowledge.validate import KNOWN_LICENSES, Issue, KnowledgeSet

COLUMNS: dict[str, tuple[str, ...]] = {
    "sources": ("id", "title", "url", "license", "use", "accessed_at"),
    "red_flags": (
        "id", "text", "urgency", "emergency_kind", "age_groups", "keywords_unaccented", "test_phrases",
        "sources", "author",
    ),
    "symptoms": (
        "key", "default_urgency", "child_default_urgency", "self_care", "see_doctor_if", "sources", "author",
    ),
    "symptom_links": ("symptom_key", "type", "age_group", "id", "text", "urgency"),
    "questions": ("symptom_key", "question_id", "ask", "option_label", "leads_to"),
}
AGE_GROUPS_CELL = {"all": ["adult", "child"], "adult": ["adult"], "child": ["child"]}
LINK_AGE_GROUPS = ("all", "child")
LINK_TYPES = ("red_flag", "escalation")
TEMPLATE_ROWS = 500


@dataclass(frozen=True)
class SheetError:
    where: str  # "symptoms!5", hoặc tên tab khi lỗi cả tab
    message: str

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"


@dataclass
class SheetItem:
    kind: str  # symptom | red_flag
    key: str
    author: str
    origin: str  # "kb.xlsx · symptoms!3"
    # tiền tố đường dẫn trong content → "tab!dòng"; "" là dòng của chính item
    locations: dict[str, str] = field(default_factory=dict)


@dataclass
class ParsedSheet:
    knowledge: KnowledgeSet = field(default_factory=KnowledgeSet)
    items: dict[tuple[str, str], SheetItem] = field(default_factory=dict)
    source_rows: dict[str, str] = field(default_factory=dict)
    errors: list[SheetError] = field(default_factory=list)

    def locate(self, issue: Issue) -> str:
        """Ô trong sheet ứng với một lỗi validate; "" nếu item không đến từ file này."""
        if issue.kind == "source":
            return self.source_rows.get(issue.key, "")
        item = self.items.get((issue.kind, issue.key))
        if item is None:
            return ""
        best = ""
        for prefix in item.locations:
            if (prefix == "" or issue.path == prefix or issue.path.startswith(prefix + ".")) and len(prefix) >= len(best):
                best = prefix
        return item.locations.get(best, "")


def read_workbook(path: Path) -> ParsedSheet:
    path = Path(path)
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return _Reader(path.name).read(wb)
    finally:
        wb.close()


class _Reader:
    def __init__(self, file_name: str):
        self.file = file_name
        self.out = ParsedSheet()

    def error(self, where: str, message: str) -> None:
        self.out.errors.append(SheetError(where, message))

    def read(self, wb) -> ParsedSheet:
        tabs = {tab: self._rows(wb, tab) for tab in COLUMNS}
        self._sources(tabs["sources"])
        self._red_flags(tabs["red_flags"])
        self._symptoms(tabs["symptoms"])
        self._links(tabs["symptom_links"])
        self._questions(tabs["questions"])
        return self.out

    def _rows(self, wb, tab: str) -> list[tuple[str, dict[str, str]]]:
        """[(\"tab!dòng\", {cột: chữ đã strip})], bỏ dòng trống. Tab lỗi → []."""
        if tab not in wb.sheetnames:
            self.error(tab, "thiếu tab")
            return []
        rows = wb[tab].iter_rows(values_only=True)
        header = [_cell(v) for v in next(rows, ())]
        missing = [c for c in COLUMNS[tab] if c not in header]
        for column in missing:
            self.error(tab, f"thiếu cột {column}")
        if missing:
            return []
        index = {c: header.index(c) for c in COLUMNS[tab]}
        out = []
        for number, values in enumerate(rows, start=2):
            cells = {c: _cell(values[i]) if i < len(values) else "" for c, i in index.items()}
            if any(cells.values()):
                out.append((f"{tab}!{number}", cells))
        return out

    def _sources(self, rows) -> None:
        seen: dict[str, str] = {}
        for where, c in rows:
            if not self._unique_id(where, c["id"], "id", seen):
                continue
            self.out.source_rows[c["id"]] = where
            self.out.knowledge.sources[c["id"]] = {
                "title": c["title"], "url": c["url"], "license": c["license"], "use": c["use"],
                "accessed_at": c["accessed_at"],
            }

    def _red_flags(self, rows) -> None:
        seen: dict[str, str] = {}
        # Id hợp lệ thì vẫn giữ item dù dòng có lỗi khác, để các tab sau không báo
        # lỗi dây chuyền ("không có trong tab…"). Có lỗi sheet thì không import gì.
        for where, c in rows:
            if not self._unique_id(where, c["id"], "id", seen):
                continue
            self._has_author(where, c)
            age_groups = AGE_GROUPS_CELL.get(c["age_groups"])
            if age_groups is None:
                self.error(where, f"age_groups phải là một trong: {', '.join(AGE_GROUPS_CELL)}")
            self._add_item("red_flag", c["id"], c["author"], where)
            self.out.knowledge.red_flags[c["id"]] = {
                "text": c["text"],
                "urgency": c["urgency"],
                "emergency_kind": c["emergency_kind"] or None,
                "age_groups": age_groups or [],
                "keywords_unaccented": _list(c["keywords_unaccented"]),
                "test_phrases": _list(c["test_phrases"]),
                "sources": _list(c["sources"]),
            }

    def _symptoms(self, rows) -> None:
        seen: dict[str, str] = {}
        for where, c in rows:
            if not self._unique_id(where, c["key"], "key", seen):
                continue
            self._has_author(where, c)
            self._add_item("symptom", c["key"], c["author"], where)
            content = {
                "triage": {"red_flags": [], "escalations": [], "default_urgency": c["default_urgency"]},
                "questions": [],
                "self_care": _list(c["self_care"]),
                "see_doctor_if": _list(c["see_doctor_if"]),
                "age_overrides": {},
                "sources": _list(c["sources"]),
            }
            if c["child_default_urgency"]:
                self._child(content)["default_urgency"] = c["child_default_urgency"]
            self.out.knowledge.symptoms[c["key"]] = content

    def _links(self, rows) -> None:
        for where, c in rows:
            content = self._symptom_of(where, c["symptom_key"])
            age_group = c["age_group"] or "all"
            if age_group not in LINK_AGE_GROUPS:
                self.error(where, f"age_group phải là một trong: {', '.join(LINK_AGE_GROUPS)}")
            if c["type"] not in LINK_TYPES:
                self.error(where, f"type phải là một trong: {', '.join(LINK_TYPES)}")
            if content is None or age_group not in LINK_AGE_GROUPS or c["type"] not in LINK_TYPES:
                continue
            child = age_group == "child"
            if c["type"] == "red_flag":
                target, path = (
                    (self._child(content)["red_flags_add"], "age_overrides.child.red_flags_add") if child
                    else (content["triage"]["red_flags"], "triage.red_flags")
                )
                value = c["id"]
            else:
                target, path = (
                    (self._child(content)["escalations_add"], "age_overrides.child.escalations_add") if child
                    else (content["triage"]["escalations"], "triage.escalations")
                )
                value = {"id": c["id"], "text": c["text"], "urgency": c["urgency"]}
            self._locate(c["symptom_key"], f"{path}.{len(target)}", where)
            target.append(value)

    def _questions(self, rows) -> None:
        # (symptom, question_id) → (câu hỏi, dòng đầu, vị trí trong danh sách)
        questions: dict[tuple[str, str], tuple[dict, str, int]] = {}
        for where, c in rows:
            content = self._symptom_of(where, c["symptom_key"])
            if not c["question_id"]:
                self.error(where, "thiếu question_id")
                continue
            if content is None:
                continue
            ref = (c["symptom_key"], c["question_id"])
            if ref not in questions:
                question = {"id": c["question_id"], "ask": c["ask"], "options": []}
                content["questions"].append(question)
                qi = len(content["questions"]) - 1
                questions[ref] = (question, where, qi)
                self._locate(c["symptom_key"], f"questions.{qi}", where)
            question, first, qi = questions[ref]
            if c["ask"] and question["ask"] and c["ask"] != question["ask"]:
                self.error(where, f"câu hỏi '{c['question_id']}' đã ghi ask khác ở dòng {_row(first)}")
                continue
            question["ask"] = question["ask"] or c["ask"]
            self._locate(c["symptom_key"], f"questions.{qi}.options.{len(question['options'])}", where)
            question["options"].append({"label": c["option_label"], "leads_to": c["leads_to"] or None})

    # --- helpers ---

    def _unique_id(self, where: str, value: str, column: str, seen: dict[str, str]) -> bool:
        if not value:
            self.error(where, f"thiếu {column}")
            return False
        if value in seen:
            self.error(where, f"{column} '{value}' bị trùng (đã có ở dòng {_row(seen[value])})")
            return False
        seen[value] = where
        return True

    def _has_author(self, where: str, c: dict[str, str]) -> bool:
        if not c["author"]:
            self.error(where, "thiếu author")
            return False
        return True

    def _add_item(self, kind: str, key: str, author: str, where: str) -> None:
        self.out.items[(kind, key)] = SheetItem(kind, key, author, f"{self.file} · {where}", {"": where})

    def _symptom_of(self, where: str, key: str) -> dict | None:
        content = self.out.knowledge.symptoms.get(key)
        if content is None:
            self.error(where, f"triệu chứng '{key}' không có trong tab symptoms")
        return content

    def _locate(self, symptom_key: str, path: str, where: str) -> None:
        self.out.items[("symptom", symptom_key)].locations[path] = where

    @staticmethod
    def _child(content: dict) -> dict:
        return content["age_overrides"].setdefault(
            "child", {"red_flags_add": [], "escalations_add": [], "default_urgency": None}
        )


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _list(cell: str) -> list[str]:
    """Danh sách trong một ô: ngăn bằng ';' hoặc xuống dòng."""
    return [part.strip() for part in re.split(r"[;\n]", cell) if part.strip()]


def _row(where: str) -> str:
    return where.rsplit("!", 1)[-1]


# --- file mẫu -------------------------------------------------------------------

_GUIDE = [
    "Kho kiến thức triệu chứng — hướng dẫn soạn",
    "",
    "Mỗi tab dữ liệu có dòng 1 là tên cột, không đổi tên cột. Được thêm cột ghi chú riêng ở bên phải.",
    "Ô chứa danh sách (từ khoá, câu thử, tự chăm sóc, nguồn…): mỗi mục cách nhau bằng dấu ; hoặc xuống dòng.",
    "Viết bằng lời của mình, không chép nguyên văn tài liệu. Không ghi liều thuốc, không dùng định dạng (in đậm, gạch đầu dòng).",
    "",
    "sources: mỗi dòng một nguồn tham khảo. use = reference (chỉ tham khảo) hoặc adapted (có dịch / chuyển thể;",
    "  chỉ được với license cho dùng thương mại và cho phái sinh).",
    "red_flags: mỗi dòng một dấu hiệu nguy hiểm, dùng chung cho nhiều triệu chứng. id dạng rf_ten_khong_dau.",
    "  urgency = emergency (gọi 115) hoặc same_day (khám trong ngày). emergency_kind chỉ ghi khi urgency = emergency.",
    "  age_groups = all / adult / child. keywords_unaccented: cụm từ không dấu, chữ thường, để máy dò.",
    "  test_phrases: câu người dùng có thể gõ; mỗi câu phải chứa ít nhất một từ khoá ở trên.",
    "symptoms: mỗi dòng một triệu chứng, key chọn trong tab danh_muc. default_urgency là mức khẩn khi không có",
    "  dấu hiệu nào; child_default_urgency chỉ ghi khi trẻ em khác người lớn.",
    "symptom_links: gắn red flag (type = red_flag, id = id trong tab red_flags) hoặc dấu hiệu làm tăng mức khẩn",
    "  riêng của triệu chứng (type = escalation, id dạng esc_ten, kèm text và urgency) vào một triệu chứng.",
    "  age_group = all (mọi người) hoặc child (chỉ thêm cho trẻ em).",
    "questions: mỗi dòng một lựa chọn trả lời. Các dòng cùng question_id là một câu hỏi; ask chỉ cần ghi ở dòng đầu.",
    "  leads_to: id red flag hoặc escalation (phần áp dụng cho mọi người) mà lựa chọn này dẫn tới; để trống nếu không.",
    "",
    "Sau khi nhập, mỗi item thay đổi thành một bản nháp. Người duyệt (khác người soạn) duyệt thì mới được dùng.",
]


def write_template(path: Path) -> Path:
    path = Path(path)
    wb = Workbook()
    guide = wb.active
    guide.title = "huong_dan"
    for line in _GUIDE:
        guide.append([line])
    guide.column_dimensions["A"].width = 120

    lists = wb.create_sheet("danh_muc")
    symptoms = catalog.all_symptoms()
    licenses = sorted(KNOWN_LICENSES)
    _fill_column(lists, 1, "symptom_key", list(symptoms))
    _fill_column(lists, 2, "ten", [s["name"] for s in symptoms.values()])
    _fill_column(lists, 4, "license", licenses)
    _fill_column(lists, 6, "emergency_kind", list(EMERGENCY_KINDS))
    symptom_range = f"danh_muc!$A$2:$A${len(symptoms) + 1}"
    license_range = f"danh_muc!$D$2:$D${len(licenses) + 1}"
    kind_range = f"danh_muc!$F$2:$F${len(EMERGENCY_KINDS) + 1}"

    def choices(*values: str) -> str:
        return '"' + ",".join(values) + '"'

    dropdowns = {
        "sources": {"license": license_range, "use": choices("reference", "adapted")},
        "red_flags": {
            "urgency": choices("emergency", "same_day"), "emergency_kind": kind_range,
            "age_groups": choices(*AGE_GROUPS_CELL),
        },
        "symptoms": {
            "key": symptom_range,
            "default_urgency": choices("same_day", "soon", "routine", "self_care"),
            "child_default_urgency": choices("same_day", "soon", "routine", "self_care"),
        },
        "symptom_links": {
            "symptom_key": symptom_range, "type": choices(*LINK_TYPES), "age_group": choices(*LINK_AGE_GROUPS),
            "urgency": choices("same_day", "soon", "routine"),
        },
        "questions": {"symptom_key": symptom_range},
    }
    for tab, columns in COLUMNS.items():
        ws = wb.create_sheet(tab)
        ws.append(columns)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        for i, column in enumerate(columns, start=1):
            ws.column_dimensions[get_column_letter(i)].width = 40 if column in ("text", "ask", "title") else 22
        for column, formula in dropdowns.get(tab, {}).items():
            letter = get_column_letter(columns.index(column) + 1)
            dv = DataValidation(type="list", formula1=formula, allow_blank=True)
            dv.add(f"{letter}2:{letter}{TEMPLATE_ROWS}")
            ws.add_data_validation(dv)

    wb.save(path)
    return path


def _fill_column(ws, column: int, title: str, values: list[str]) -> None:
    ws.cell(row=1, column=column, value=title).font = Font(bold=True)
    for row, value in enumerate(values, start=2):
        ws.cell(row=row, column=column, value=value)
