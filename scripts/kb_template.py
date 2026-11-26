"""
Tạo file mẫu .xlsx để bác sĩ soạn kho kiến thức triệu chứng (có sẵn tên cột,
dropdown, danh mục 60 key triệu chứng và tab hướng dẫn). Tải lên Google Drive
rồi mở bằng Google Sheets để soạn chung.

    python -m scripts.kb_template kb_mau.xlsx

Spec: docs/superpowers/specs/2026-11-26-symptom-knowledge-base-design.md
"""

import argparse
import sys
from pathlib import Path

from app.services.knowledge.sheet import write_template


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Tạo file mẫu kho kiến thức triệu chứng")
    parser.add_argument("out", type=Path, help="đường dẫn file .xlsx sẽ tạo")
    args = parser.parse_args(argv)
    print(f"Đã tạo {write_template(args.out)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
