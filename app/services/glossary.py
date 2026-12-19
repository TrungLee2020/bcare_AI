"""Bảng thuật ngữ Anh–Việt cho chat (docs/superpowers/specs/2026-12-19-glossary-design.md).

- Dữ liệu: `app/glossary_data/glossary.json`, mỗi mục có trạng thái draft /
  approved; chat chỉ dùng mục đã duyệt (trừ khi bật GLOSSARY_INCLUDE_DRAFTS để đo).
- Dò các từ tiếng Anh trong câu đang hỏi bằng code (không gọi model), dựng khối
  gợi ý nghĩa cho prompt.
- `validate()` dùng chung cho loader, script nhập và test.

Không bao giờ làm hỏng lượt chat: lỗi thì log, trả None.
"""

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app import metrics
from app.config import settings

logger = logging.getLogger(__name__)

GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "glossary_data" / "glossary.json"
HEADER = "Nghĩa của các từ tiếng Anh trong câu hỏi, hiểu theo y khoa và bảo hiểm:"

Domain = Literal["disease", "symptom", "test", "imaging", "drug", "hospital", "insurance", "general"]


class Sense(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vi: str
    when: str = ""


class Term(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    en: list[str] = Field(min_length=1)
    senses: list[Sense] = Field(min_length=1, max_length=3)
    not_: list[str] = Field(default_factory=list, alias="not")
    domain: Domain
    sources: list[str] = Field(min_length=1)
    status: Literal["draft", "approved"] = "draft"
    author: str = ""
    reviewer: str = ""

    def to_json(self) -> dict:
        """Dạng ghi vào glossary.json: bỏ trường rỗng cho file dễ đọc."""
        data = {
            "id": self.id,
            "en": self.en,
            "senses": [{"vi": s.vi, **({"when": s.when} if s.when else {})} for s in self.senses],
            "not": self.not_,
            "domain": self.domain,
            "sources": self.sources,
            "status": self.status,
            "author": self.author,
            "reviewer": self.reviewer,
        }
        return {k: v for k, v in data.items() if v not in ([], "") or k in ("status",)}


class Glossary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    terms: list[Term]


# --- chuẩn hoá chữ tiếng Anh ----------------------------------------------

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def tokens(text: str) -> list[str]:
    """Từ chỉ gồm chữ ASCII. Từ tiếng Việt có dấu không bao giờ khớp được mục nào."""
    return _WORD_RE.findall(text)


def is_abbreviation(variant: str) -> bool:
    """Viết hoa toàn bộ (ICU, CT, HbA1c không tính): khớp đúng chữ hoa."""
    letters = [c for c in variant if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters) and len(letters) <= 6


# Âm tiết tiếng Việt viết không dấu: phụ âm đầu + vần + phụ âm cuối. Mục tiếng
# Anh một từ có dạng này ("lung" = "lưng", "can" = "cần") sẽ khớp nhầm câu gõ
# không dấu, nên validator không cho.
_ONSET = r"(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|b|c|d|g|h|k|l|m|n|p|r|s|t|v|x)?"
_NUCLEUS = (
    r"(?:ieu|oai|oay|oeo|uay|uoi|uou|uye|uya|yeu"
    r"|ai|ao|au|ay|eo|eu|ia|ie|iu|oa|oe|oi|oo|ua|ue|ui|uo|uu|uy|ye|a|e|i|o|u|y)"
)
_CODA = r"(?:ch|nh|ng|c|m|n|p|t)?"
_VI_SYLLABLE = re.compile(f"^{_ONSET}{_NUCLEUS}{_CODA}$")


def looks_vietnamese(word: str) -> bool:
    return bool(_VI_SYLLABLE.match(word.lower()))


def _plural(word: str) -> str:
    return word + ("es" if re.search(r"(s|x|z|ch|sh)$", word) else "s")


# --- validate --------------------------------------------------------------

_ID_RE = re.compile(r"^[a-z0-9_]+$")
_MARKDOWN = re.compile(r"[*`#\n]|\]\(")
_DOSE = re.compile(r"\d\s*(mg|mcg|ml|g|iu|viên|gói|ống|giọt)\b", re.IGNORECASE)
MAX_VI = 80


def validate(glossary: Glossary) -> list[str]:
    """Danh sách lỗi (rỗng = hợp lệ). Không dừng ở lỗi đầu tiên."""
    issues: list[str] = []
    seen_ids: set[str] = set()
    owner: dict[tuple[str, ...], str] = {}
    for term in glossary.terms:
        where = term.id
        if not _ID_RE.match(term.id):
            issues.append(f"{where}: id chỉ gồm chữ thường, số, gạch dưới")
        if term.id in seen_ids:
            issues.append(f"{where}: id trùng")
        seen_ids.add(term.id)
        for variant in term.en:
            words = tokens(variant)
            if not words or not variant.isascii():
                issues.append(f"{where}: cách viết tiếng Anh không hợp lệ: {variant!r}")
                continue
            if len(words) == 1 and not is_abbreviation(variant) and looks_vietnamese(words[0]):
                issues.append(
                    f"{where}: {variant!r} trùng một âm tiết tiếng Việt viết không dấu, "
                    "dễ khớp nhầm; viết dạng nhiều từ hoặc bỏ"
                )
            key = tuple(w.lower() for w in words)
            if key in owner and owner[key] != term.id:
                issues.append(f"{where}: {variant!r} đã thuộc mục {owner[key]}")
            owner.setdefault(key, term.id)
        texts = [s.vi for s in term.senses] + [s.when for s in term.senses] + term.not_
        for sense in term.senses:
            if not sense.vi.strip() or len(sense.vi) > MAX_VI:
                issues.append(f"{where}: nghĩa tiếng Việt phải có, tối đa {MAX_VI} ký tự")
            if len(sense.when) > MAX_VI:
                issues.append(f"{where}: 'when' tối đa {MAX_VI} ký tự")
        if len(term.senses) > 1 and any(not s.when.strip() for s in term.senses):
            issues.append(f"{where}: nhiều nghĩa thì nghĩa nào cũng phải có 'when'")
        for text in texts:
            if _MARKDOWN.search(text):
                issues.append(f"{where}: không dùng markdown, không xuống dòng: {text!r}")
            if _DOSE.search(text):
                issues.append(f"{where}: không ghi liều thuốc: {text!r}")
        if term.status == "approved":
            if not term.reviewer.strip():
                issues.append(f"{where}: đã duyệt thì phải có reviewer")
            elif term.reviewer.strip().lower() == term.author.strip().lower():
                issues.append(f"{where}: người duyệt phải khác người soạn")
    return issues


def parse(data: dict) -> Glossary:
    return Glossary.model_validate(data)


def load_file(path: Path | None = None) -> Glossary:
    return parse(json.loads((path or GLOSSARY_PATH).read_text(encoding="utf-8")))


# --- dò --------------------------------------------------------------------

@dataclass(frozen=True)
class _Entry:
    term: Term
    case_sensitive: tuple[str, ...] | None  # chữ gốc phải khớp đúng (viết tắt)


@dataclass(frozen=True)
class Index:
    version: str
    entries: dict[tuple[str, ...], tuple[_Entry, ...]]
    max_len: int


def build_index(glossary: Glossary, include_drafts: bool) -> Index:
    entries: dict[tuple[str, ...], list[_Entry]] = {}
    plurals: dict[tuple[str, ...], list[_Entry]] = {}
    for term in glossary.terms:
        if term.status != "approved" and not include_drafts:
            continue
        for variant in term.en:
            words = tokens(variant)
            if not words:
                continue
            key = tuple(w.lower() for w in words)
            if is_abbreviation(variant):
                entries.setdefault(key, []).append(_Entry(term, tuple(words)))
                continue
            entries.setdefault(key, []).append(_Entry(term, None))
            plural = key[:-1] + (_plural(key[-1]),)
            plurals.setdefault(plural, []).append(_Entry(term, None))
    for key, found in plurals.items():
        entries.setdefault(key, found)  # cách viết gốc của mục khác thắng dạng số nhiều
    max_len = max((len(k) for k in entries), default=0)
    return Index(glossary.version, {k: tuple(v) for k, v in entries.items()}, max_len)


@dataclass(frozen=True)
class Match:
    term: Term
    surface: str  # chữ người dùng gõ


def match(index: Index, text: str) -> list[Match]:
    """Các mục khớp trọn từ, cụm dài nhất trước, theo thứ tự xuất hiện, không trùng mục."""
    words = [(m.group(), m.start(), m.end()) for m in _WORD_RE.finditer(text)]
    lower = [w.lower() for w, _, _ in words]
    found: list[Match] = []
    seen: set[str] = set()
    i = 0
    while i < len(words):
        hit = None
        for n in range(min(index.max_len, len(words) - i), 0, -1):
            if not all(words[j][0].isascii() for j in range(i, i + n)):
                continue
            for entry in index.entries.get(tuple(lower[i : i + n]), ()):
                original = tuple(w for w, _, _ in words[i : i + n])
                if entry.case_sensitive is None or entry.case_sensitive == original:
                    hit = (entry, n)
                    break
            if hit:
                break
        if hit is None:
            i += 1
            continue
        entry, n = hit
        if entry.term.id not in seen:
            seen.add(entry.term.id)
            found.append(Match(entry.term, text[words[i][1] : words[i + n - 1][2]]))
        i += n
    return found


def render(matches: list[Match]) -> str:
    lines = [HEADER]
    for m in matches:
        senses = "; ".join(f"{s.vi} ({s.when})" if s.when else s.vi for s in m.term.senses)
        line = f"- {m.surface} → {senses}"
        if m.term.not_:
            line += "; không phải " + ", ".join(f'"{w}"' for w in m.term.not_)
        lines.append(line)
    return "\n".join(lines)


# --- dùng trong chat --------------------------------------------------------

@dataclass(frozen=True)
class Hints:
    text: str
    term_ids: tuple[str, ...]
    version: str


@lru_cache(maxsize=2)
def _index(include_drafts: bool) -> Index:
    glossary = load_file()
    issues = validate(glossary)
    if issues:
        # File trong repo đã qua test; tới đây là bị sửa tay sai. Không dùng mục nào.
        logger.error("glossary.json không hợp lệ, tắt bảng thuật ngữ: %s", issues[:5])
        metrics.incr("glossary_invalid")
        return Index(glossary.version, {}, 0)
    return build_index(glossary, include_drafts)


def hints_for(question: str) -> Hints | None:
    if not settings.glossary_enabled:
        return None
    try:
        index = _index(settings.glossary_include_drafts)
        matches = match(index, question)[: settings.glossary_max_terms]
        if not matches:
            return None
        metrics.incr("glossary_hints_added")
        metrics.incr("glossary_terms_matched", len(matches))
        return Hints(render(matches), tuple(m.term.id for m in matches), index.version)
    except Exception:
        metrics.incr("glossary_failed")
        logger.exception("Không dựng được khối thuật ngữ, trả lời không có bảng")
        return None
