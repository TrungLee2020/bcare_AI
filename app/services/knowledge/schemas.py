"""Cấu trúc `content` của từng item trong kho (spec mục 5) và của một nguồn.

Ở đây chỉ kiểm từng item riêng lẻ: kiểu, giá trị cho phép, độ dài. Kiểm chéo
giữa các item (red flag có tồn tại không, leads_to trỏ đúng chỗ không, license…)
nằm ở validate.py.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.facility.interpret import EMERGENCY_KINDS

# Từ cao xuống thấp. Nhiều triệu chứng thì lấy mức cao nhất.
URGENCY_LEVELS = ("emergency", "same_day", "soon", "routine", "self_care")
AGE_GROUPS = ("adult", "child")

RedFlagUrgency = Literal["emergency", "same_day"]
# Mọi dấu hiệu dẫn tới cấp cứu phải là red flag (có câu thử), nên escalation và
# mức mặc định của triệu chứng không được là emergency.
EscalationUrgency = Literal["same_day", "soon", "routine"]
DefaultUrgency = Literal["same_day", "soon", "routine", "self_care"]
AgeGroup = Literal["adult", "child"]
# 4 kind app đang hiển thị được (docs/facility-suggest.md mục 3.4).
EmergencyKind = Literal[EMERGENCY_KINDS]

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
ItemRef = Annotated[str, StringConstraints(min_length=1, max_length=64)]
EscalationId = Annotated[str, StringConstraints(pattern=r"^esc_[a-z0-9_]+$", max_length=64)]
QuestionId = Annotated[str, StringConstraints(pattern=r"^q_[a-z0-9_]+$", max_length=64)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RedFlagContent(_Model):
    text: Text
    urgency: RedFlagUrgency
    emergency_kind: EmergencyKind | None
    age_groups: list[AgeGroup] = Field(min_length=1, max_length=2)
    # Viết sẵn ở dạng normalize() (bỏ dấu, chữ thường), khớp trọn từ.
    keywords_unaccented: list[Keyword] = Field(min_length=1, max_length=20)
    test_phrases: list[Phrase] = Field(min_length=1, max_length=10)
    sources: list[ItemRef] = Field(min_length=1)


class Escalation(_Model):
    id: EscalationId
    text: Text
    urgency: EscalationUrgency


class Option(_Model):
    label: Label
    # id một red flag hoặc escalation trong phần chung của triệu chứng; None = không đổi mức khẩn.
    leads_to: ItemRef | None


class Question(_Model):
    id: QuestionId
    ask: Text
    options: list[Option] = Field(min_length=2, max_length=4)


class Triage(_Model):
    red_flags: list[ItemRef] = Field(max_length=20)
    escalations: list[Escalation] = Field(max_length=8)
    default_urgency: DefaultUrgency


class AgeOverride(_Model):
    """Chỉ ghi phần khác so với người lớn: *_add cộng thêm, default_urgency thay thế."""

    red_flags_add: list[ItemRef] = Field(default_factory=list, max_length=20)
    escalations_add: list[Escalation] = Field(default_factory=list, max_length=8)
    default_urgency: DefaultUrgency | None = None


class SymptomContent(_Model):
    triage: Triage
    questions: list[Question] = Field(max_length=3)
    self_care: list[Text] = Field(max_length=6)
    see_doctor_if: list[Text] = Field(max_length=6)
    # Phần chung áp dụng cho người lớn; trẻ em = phần chung + override.
    age_overrides: dict[Literal["child"], AgeOverride] = Field(default_factory=dict)
    sources: list[ItemRef] = Field(min_length=1)


class SourceRecord(_Model):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    url: Annotated[str, StringConstraints(pattern=r"^https?://\S+$", max_length=2000)]
    license: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    use: Literal["reference", "adapted"]
    accessed_at: date
