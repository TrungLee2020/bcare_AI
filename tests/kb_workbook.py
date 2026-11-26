"""Dựng file .xlsx theo mẫu kho kiến thức cho test (spec mục 6)."""

from datetime import date
from pathlib import Path

from openpyxl import Workbook

from app.services.knowledge.sheet import COLUMNS

AUTHOR = "BS. An"


def sample_rows() -> dict[str, list[tuple]]:
    """Một bộ hợp lệ: 1 nguồn, 2 red flag, triệu chứng headache."""
    return {
        "sources": [
            ("nhs_headaches", "Headaches – NHS", "https://www.nhs.uk/conditions/headaches/", "OGL-3.0",
             "reference", date(2026, 11, 20)),
        ],
        "red_flags": [
            ("rf_thunderclap_headache", "Đau đầu đột ngột, dữ dội nhất từ trước tới giờ", "emergency", "stroke",
             "all", "dau dau du doi dot ngot; dau nhu bua bo", "Tự nhiên đau đầu như búa bổ, chưa bao giờ đau vậy",
             "nhs_headaches", AUTHOR),
            ("rf_child_lethargy", "Trẻ li bì, khó đánh thức", "emergency", None, "child", "li bi; kho danh thuc",
             "bé nhà mình li bì cả buổi", "nhs_headaches", AUTHOR),
        ],
        "symptoms": [
            ("headache", "self_care", "soon", "Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng\nUống đủ nước, ngủ đủ giấc",
             "Không đỡ sau 3 ngày tự chăm sóc", "nhs_headaches", AUTHOR),
        ],
        "symptom_links": [
            ("headache", "red_flag", "all", "rf_thunderclap_headache", None, None),
            ("headache", "escalation", "all", "esc_progressive", "Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng",
             "same_day"),
            ("headache", "red_flag", "child", "rf_child_lethargy", None, None),
        ],
        "questions": [
            ("headache", "q_onset", "Cơn đau đến đột ngột hay tăng dần?", "Đột ngột, dữ dội",
             "rf_thunderclap_headache"),
            ("headache", "q_onset", None, "Tăng dần vài ngày", "esc_progressive"),
            ("headache", "q_onset", None, "Âm ỉ, thỉnh thoảng", None),
        ],
    }


def write_workbook(path: Path, rows: dict[str, list[tuple]], headers: dict[str, tuple] | None = None) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for tab, tab_rows in rows.items():
        ws = wb.create_sheet(tab)
        ws.append((headers or {}).get(tab, COLUMNS[tab]))
        for row in tab_rows:
            ws.append(row)
    wb.save(path)
    return path
