"""
Nhập file Google Sheet (.xlsx) của bác sĩ vào kho kiến thức triệu chứng.

    python -m scripts.kb_import kb.xlsx --by "Tên người chạy" --dry-run   # chỉ xem
    python -m scripts.kb_import kb.xlsx --by "Tên người chạy"             # ghi

Mỗi triệu chứng / red flag có nội dung khác bản mới nhất thành một bản draft
mới; nội dung y hệt thì bỏ qua. Có lỗi thì in từng lỗi kèm ô trong sheet và
không ghi gì. Bản draft chưa được dùng cho tới khi duyệt bằng scripts/kb_publish.py.

Spec: docs/superpowers/specs/2026-11-26-symptom-knowledge-base-design.md
"""

import argparse
import asyncio
import sys
from pathlib import Path

from app.db.session import db_session, start_db, stop_db
from app.services.knowledge.admin import import_workbook
from app.services.knowledge.sheet import read_workbook


async def run(path: Path, *, by: str, dry_run: bool) -> int:
    parsed = read_workbook(path)
    ks = parsed.knowledge
    print(f"Đọc {Path(path).name}: {len(ks.symptoms)} triệu chứng, {len(ks.red_flags)} red flag, "
          f"{len(ks.sources)} nguồn.")

    async with db_session() as db:
        result = await import_workbook(db, parsed, actor=by, dry_run=dry_run)

    if result.errors:
        print(f"\nCó {len(result.errors)} lỗi, chưa ghi gì vào DB:")
        for error in result.errors:
            print(f"  {error}")
        return 1

    if result.sources_changed:
        print(f"Nguồn mới / đổi: {', '.join(result.sources_changed)}")
    if not result.created:
        print("Không có bản mới: mọi item giống bản mới nhất trong DB.")
    else:
        print(f"\nBản draft mới ({len(result.created)}), không đổi: {len(result.unchanged)}")
        for kind, key, version in result.created:
            print(f"  {kind} {key} bản {version}")
        for (kind, key, version), text in result.diffs.items():
            print(f"\n=== {kind} {key} bản {version} ===")
            print(text or "(chưa có bản đang publish)")

    if dry_run:
        print("\nDRY RUN: chưa ghi gì vào DB.")
    elif result.created:
        print("\nTiếp theo: người duyệt (khác người soạn) chạy, red flag trước, triệu chứng sau:")
        print('  python -m scripts.kb_publish approve <kind> <key> --version N --reviewer "Tên"')
    return 0


async def _main(args: argparse.Namespace) -> int:
    await start_db()
    try:
        return await run(args.file, by=args.by, dry_run=args.dry_run)
    finally:
        await stop_db()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Nhập file .xlsx vào kho kiến thức triệu chứng")
    parser.add_argument("file", type=Path)
    parser.add_argument("--by", required=True, help="tên người chạy import (ghi vào audit log)")
    parser.add_argument("--dry-run", action="store_true", help="chỉ kiểm tra và in diff, không ghi DB")
    sys.exit(asyncio.run(_main(parser.parse_args(argv))))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
