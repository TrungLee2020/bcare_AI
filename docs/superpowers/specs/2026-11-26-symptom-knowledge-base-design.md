# Kho kiến thức triệu chứng (Postgres) — thiết kế

Ngày: 2026-11-26. Trạng thái: nháp, chờ Product và bác sĩ chốt mục 9.

Liên quan: KAN-115 (gợi ý cơ sở khám, `docs/facility-suggest.md`), KAN-134 (giả định chuyên khoa, prompt v8/v9), KAN-132 (tài liệu y tế chính thống).

## 1. Mục tiêu và phạm vi

Bụt cần một kho kiến thức về triệu chứng **do bác sĩ viết và duyệt**, để khi tư vấn biết: dấu hiệu nào là nguy hiểm, mức độ khẩn, nên hỏi thêm gì, tự chăm sóc ở nhà thế nào cho an toàn. Hiện các thông tin này chỉ nằm rải rác trong prompt và trong trường `red_flag` / `note` của `symptom_specialty_map.json`.

| Hạng mục | Spec này |
|---|---|
| Bảng Postgres + migration `0005_knowledge_base` | Có |
| Soạn trên Google Sheet → script nhập vào DB → người duyệt publish | Có |
| Validator dùng chung cho import, publish, loader, test | Có |
| Loader nạp bản đã publish vào bộ nhớ (chưa nối vào luồng nào) | Có |
| Nối vào `/v1/chat` và `/v1/facility/suggest` | **Không**: spec riêng, khi đã có đủ triệu chứng được duyệt |
| Trang admin cho bác sĩ tự sửa | **Không**: giai đoạn sau, dùng lại đúng các bảng này |
| pgvector / RAG trên tài liệu dài | **Không**: xem mục 10 |
| Nội dung chuyên môn | **Không**: bác sĩ viết |

Kho **không** chứa chẩn đoán ("có thể bạn bị bệnh X") và **không** chứa liều thuốc, khớp phạm vi của prompt v9.

## 2. Nguồn dữ liệu và bản quyền

- **Không** crawl hay chép nội dung từ UpToDate, SurgicalCORE, WebSurg, ASVIDE hay các CSDL truy cập qua thư viện VinUni (AccessMedicine, ClinicalKey, Ovid). Điều khoản sử dụng hoặc license của các nguồn này cấm dùng cho sản phẩm thương mại, cấm sao chép hay tạo phái sinh. Tài khoản thư viện trường chỉ cấp cho cá nhân học tập.
- Nội dung do bác sĩ **tự viết bằng lời của mình** và ghi nguồn tham khảo. Kiến thức y khoa là sự thật nên không ai sở hữu; cách diễn đạt mới là thứ được bảo hộ.
- Nguồn tham khảo ưu tiên: NHS Health A–Z (OGL v3), MedlinePlus (phần lớn public domain), Hướng dẫn chẩn đoán và điều trị của Bộ Y tế, ICD-10 bản tiếng Việt của Bộ Y tế.
- Mỗi nguồn có `use`:
  - `reference`: chỉ tham khảo.
  - `adapted`: dịch hoặc chuyển thể từ nguồn. Chỉ được phép khi license cho dùng thương mại và cho tạo phái sinh; validator chặn license NC, ND hoặc độc quyền.
- Cần pháp chế xác nhận việc dùng tài liệu của Bộ Y tế (mục 9).

## 3. Khái niệm

- **Mức khẩn** (`urgency`), xếp từ cao xuống thấp: `emergency` (gọi 115 / đi cấp cứu ngay), `same_day` (khám trong hôm nay), `soon` (khám trong vài ngày), `routine` (đặt lịch khám thông thường), `self_care` (theo dõi tại nhà). Có nhiều triệu chứng thì lấy mức cao nhất. Danh sách 5 mức này chờ chốt (mục 9).
- **Red flag**: dấu hiệu nguy hiểm, viết một lần và dùng chung cho nhiều triệu chứng. Mức khẩn chỉ là `emergency` hoặc `same_day`. `emergency_kind` là một trong 4 kind app đang hỗ trợ (`stroke`, `chest_pain`, `breathing`, `head_injury`, khai báo ở `EMERGENCY_KINDS` trong `app/services/facility/interpret.py`) hoặc `null`.
- **Escalation**: dấu hiệu làm tăng mức khẩn, chỉ thuộc riêng một triệu chứng; mức khẩn là `same_day`, `soon` hoặc `routine`. Mọi dấu hiệu dẫn tới `emergency` **bắt buộc** khai báo thành red flag, vì red flag có câu thử (mục 7).
- **Câu hỏi làm rõ**: tối đa 3 câu cho mỗi triệu chứng, mỗi câu có 2–4 lựa chọn. Mỗi lựa chọn trỏ tới một red flag, một escalation hoặc `null`.
- **Nhóm tuổi**: `child` (≤ 16) và `adult`, giống `CHILD_MAX_AGE` trong `app/services/facility/catalog.py`.
- **Chuyên khoa không lưu trong kho.** Map triệu chứng → chuyên khoa vẫn chỉ nằm ở `symptom_specialty_map.json` (Product quản lý), để không có hai nơi cùng giữ một thông tin.
- **Tên triệu chứng không lưu trong kho.** Key và tên lấy từ `symptom_tags.json` (25 thẻ) và `extra_symptoms.json` (35 key bổ sung).

