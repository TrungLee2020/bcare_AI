"""
Duyệt và publish kho kiến thức triệu chứng.

    python -m scripts.kb_publish status
    python -m scripts.kb_publish show symptom headache [--version N]
    python -m scripts.kb_publish approve red_flag rf_x --version 1 --reviewer "BS. B"
    python -m scripts.kb_publish reject symptom headache --version 2 --reviewer "BS. B" --note "lý do"
    python -m scripts.kb_publish rollback symptom headache --version 1 --actor "BS. B"
    python -m scripts.kb_publish retire symptom headache --actor "BS. B"

approve = duyệt bản draft và dùng ngay. Người duyệt phải khác người soạn.
Red flag phải được publish trước triệu chứng dùng nó. Mọi thay đổi bản đang
dùng đều được kiểm lại trên toàn bộ kho; hỏng thì từ chối và in lỗi.

Spec: docs/superpowers/specs/2026-11-26-symptom-knowledge-base-design.md
"""

import argparse
import asyncio
import sys

from app.db.models import KB_KINDS
from app.db.session import db_session, start_db, stop_db
from app.services.knowledge import admin


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Duyệt / publish kho kiến thức triệu chứng")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="liệt kê item, bản đang dùng, bản mới nhất")

    def item(name: str, help_text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("kind", choices=KB_KINDS)
        p.add_argument("key")
        return p

    show = item("show", "xem một bản và diff so với bản đang dùng")
    show.add_argument("--version", type=int)
    approve = item("approve", "duyệt bản draft và publish")
    approve.add_argument("--version", type=int, required=True)
    approve.add_argument("--reviewer", required=True)
    reject = item("reject", "từ chối bản draft")
    reject.add_argument("--version", type=int, required=True)
    reject.add_argument("--reviewer", required=True)
    reject.add_argument("--note", required=True, help="lý do từ chối")
    rollback = item("rollback", "quay về một bản approved cũ")
    rollback.add_argument("--version", type=int, required=True)
    rollback.add_argument("--actor", required=True)
    retire = item("retire", "gỡ item khỏi kho đang dùng")
    retire.add_argument("--actor", required=True)
    return parser


async def run(args: argparse.Namespace) -> int:
    try:
        async with db_session() as db:
            await _dispatch(db, args)
    except admin.PublishError as exc:
        print(f"Không thực hiện được: {exc}")
        for issue in exc.issues:
            print(f"  {issue}")
        return 1
    return 0


async def _dispatch(db, args: argparse.Namespace) -> None:
    if args.command == "status":
        rows = await admin.status(db)
        print(f"{'kind':<10} {'key':<32} {'đang dùng':>9} {'mới nhất':>8}  trạng thái")
        for kind, key, published, latest, state in rows:
            print(f"{kind:<10} {key:<32} {published if published is not None else '-':>9} {latest:>8}  {state}")
        return
    if args.command == "show":
        v, text = await admin.get_version(db, args.kind, args.key, args.version)
        print(f"{args.kind} {args.key} bản {v.version} · {v.status} · soạn: {v.author} · {v.origin}")
        if v.reviewer:
            print(f"duyệt: {v.reviewer} lúc {v.reviewed_at:%Y-%m-%d %H:%M}")
        print(admin.render(v.content))
        print(f"\n--- so với bản đang dùng ---\n{text or '(giống bản đang dùng)'}")
        return
    if args.command == "approve":
        await admin.approve(db, args.kind, args.key, version=args.version, reviewer=args.reviewer)
        print(f"Đã duyệt và publish {args.kind} {args.key} bản {args.version}.")
    elif args.command == "reject":
        await admin.reject(db, args.kind, args.key, version=args.version, reviewer=args.reviewer, note=args.note)
        print(f"Đã từ chối {args.kind} {args.key} bản {args.version}.")
    elif args.command == "rollback":
        await admin.rollback(db, args.kind, args.key, version=args.version, actor=args.actor)
        print(f"Đã quay {args.kind} {args.key} về bản {args.version}.")
    elif args.command == "retire":
        await admin.retire(db, args.kind, args.key, actor=args.actor)
        print(f"Đã gỡ {args.kind} {args.key} khỏi kho đang dùng.")


async def _main(args: argparse.Namespace) -> int:
    await start_db()
    try:
        return await run(args)
    finally:
        await stop_db()


def main(argv: list[str] | None = None) -> None:
    sys.exit(asyncio.run(_main(build_parser().parse_args(argv))))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
