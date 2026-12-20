"""Bộ nội dung kho mẫu dùng chung cho test: hợp lệ, có 1 nguồn, 2 red flag
(một cho mọi nhóm tuổi, một chỉ cho trẻ em) và triệu chứng headache."""

from app.services.knowledge import store
from app.services.knowledge.validate import KnowledgeSet


def kset() -> KnowledgeSet:
    return KnowledgeSet(
        symptoms={
            "headache": {
                "triage": {
                    "red_flags": ["rf_thunderclap_headache"],
                    "escalations": [
                        {"id": "esc_progressive", "text": "Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng",
                         "urgency": "same_day"},
                    ],
                    "default_urgency": "self_care",
                },
                "questions": [
                    {
                        "id": "q_onset",
                        "ask": "Cơn đau đến đột ngột hay tăng dần?",
                        "options": [
                            {"label": "Đột ngột, dữ dội", "leads_to": "rf_thunderclap_headache"},
                            {"label": "Tăng dần vài ngày", "leads_to": "esc_progressive"},
                            {"label": "Âm ỉ, thỉnh thoảng", "leads_to": None},
                        ],
                    }
                ],
                "self_care": ["Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng"],
                "see_doctor_if": ["Không đỡ sau 3 ngày tự chăm sóc"],
                "age_overrides": {
                    "child": {"red_flags_add": ["rf_child_lethargy"], "escalations_add": [],
                              "default_urgency": "soon"},
                },
                "sources": ["nhs_headaches"],
            }
        },
        red_flags={
            "rf_thunderclap_headache": {
                "text": "Đau đầu đột ngột, dữ dội nhất từ trước tới giờ",
                "urgency": "emergency",
                "emergency_kind": "stroke",
                "age_groups": ["adult", "child"],
                "keywords_unaccented": ["dau dau du doi dot ngot", "dau nhu bua bo"],
                "test_phrases": ["Tự nhiên đau đầu như búa bổ, chưa bao giờ đau vậy"],
                "sources": ["nhs_headaches"],
            },
            "rf_child_lethargy": {
                "text": "Trẻ li bì, khó đánh thức",
                "urgency": "emergency",
                "emergency_kind": None,
                "age_groups": ["child"],
                "keywords_unaccented": ["li bi", "kho danh thuc"],
                "test_phrases": ["bé nhà mình li bì cả buổi"],
                "sources": ["nhs_headaches"],
            },
        },
        sources={
            "nhs_headaches": {
                "title": "Headaches – NHS",
                "url": "https://www.nhs.uk/conditions/headaches/",
                "license": "OGL-3.0",
                "use": "reference",
                "accessed_at": "2026-11-20",
            }
        },
    )


def snapshot(ks: KnowledgeSet, version: str = "7") -> store.Snapshot:
    """Snapshot như loader dựng từ bản đang publish, không cần DB."""
    contents = {("symptom", k): c for k, c in ks.symptoms.items()}
    contents.update({("red_flag", k): c for k, c in ks.red_flags.items()})
    return store.build(contents, ks.sources, version)