## 4. Schema DB (migration `0005_knowledge_base`)

Triệu chứng và red flag dùng chung một cặp bảng có phiên bản; nguồn tham khảo là bảng thường. Các cột mảng hoặc đối tượng dùng `JsonType` (JSONB trên Postgres, JSON trên SQLite) để test vẫn chạy trên SQLite như hiện nay.

### 4.1 `kb_items`: mỗi dòng là một triệu chứng hoặc một red flag

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `kind` | `String(16)` | `CHECK kind IN ('symptom','red_flag')` |
| `key` | `String(64)` | Key triệu chứng (vd `headache`) hoặc id red flag (vd `rf_thunderclap_headache`) |
| `published_version` | `Integer NULL` | Bản đang dùng. `NULL` = chưa publish hoặc đã gỡ |
| `published_at`, `published_by` | `DateTime(tz) NULL`, `String(128) NULL` | |
| `created_at`, `updated_at` | `DateTime(tz)` | `server_default=now()` |

Khoá chính `(kind, key)`.

### 4.2 `kb_item_versions`: mọi phiên bản, không ghi đè, không xoá

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `kind`, `key` | như trên | FK `(kind, key)` → `kb_items` |
| `version` | `Integer` | Tăng dần theo từng item, bắt đầu từ 1 |
| `content` | `JsonType` | Nội dung, cấu trúc ở mục 5 |
| `content_hash` | `String(64)` | sha256 của `content` đã chuẩn hoá; import gặp hash trùng bản mới nhất thì bỏ qua |
| `status` | `String(16)` | `CHECK status IN ('draft','approved','rejected')` |
| `author` | `String(128)` | Bác sĩ soạn |
| `reviewer`, `reviewed_at` | `String(128) NULL`, `DateTime(tz) NULL` | `CHECK status <> 'approved' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL)` |
| `origin` | `Text` | Nơi nhập: tên file xlsx, tab, dòng |
| `created_at` | `DateTime(tz)` | |

- Khoá chính `(kind, key, version)`.
- Trạng thái "đang dùng" nằm ở `kb_items.published_version`, không nằm ở `status`. Quay lại bản cũ chỉ cần đổi con trỏ này sang một bản `approved` khác. Gỡ item thì đặt con trỏ về `NULL`.

### 4.3 `kb_sources`

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | `String(64)` PK | vd `nhs_headaches`, `byt_hd_than_kinh_2023` |
| `title`, `url` | `Text` | |
| `license` | `String(32)` | vd `OGL-3.0`, `public-domain`, `CC-BY-4.0`, `CC-BY-NC-ND-4.0`, `vn-legal-doc`, `proprietary` |
| `use` | `String(16)` | `CHECK use IN ('reference','adapted')` |
| `accessed_at` | `Date` | |
| `created_at`, `updated_at` | `DateTime(tz)` | |

### 4.4 `kb_audit_log`

`id BigInteger PK`, `at DateTime(tz)`, `actor String(128)`, `action String(16)` (`import`, `approve`, `reject`, `publish`, `rollback`, `retire`), `kind`, `key`, `version Integer NULL`, `note Text NULL`. Chỉ thêm dòng, không sửa. Đây là căn cứ để trả lời "ai duyệt câu này, vào lúc nào".

Liên kết giữa triệu chứng với red flag và với nguồn nằm trong `content` (danh sách id), không làm bảng nối riêng. Ràng buộc tham chiếu do validator và bước publish kiểm tra (mục 6, 7). Đổi lại, DB không có FK cho các liên kết này.

## 5. Cấu trúc `content`

Định nghĩa bằng Pydantic (`extra="forbid"`) trong `app/services/knowledge/schemas.py`. Văn bản là tiếng Việt thuần, không markdown.

### 5.1 Red flag

