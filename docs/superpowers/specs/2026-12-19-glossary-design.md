# Bảng thuật ngữ Anh–Việt cho chat — thiết kế

Ngày: 2026-12-19. Tiếp nối `2026-12-17-prompt-v10-design.md` (từ tiếng Anh theo nghĩa y khoa) và `2026-12-19-medical-sources-research.md` (bước 1).

## 1. Vấn đề và mục tiêu

Prompt v10 có bảng tra cố định khoảng 90 từ. Model nhỏ (`gpt-5.4-nano`, đang chạy cho câu thứ 2 trở đi) vẫn lặp lại từ tiếng Anh sau lần giải thích đầu (9/40 câu) và trong câu hỏi gợi ý (10/40); bảng trong prompt không mở rộng được lên hàng trăm, hàng nghìn từ (tốn token ở mọi lượt).

Mục tiêu: một bảng thuật ngữ **đã duyệt**, code dò các từ tiếng Anh có trong câu đang hỏi và chỉ đưa đúng các mục đó vào prompt. Không gọi thêm model.

| Hạng mục | Spec này |
|---|---|
| File dữ liệu `app/glossary_data/glossary.json` + validator | Có |
| Dò từ tiếng Anh trong câu hỏi, chèn khối `<term_hints>` | Có |
| Script: ứng viên từ MedlinePlus XML → xlsx (kèm bản dịch nháp do model đề xuất) → người duyệt → nhập lại JSON | Có |
| Dò trong chữ đọc từ ảnh (`document_data`) | Không: khối đó dài, nhiều từ; làm sau nếu cần |
| Bỏ bảng tra trong prompt v10 | Không: giữ cho tới khi bảng thuật ngữ đủ mục đã duyệt |

## 2. Dữ liệu

`app/glossary_data/glossary.json` (chọn file trong repo thay vì bảng DB như kho triệu chứng: vài trăm mục, ít đổi, lịch sử git và PR là nhật ký duyệt):

```json
{
  "version": "2026-12-19",
  "terms": [
    {
      "id": "positive",
      "en": ["positive"],
      "senses": [{"vi": "dương tính", "when": "kết quả xét nghiệm"}],
      "not": ["tích cực"],
      "domain": "test",
      "sources": ["curated"],
      "status": "approved",
      "author": "…",
      "reviewer": "…"
    }
  ]
}
```

- `en`: các cách viết tiếng Anh (tên khác, viết tắt, có gạch nối). Không phân biệt hoa thường, trừ mục viết hoa toàn bộ (viết tắt: `ICU`, `CT`, `ER`) thì phải khớp đúng chữ hoa.
- `senses`: 1–3 nghĩa; `when` để trống khi chỉ có một nghĩa. Ví dụ `discharge`: "dịch tiết, khí hư" (vùng kín, vết thương, tai) và "xuất viện" (rời bệnh viện).
- `not`: nghĩa đời thường dễ dịch nhầm ("tích cực", "nhanh", "quét").
- `domain`: `disease` | `symptom` | `test` | `imaging` | `drug` | `hospital` | `insurance` | `general`.
- `sources`: `curated` (bCare tự soạn) hoặc `medlineplus:<topic id>`.
- `status`: `draft` | `approved`. Chat chỉ dùng mục `approved`. Duyệt: `reviewer` khác `author`; thuật ngữ y khoa do bác sĩ duyệt, thuật ngữ bảo hiểm do bên bảo hiểm duyệt.

Validator (`app/services/glossary.py`, dùng cho loader, script nhập và pytest):
- `id` khớp `^[a-z0-9_]+$`, không trùng. Một cách viết `en` (sau chuẩn hoá) chỉ thuộc một mục.
- Mục một từ không viết hoa toàn bộ thì không được là một âm tiết tiếng Việt viết không dấu ("lung" = "lưng", "can" = "cần"): câu gõ không dấu sẽ khớp nhầm. Muốn giữ thì viết dạng nhiều từ ("lung cancer").
- `vi` 1–80 ký tự, `when` ≤ 80, không markdown, không số kèm đơn vị thuốc (mg, ml, viên…).
- `approved` thì phải có `reviewer` khác `author`.

## 3. Dò và chèn vào prompt

- Chỉ dò **câu đang hỏi**. Tách từ `[A-Za-z0-9]+`, khớp cụm dài nhất trước, khớp trọn từ. Tự nhận số nhiều tiếng Anh của từ cuối (`tests`, `deductibles`).
- Tối đa `GLOSSARY_MAX_TERMS` mục (mặc định 8), theo thứ tự xuất hiện.
- Khối dựng bằng code, một dòng mỗi mục:

```
Nghĩa của các từ tiếng Anh trong câu hỏi, hiểu theo y khoa và bảo hiểm:
- positive → dương tính (kết quả xét nghiệm); không phải "tích cực"
- stroke, CVA → đột quỵ (tai biến mạch máu não)
```

