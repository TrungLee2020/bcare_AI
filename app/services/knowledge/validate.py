"""Kiểm một bộ nội dung kho kiến thức (spec mục 7).

Dùng chung cho script import, script publish, loader và test. Trả về toàn bộ
lỗi, không dừng ở lỗi đầu tiên, để người soạn sửa một lần.

Bộ cần kiểm (`KnowledgeSet`) phải tự đủ: mọi red flag và nguồn mà một triệu
chứng trỏ tới phải nằm trong bộ. Script import ghép phần đang có trong DB với
phần mới trong file rồi mới gọi validate.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from app.services.facility import catalog
from app.services.input_filter import normalize
from app.services.knowledge.schemas import RedFlagContent, SourceRecord, SymptomContent

KNOWN_LICENSES = frozenset({
    "public-domain", "CC0-1.0", "OGL-3.0",
    "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-4.0", "CC-BY-NC-SA-4.0", "CC-BY-ND-4.0", "CC-BY-NC-ND-4.0",
    "vn-legal-doc", "proprietary",
})
# Được dịch / chuyển thể (use=adapted): cho dùng thương mại và cho tạo phái sinh.
# vn-legal-doc (tài liệu Bộ Y tế) chưa nằm đây: chờ pháp chế xác nhận (spec mục 9,
# câu 6). Cho tới lúc đó tài liệu Bộ Y tế chỉ dùng để tham khảo.
ADAPTABLE_LICENSES = frozenset({"public-domain", "CC0-1.0", "OGL-3.0", "CC-BY-4.0", "CC-BY-SA-4.0"})

RED_FLAG_ID = re.compile(r"^rf_[a-z0-9_]+$")
# Trên chữ đã normalize(). Chỉ bắt số đi với đơn vị thuốc; "3 ngày", "39 độ",
# "3 lần/ngày" (tiêu chảy) là tiêu chí đi khám, không phải liều.
_DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|ml|g|iu|vien|goi|ong|giot)\b")
_MARKDOWN = re.compile(r"[*`#\n]|\]\(|^\s*[-+>]\s")


@dataclass(frozen=True)
class Issue:
    kind: str  # symptom | red_flag | source
    key: str
    path: str  # vị trí trong content, vd "triage.escalations.0.urgency"; "" = cả item
    code: str
    message: str

    def __str__(self) -> str:
        where = f"{self.kind} {self.key}" + (f" · {self.path}" if self.path else "")
        return f"{where} · {self.code}: {self.message}"


@dataclass
class KnowledgeSet:
    symptoms: dict[str, dict] = field(default_factory=dict)
    red_flags: dict[str, dict] = field(default_factory=dict)
    sources: dict[str, dict] = field(default_factory=dict)


def validate(ks: KnowledgeSet) -> list[Issue]:
    issues: list[Issue] = []

    for sid, raw in ks.sources.items():
        if source := _parse(SourceRecord, raw, "source", sid, issues):
            _check_source(sid, source, issues)

    red_flags: dict[str, RedFlagContent] = {}
    for rid, raw in ks.red_flags.items():
        if not RED_FLAG_ID.match(rid):
            issues.append(Issue("red_flag", rid, "", "bad_red_flag_id", "id phải có dạng rf_<chữ thường, số, _>"))
        if rf := _parse(RedFlagContent, raw, "red_flag", rid, issues):
            red_flags[rid] = rf
            _check_red_flag(rid, rf, ks, issues)

    known_symptoms = catalog.all_symptoms()
    for key, raw in ks.symptoms.items():
        if key not in known_symptoms:
            issues.append(Issue(
                "symptom", key, "", "unknown_symptom",
                "key không có trong symptom_tags.json / extra_symptoms.json",
            ))
        if symptom := _parse(SymptomContent, raw, "symptom", key, issues):
            _check_symptom(key, symptom, ks, red_flags, issues)

    return issues


def _parse(model: type[BaseModel], raw: dict, kind: str, key: str, issues: list[Issue]):
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        for err in exc.errors():
            path = ".".join(str(part) for part in err["loc"])
            issues.append(Issue(kind, key, path, "schema", err["msg"]))
        return None


def _check_source(sid: str, source: SourceRecord, issues: list[Issue]) -> None:
    if source.license not in KNOWN_LICENSES:
        issues.append(Issue(
            "source", sid, "license", "unknown_license",
            f"license '{source.license}' không có trong danh sách: {', '.join(sorted(KNOWN_LICENSES))}",
        ))
    elif source.use == "adapted" and source.license not in ADAPTABLE_LICENSES:
        issues.append(Issue(
            "source", sid, "use", "license_not_adaptable",
            f"license '{source.license}' không cho dịch / chuyển thể; chỉ được dùng để tham khảo (use=reference)",
        ))


def _check_red_flag(rid: str, rf: RedFlagContent, ks: KnowledgeSet, issues: list[Issue]) -> None:
    def add(path: str, code: str, message: str) -> None:
        issues.append(Issue("red_flag", rid, path, code, message))

    if rf.emergency_kind is not None and rf.urgency != "emergency":
        add("emergency_kind", "kind_without_emergency", "emergency_kind chỉ dùng khi urgency là emergency")

    for i, keyword in enumerate(rf.keywords_unaccented):
        if normalize(keyword) != keyword:
            add(f"keywords_unaccented.{i}", "keyword_not_unaccented",
                f"'{keyword}' phải viết không dấu, chữ thường: '{normalize(keyword)}'")

    patterns = [re.compile(rf"\b{re.escape(normalize(k))}\b") for k in rf.keywords_unaccented]
    for i, phrase in enumerate(rf.test_phrases):
        if not any(p.search(normalize(phrase)) for p in patterns):
            add(f"test_phrases.{i}", "phrase_without_keyword",
                f"câu thử '{phrase}' không chứa từ khoá nào của red flag này")

    _check_sources("red_flag", rid, rf.sources, ks, issues)
    _check_text("red_flag", rid, [("text", rf.text)], issues, dose=False)


def _check_symptom(
    key: str, s: SymptomContent, ks: KnowledgeSet, red_flags: dict[str, RedFlagContent], issues: list[Issue]
) -> None:
    def add(path: str, code: str, message: str) -> None:
        issues.append(Issue("symptom", key, path, code, message))

    child = s.age_overrides.get("child")

    seen_rf: set[str] = set()
    rf_refs = [(f"triage.red_flags.{i}", rid, False) for i, rid in enumerate(s.triage.red_flags)]
    if child:
        rf_refs += [(f"age_overrides.child.red_flags_add.{i}", rid, True) for i, rid in enumerate(child.red_flags_add)]
    for path, rid, child_only in rf_refs:
        if rid in seen_rf:
            add(path, "duplicate_id", f"red flag '{rid}' bị liệt kê hai lần")
        seen_rf.add(rid)
        if rid not in ks.red_flags:
            add(path, "unknown_red_flag", f"red flag '{rid}' không có trong kho")
        elif child_only and rid in red_flags and "child" not in red_flags[rid].age_groups:
            add(path, "child_red_flag_age", f"red flag '{rid}' không áp dụng cho trẻ em (age_groups)")

    escalations = [(f"triage.escalations.{i}.id", e) for i, e in enumerate(s.triage.escalations)]
    if child:
        escalations += [(f"age_overrides.child.escalations_add.{i}.id", e) for i, e in enumerate(child.escalations_add)]
    _check_unique(((path, e.id) for path, e in escalations), add)
    _check_unique(((f"questions.{i}.id", q.id) for i, q in enumerate(s.questions)), add)

    # Câu hỏi dùng chung cho mọi nhóm tuổi: chỉ trỏ vào phần chung, và red flag
    # được trỏ tới phải áp dụng cho cả người lớn lẫn trẻ em.
    common_targets = set(s.triage.red_flags) | {e.id for e in s.triage.escalations}
    for qi, q in enumerate(s.questions):
        for oi, option in enumerate(q.options):
            target, path = option.leads_to, f"questions.{qi}.options.{oi}.leads_to"
            if target is None:
                continue
            if target not in common_targets:
                add(path, "dangling_leads_to",
                    f"'{target}' không phải red flag / escalation trong phần chung của triệu chứng")
            elif target in red_flags and set(red_flags[target].age_groups) != {"adult", "child"}:
                add(path, "leads_to_age", f"red flag '{target}' không áp dụng cho mọi nhóm tuổi")

    _check_sources("symptom", key, s.sources, ks, issues)

    texts = [(f"questions.{qi}.ask", q.ask) for qi, q in enumerate(s.questions)]
    texts += [(f"questions.{qi}.options.{oi}.label", o.label)
              for qi, q in enumerate(s.questions) for oi, o in enumerate(q.options)]
    texts += [(path.removesuffix(".id") + ".text", e.text) for path, e in escalations]
    _check_text("symptom", key, texts, issues, dose=False)
    advice = [(f"self_care.{i}", t) for i, t in enumerate(s.self_care)]
    advice += [(f"see_doctor_if.{i}", t) for i, t in enumerate(s.see_doctor_if)]
    _check_text("symptom", key, advice, issues, dose=True)


def _check_unique(items: Iterable[tuple[str, str]], add) -> None:
    seen: set[str] = set()
    for path, item_id in items:
        if item_id in seen:
            add(path, "duplicate_id", f"id '{item_id}' bị trùng")
        seen.add(item_id)


def _check_sources(kind: str, key: str, refs: list[str], ks: KnowledgeSet, issues: list[Issue]) -> None:
    for i, sid in enumerate(refs):
        if sid not in ks.sources:
            issues.append(Issue(kind, key, f"sources.{i}", "unknown_source", f"nguồn '{sid}' không có trong kho"))


def _check_text(kind: str, key: str, texts: list[tuple[str, str]], issues: list[Issue], *, dose: bool) -> None:
    for path, text in texts:
        if _MARKDOWN.search(text):
            issues.append(Issue(kind, key, path, "markdown", "chỉ dùng chữ thường, không markdown, không xuống dòng"))
        if dose and _DOSE.search(normalize(text)):
            issues.append(Issue(kind, key, path, "dose_in_text", "không ghi liều thuốc trong kho"))