```json
{
  "text": "Đau đầu đột ngột, dữ dội nhất từ trước tới giờ",
  "urgency": "emergency",
  "emergency_kind": "stroke",
  "age_groups": ["adult", "child"],
  "keywords_unaccented": ["dau dau du doi dot ngot", "dau nhu bua bo"],
  "test_phrases": ["tự nhiên đau đầu như búa bổ, chưa bao giờ đau vậy"],
  "sources": ["nhs_headaches"]
}
```

Giới hạn: `text` ≤ 200 ký tự; `keywords_unaccented` 1–20 cụm, đã bỏ dấu (`normalize(k) == k`, dùng `normalize` trong `app/services/input_filter.py`); `test_phrases` 1–10 câu.

### 5.2 Triệu chứng

```json
{
  "triage": {
    "red_flags": ["rf_thunderclap_headache", "rf_stroke_signs"],
    "escalations": [
      { "id": "esc_progressive", "text": "Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng", "urgency": "same_day" }
    ],
    "default_urgency": "self_care"
  },
  "questions": [
    {
      "id": "q_onset",
      "ask": "Cơn đau đến đột ngột hay tăng dần?",
      "options": [
        { "label": "Đột ngột, dữ dội", "leads_to": "rf_thunderclap_headache" },
        { "label": "Tăng dần vài ngày", "leads_to": "esc_progressive" },
        { "label": "Âm ỉ, thỉnh thoảng", "leads_to": null }
      ]
    }
  ],
  "self_care": ["Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng", "Uống đủ nước, ngủ đủ giấc"],
  "see_doctor_if": ["Không đỡ sau 3 ngày tự chăm sóc"],
  "age_overrides": {
    "child": { "red_flags_add": ["rf_child_lethargy"], "escalations_add": [], "default_urgency": "soon" }
  },
  "sources": ["nhs_headaches", "medlineplus_headache"]
}
```

(Nội dung chỉ để minh hoạ cấu trúc, chưa qua bác sĩ.)

Giới hạn: `escalations` ≤ 8 mục; `questions` ≤ 3; `self_care` và `see_doctor_if` mỗi danh sách ≤ 6 mục, mỗi mục ≤ 200 ký tự. `age_overrides` chỉ ghi phần khác so với người lớn: `*_add` thì cộng thêm, `default_urgency` thì thay thế.

## 6. Soạn, nhập, publish

```
Google Sheet (bác sĩ soạn) → tải về .xlsx
  → scripts/kb_import.py   validate; ghi bản mới trạng thái draft
  → scripts/kb_publish.py  người duyệt: approve + publish / reject / rollback / retire
  → loader trong service   nạp bản đang publish vào bộ nhớ
```

**Mẫu Sheet**: 5 tab `symptoms`, `red_flags`, `symptom_links` (red flag và escalation của từng triệu chứng, theo nhóm tuổi), `questions` (mỗi dòng một lựa chọn), `sources`. Tên cột định nghĩa ở `COLUMNS` trong `app/services/knowledge/sheet.py`. Các cột key, urgency, emergency_kind, age_group, license, use có dropdown. File mẫu sinh bằng `python -m scripts.kb_template kb_mau.xlsx`, kèm tab `huong_dan` (cách soạn) và `danh_muc` (60 key triệu chứng, license). Không lưu file mẫu trong repo để danh mục key luôn khớp `symptom_tags.json` / `extra_symptoms.json`.

- Ô danh sách (từ khoá, câu thử, tự chăm sóc, nguồn): các mục cách nhau bằng `;` hoặc xuống dòng.
- `red_flags.age_groups`: `all` / `adult` / `child`. `symptom_links.age_group`: `all` / `child` (để trống = `all`).
- Cột thêm (ghi chú của bác sĩ) và tab khác bị bỏ qua.
- Lỗi được báo theo ô gốc (`symptom_links!3`), kể cả lỗi validate. Lỗi nằm ở item chỉ có trong DB thì ghi `DB`.

**`kb_import.py --xlsx <file> [--dry-run]`**
- Đọc file `.xlsx` tải về, không gọi Google API, nên không phải giữ credential trên server.
- Ráp các dòng thành `content` theo từng item rồi validate **toàn bộ** (mục 7). Có lỗi thì in danh sách lỗi kèm tab và dòng, **không ghi gì vào DB**.
- Hợp lệ: upsert `kb_sources`; với mỗi item có `content_hash` khác bản mới nhất thì thêm một bản `draft` mới và ghi audit `import`. Chạy lại cùng một file thì không sinh bản mới.
- In bảng tóm tắt: item nào có bản mới, và diff của bản đó so với bản đang publish.

