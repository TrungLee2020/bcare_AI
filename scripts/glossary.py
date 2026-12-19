"""
Soạn và duyệt bảng thuật ngữ Anh–Việt (app/glossary_data/glossary.json).

    # Xuất bảng hiện có ra Excel để duyệt; kèm ứng viên từ MedlinePlus và bản dịch nháp:
    python -m scripts.glossary export --out glossary_review.xlsx
    python -m scripts.glossary export --out glossary_review.xlsx \\
        --medlineplus mplus_topics_2026-12-18.xml --limit 100 --draft-vi

    # Nhập lại sau khi duyệt (validate toàn bộ; có lỗi thì không ghi gì):
    python -m scripts.glossary import glossary_review.xlsx --dry-run
    python -m scripts.glossary import glossary_review.xlsx

File XML MedlinePlus Health Topics tải từ https://medlineplus.gov/xml.html
(public domain; ghi nguồn "MedlinePlus, National Library of Medicine").
--draft-vi gọi model (OPENAI_MODEL_FIRST) đề xuất tên tiếng Việt: chỉ gửi tên
tiếng Anh công khai của MedlinePlus. Kết quả vẫn là draft, phải được duyệt.

Spec: docs/superpowers/specs/2026-12-19-glossary-design.md
"""

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import settings
from app.services import glossary
from app.services.glossary_sheet import (
    AI_DRAFT_AUTHOR, Row, medlineplus_candidates, read_workbook, write_workbook,
)

DRAFT_BATCH = 30
DRAFT_PROMPT = """Bạn là bác sĩ Việt Nam. Với mỗi tên chủ đề sức khoẻ tiếng Anh (từ MedlinePlus), \
cho tên tiếng Việt chuẩn mà bác sĩ và giấy tờ y tế ở Việt Nam dùng (ưu tiên tên trong ICD-10 bản \
tiếng Việt của Bộ Y tế nếu có), ngắn gọn, tối đa 80 ký tự, không giải thích, không định dạng. \
Có tên thông dụng khác thì ghi trong ngoặc, vd "đột quỵ (tai biến mạch máu não)". \
Không chắc thì để chuỗi rỗng. Trả đúng id đã nhận."""


class _Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    vi: str


class _Drafts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[_Draft]


async def draft_vietnamese(rows: list[Row]) -> int:
    """Điền vi_1 cho các dòng chưa có nghĩa. Trả số dòng đã điền."""
    from app.services import openai_client

    model = settings.openai_model_first or settings.openai_model
    openai_client.start_openai()
    filled = 0
    try:
        todo = [r for r in rows if not r.term.senses[0].vi]
        for start in range(0, len(todo), DRAFT_BATCH):
            batch = todo[start : start + DRAFT_BATCH]
            payload = [{"id": r.term.id, "en": r.term.en} for r in batch]
            completion = await openai_client.get_openai().chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": DRAFT_PROMPT},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                response_format=openai_client._response_format("glossary_drafts", _Drafts),
                **openai_client._sampling_params(),
            )
            drafts = _Drafts.model_validate_json(completion.choices[0].message.content or "{}")
            by_id = {d.id: d.vi.strip() for d in drafts.items}
            for r in batch:
                vi = by_id.get(r.term.id, "")
                if vi and len(vi) <= glossary.MAX_VI:
                    r.term.senses[0].vi = vi
                    r.term.author = AI_DRAFT_AUTHOR
                    filled += 1
            print(f"  dịch nháp {min(start + DRAFT_BATCH, len(todo))}/{len(todo)}", flush=True)
    finally:
        await openai_client.stop_openai()
    return filled


def export(out: Path, medlineplus: Path | None, limit: int | None, draft_vi: bool) -> int:
    current = glossary.load_file()
    rows = [Row(t) for t in current.terms]
    print(f"Bảng hiện có: {len(rows)} mục ({sum(t.status == 'approved' for t in current.terms)} đã duyệt).")
    if medlineplus:
        candidates = medlineplus_candidates(medlineplus, current)
        print(f"Ứng viên MedlinePlus mới: {len(candidates)}" + (f", lấy {limit}" if limit else ""))
        candidates = candidates[:limit] if limit else candidates
        if draft_vi and candidates:
            filled = asyncio.run(draft_vietnamese(candidates))
            print(f"Đã dịch nháp {filled}/{len(candidates)} ứng viên (vẫn là draft, cần duyệt).")
        rows += candidates
    write_workbook(out, rows)
    print(f"Đã ghi {out} ({len(rows)} dòng).")
    return 0


def import_(path: Path, dry_run: bool) -> int:
    result = read_workbook(path)
    errors = list(result.errors)
    data = {"version": date.today().isoformat(), "terms": result.data["terms"]}
    parsed = None
    try:
        parsed = glossary.parse(data)
    except ValidationError as exc:
        for err in exc.errors():
            loc = err["loc"]
            where = result.origins.get(data["terms"][loc[1]]["id"], "?") if len(loc) > 1 and loc[0] == "terms" else "?"
            errors.append(f"{where}: {'.'.join(str(p) for p in loc[2:])}: {err['msg']}")
    if parsed is not None:
        for issue in glossary.validate(parsed):
            term_id = issue.split(":", 1)[0]
            errors.append(f"{result.origins.get(term_id, term_id)} ({issue})")
    print(f"Đọc {path.name}: {len(data['terms'])} mục có nghĩa, bỏ qua {result.skipped_untranslated} dòng chưa dịch.")
    if errors:
        print(f"\nCó {len(errors)} lỗi, chưa ghi gì:")
        for e in errors:
            print(f"  {e}")
        return 1
    approved = sum(t.status == "approved" for t in parsed.terms)
    print(f"Hợp lệ: {len(parsed.terms)} mục, {approved} đã duyệt.")
    if dry_run:
        print("--dry-run: không ghi.")
        return 0
    out = {"version": parsed.version, "terms": [t.to_json() for t in parsed.terms]}
    glossary.GLOSSARY_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Đã ghi {glossary.GLOSSARY_PATH}. Commit file này để đưa lên server.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_exp = sub.add_parser("export", help="xuất Excel để duyệt")
    p_exp.add_argument("--out", type=Path, required=True)
    p_exp.add_argument("--medlineplus", type=Path, help="file XML MedlinePlus Health Topics")
    p_exp.add_argument("--limit", type=int, help="số ứng viên MedlinePlus tối đa")
    p_exp.add_argument("--draft-vi", action="store_true", help="gọi model dịch nháp tên tiếng Việt")
    p_imp = sub.add_parser("import", help="nhập Excel đã duyệt vào glossary.json")
    p_imp.add_argument("xlsx", type=Path)
    p_imp.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if args.cmd == "export":
        return export(args.out, args.medlineplus, args.limit, args.draft_vi)
    return import_(args.xlsx, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