- Message **role `system`** riêng, đặt ngay trước câu hỏi cuối, bọc `fence("term_hints", …)` (giống cách spec nối kho triệu chứng đặt `<symptom_knowledge>`): nội dung đáng tin (đã duyệt), và để phần đầu prompt không đổi giữa các lượt (prompt caching). `term_hints` thêm vào `RESERVED_TAGS`.
- Prompt v10, mục "Cách đọc phần dữ liệu", thêm `<term_hints>` (v10 chưa chạy trên server nên sửa tại chỗ).
- Lỗi khi dò/dựng khối thì log `glossary_failed`, trả lời như không có bảng. Metric `glossary_hints_added`, `glossary_terms_matched`.

## 4. Quy trình soạn và duyệt

```
python -m scripts.glossary export --out glossary_review.xlsx [--medlineplus mplus_topics.xml] [--draft-vi]
  → bác sĩ / bên bảo hiểm sửa cột vi, when, not; điền reviewer, đổi status
python -m scripts.glossary import --xlsx glossary_review.xlsx [--dry-run]
  → validate toàn bộ; có lỗi thì in theo dòng, không ghi gì; hợp lệ thì ghi glossary.json
```

- `export` ghi các mục đang có, cộng ứng viên từ MedlinePlus Health Topics XML (tiêu đề + "also called", tiếng Anh, public domain) chưa có trong bảng, trạng thái `draft`, kèm đường dẫn MedlinePlus để người duyệt đọc.
- `--draft-vi`: gọi model (`OPENAI_MODEL_FIRST`) đề xuất tên tiếng Việt cho ứng viên, ghi ở cột `vi`, trạng thái vẫn `draft`. Chỉ gửi tên tiếng Anh công khai của MedlinePlus, không có dữ liệu người dùng.
- `import` giữ nguyên thứ tự, ghi `version` = ngày nhập.

## 5. Dữ liệu khởi đầu

Bảng tra trong prompt v10 (khoảng 90 từ: xét nghiệm, bệnh, bệnh viện, bảo hiểm, từ thông thường) chuyển thành mục `curated`, trạng thái `draft`, chờ duyệt. Ứng viên MedlinePlus tạo bằng script khi người duyệt sẵn sàng.

## 6. Cấu hình

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GLOSSARY_ENABLED` | `false` | Bật dò và chèn khối gợi ý |
| `GLOSSARY_INCLUDE_DRAFTS` | `false` | Dùng cả mục `draft`. Chỉ để đo trên máy dev, không bật trên server |
| `GLOSSARY_MAX_TERMS` | `8` | Số mục tối đa trong một khối |

## 7. Kết quả đo (2026-12-19, `gpt-5.4-nano`, prompt v10, dùng cả mục nháp)

**Từ đã có trong bảng tra của prompt v10** (20 câu ×2, bộ đo của v10): đúng nghĩa 39/40 cả khi bật lẫn tắt; lặp từ tiếng Anh quá một lần 9 → 6; câu hỏi gợi ý còn từ tiếng Anh 10 → 12 (dao động). Không câu nào bị chặn. Ít khác biệt: prompt đã có sẵn các từ này.

**Từ không có trong prompt** (12 câu ×3, từ MedlinePlus: amblyopia, angina, abscess, anaphylaxis, ALS, acne, chest cold, angioplasty, aneurysm, Addison disease, anemia, acoustic neuroma; nghĩa do model dịch nháp, chưa duyệt):

| | Tắt bảng | Bật bảng |
|---|---|---|
| Dùng đúng thuật ngữ tiếng Việt | 21/36 | 33/36 |
| Câu trả lời còn từ tiếng Anh | 26/36 | 18/36 |
| Lặp từ tiếng Anh quá một lần | 4/36 | 0/36 |
| Câu hỏi gợi ý còn từ tiếng Anh | 5/36 | 3/36 |
| Bị chặn | 0 | 0 |

3 câu còn trượt khi bật: 2 câu giữ viết tắt "ALS" (prompt cho giữ viết tắt hay gặp), 1 câu thiếu máu không nêu tên bệnh nhưng đúng nghĩa.

**Ứng viên MedlinePlus**: 1.013 chủ đề chưa có trong bảng; model dịch nháp được 1.082/1.085 dòng của file duyệt (2 phút 13 giây). Người duyệt cần xoá các tên quá chung trong "also called" (vd "Drinking", "Crabs", "Anatomy"): chúng sẽ khớp cả câu không nói về bệnh.

## 8. Còn mở

1. Ai duyệt: bác sĩ nào cho thuật ngữ y khoa, ai bên bảo hiểm cho thuật ngữ bảo hiểm.
2. Thứ tự duyệt ứng viên MedlinePlus (1.017 chủ đề): theo nhóm bệnh thường gặp trước.