**`kb_publish.py`**
- `approve --kind --key --version --reviewer`: validate lại. Từ chối nếu `reviewer` trùng `author`, hoặc nếu triệu chứng trỏ tới red flag chưa publish. Đặt `approved`, gán `published_version`, ghi audit `approve` và `publish`.
- `reject --kind --key --version --reviewer --note`.
- `rollback --kind --key --version`: chỉ quay về một bản `approved`.
- `retire --kind --key`: từ chối gỡ red flag đang được một triệu chứng đã publish tham chiếu.
- Giai đoạn này chạy bằng `docker compose exec app python -m scripts.kb_publish …`, chưa có HTTP endpoint.

## 7. Validator (`app/services/knowledge/validate.py`)

Một hàm dùng chung cho import, publish, loader và pytest. Trả về danh sách lỗi; không ném lỗi ở lỗi đầu tiên.

- Key triệu chứng thuộc 60 key trong `symptom_tags.json` và `extra_symptoms.json`. Id red flag khớp `^rf_[a-z0-9_]+$`. Id escalation và câu hỏi không trùng nhau trong cùng một triệu chứng.
- `leads_to` trỏ tới red flag hoặc escalation trong **phần chung** của chính triệu chứng đó, không trỏ vào phần chỉ có trong `age_overrides`. Câu hỏi dùng chung cho mọi nhóm tuổi, nên red flag được trỏ tới phải áp dụng cho cả `adult` lẫn `child`.
- Red flag thêm riêng cho trẻ (`red_flags_add`) phải có `child` trong `age_groups`.
- `urgency` thuộc enum. Escalation và `default_urgency` không được là `emergency`. Red flag chỉ được là `emergency` hoặc `same_day`.
- `emergency_kind` thuộc `EMERGENCY_KINDS` hoặc `null`, và chỉ khác `null` khi `urgency` là `emergency`.
- Mỗi câu trong `test_phrases`, sau khi `normalize`, chứa ít nhất một cụm trong `keywords_unaccented` của chính red flag đó. Khi kho được nối vào bước dò cấp cứu (spec sau), test sẽ chạy các câu này qua bộ dò thật.
- Mọi id nguồn đều tồn tại; mỗi item có ít nhất một nguồn. `license` phải nằm trong danh sách đã biết (`KNOWN_LICENSES` trong `validate.py`), để gõ sai không lọt qua. Nguồn `adapted` chỉ được dùng license cho thương mại và cho phái sinh (`ADAPTABLE_LICENSES`). `vn-legal-doc` chưa nằm trong danh sách này cho tới khi pháp chế xác nhận (mục 9, câu 6).
- Không có liều thuốc trong `self_care` và `see_doctor_if`: chặn số đi với đơn vị thuốc (`mg`, `mcg`, `ml`, `g`, `IU`, `viên`, `gói`, `ống`, `giọt`). Không chặn `lần/ngày`, vì "tiêu chảy hơn 3 lần/ngày" là tiêu chí đi khám chứ không phải liều.
- Không có markdown, và độ dài nằm trong giới hạn ở mục 5.

## 8. Loader (`app/services/knowledge/store.py`)

- Làm mới kiểu "lười", giống `app/services/facility/facilities.py`: lượt đọc đầu tiên sau khi snapshot quá `KB_REFRESH_SECONDS` (mặc định 300) thì đọc lại toàn bộ bản đang publish, validate, dựng snapshot bất biến. Không có tác vụ nền, không phải sửa `lifespan`.
- Item không hợp lệ thì bị bỏ riêng item đó, lặp cho tới khi phần còn lại hợp lệ với nhau (bỏ red flag thì kéo theo triệu chứng trỏ tới nó). Mỗi item bị bỏ: log `kb_item_skipped kind=… key=… reason=…` và metric `kb_item_skipped`.
- Đọc DB lỗi thì giữ snapshot cũ và thử lại sau một chu kỳ; log và metric `kb_refresh_failed`. Lần đầu đã lỗi thì kho rỗng. Loader không bao giờ ném lỗi ra người gọi.
- API: `get_symptom(key, age_group) -> SymptomKnowledge | None` (đã gộp `age_overrides`, đã lọc red flag theo `age_groups`, đã thay id red flag và nguồn bằng nội dung) và `get()` trả snapshot. `Snapshot.version` là id lớn nhất trong `kb_audit_log` lúc đọc: mọi approve / rollback / retire đều thêm một dòng, nên giá trị này cho biết đang dùng trạng thái nào. (Không dùng `max(published_at)` vì retire xoá `published_at`.)
- Cờ `KB_ENABLED` (mặc định `false`): tắt thì không đọc DB, mọi tra cứu trả `None`. Spec này chưa có luồng nào gọi loader.
- Làm mới ngay khi publish (qua Redis pub/sub) để sau; trễ 5 phút là chấp nhận được.

## 9. Cần chốt

| # | Câu hỏi | Ai chốt | Đề xuất |
|---|---|---|---|
| 1 | 5 mức khẩn hay gộp còn 3 (cấp cứu / đi khám / theo dõi)? | Product + bác sĩ | 5 mức. Đổi sau chỉ cần migration sửa `CHECK` và sửa enum |
| 2 | `self_care` có được nhắc thuốc không kê đơn không? | Bác sĩ | Không, chỉ biện pháp không dùng thuốc; validator chặn liều |
| 3 | Thêm nhóm phụ nữ có thai, trẻ < 3 tháng, người ≥ 65 tuổi? | Bác sĩ | Giai đoạn 1 chỉ `child` / `adult`; thêm nhóm sau bằng cách mở rộng enum `age_groups` |
| 4 | Ai soạn, ai duyệt? Bắt buộc người duyệt khác người soạn? | Product | Có, bắt buộc khác người |
| 5 | Red flag cấp cứu ngoài 4 kind hiện có (sốc phản vệ, sốt xuất huyết có dấu hiệu cảnh báo, ý định tự hại…) | Team App | App thêm kind mới, vd `other` hoặc kind riêng. Đặt yêu cầu trên ticket cho team App |
| 6 | Dùng tài liệu Bộ Y tế làm nguồn `adapted` | Pháp chế | Theo Điều 15 Luật SHTT, văn bản hành chính không thuộc phạm vi bảo hộ quyền tác giả; cần xác nhận |
| 7 | Phạm vi đợt đầu | Product | 25 thẻ của app, rồi tới các key bổ sung xuất hiện nhiều trong log `facility_unmapped` |

## 10. Rủi ro và ghi chú

- **Nội dung không nằm trong git.** DB là nguồn đúng duy nhất, nên các bảng `kb_*` phải nằm trong lịch backup Postgres. Lịch sử thay đổi xem qua `kb_item_versions` và `kb_audit_log`.
- **pgvector để sau.** Image `postgres:16-alpine` hiện tại không có pgvector. Khi cần (vd tìm trong tài liệu dài của KAN-132) thì đổi sang `pgvector/pgvector:pg16`, cùng Postgres 16 nên dùng được với dữ liệu đang có, nhưng phải thử trên staging trước. Cột vector đặt ở bảng riêng `kb_chunks`, tạo bằng migration chỉ chạy trên Postgres. Kho triệu chứng vẫn tra theo key: tìm theo độ tương đồng có thể lấy nhầm đoạn và dẫn tới sai mức khẩn.
- **Trùng lặp với `symptom_specialty_map.json`.** Trường `red_flag` dạng chữ trong file này sẽ được thay bằng red flag của kho khi nối vào gợi ý cơ sở (spec sau). Cho tới lúc đó, hai nơi có thể lệch nhau.

## 11. Kiểm thử

- Migration: `tests/test_migrations.py` hiện so model với revision, nên tự phủ các bảng mới. Thêm case chạy `0004 → 0005` trên DB có sẵn dữ liệu chat.
- Validator: mỗi quy tắc ở mục 7 có ít nhất một case sai và một case đúng.
- Import: chạy hai lần cùng một file không sinh bản mới; file có lỗi thì báo đúng tab và dòng, DB không đổi; dry-run không ghi gì.
- Publish: từ chối người duyệt trùng người soạn; từ chối triệu chứng trỏ tới red flag chưa publish; rollback chỉ về bản `approved`; retire red flag đang được tham chiếu thì bị từ chối; mỗi thao tác có dòng audit.
- Loader: chỉ nạp bản đang publish; item hỏng bị bỏ riêng; đọc DB lỗi thì giữ snapshot cũ; `age_overrides` gộp đúng cho `child`.

## 12. Các bước tiếp theo

1. Model SQLAlchemy và migration `0005_knowledge_base`.
2. `schemas.py` và `validate.py`, cùng test.
3. `kb_import.py`, `kb_publish.py`, script sinh file mẫu `.xlsx`.
4. `store.py` (loader), sau cờ `KB_ENABLED`.
5. Spec riêng: nối kho vào `/v1/chat` (prompt) và `/v1/facility/suggest` (trường `urgency`, red flag thay cho phần dò bằng regex).
