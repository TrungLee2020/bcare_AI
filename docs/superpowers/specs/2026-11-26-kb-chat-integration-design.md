# Nối kho kiến thức triệu chứng vào `/v1/chat` — thiết kế

Ngày: 2026-11-26. Trạng thái: đã làm và đo (mục 8.1), tắt sẵn bằng cờ; chờ Product và bác sĩ chốt mục 9 và duyệt nội dung kho.

Cập nhật 2026-12-20: prompt v10 đã dùng cho việc trả lời Markdown và từ tiếng Anh (`2026-12-17-prompt-v10-design.md`), nên phần kho kiến thức nằm ở **`system_v11`** = v10 + mục mới. Các chỗ ghi v9 / v10 bên dưới đã đổi theo.

Tiếp nối `2026-11-26-symptom-knowledge-base-design.md` (kho, import / publish, loader `app/services/knowledge/store.py`). Liên quan: prompt v9 (`2026-11-10-prompt-v9-design.md`), KAN-115 (dò triệu chứng bằng chữ trong `catalog.literal_matches`).

## 1. Mục tiêu và phạm vi

Khi người dùng hỏi về một triệu chứng đã có trong kho, Bụt trả lời dựa trên nội dung bác sĩ đã duyệt: dấu hiệu nguy hiểm cần hỏi hoặc cảnh báo, mức độ khẩn, câu hỏi làm rõ, cách tự chăm sóc. Không có trong kho thì trả lời như prompt v10.

| Hạng mục | Spec này |
|---|---|
| Nhận ra triệu chứng trong câu hỏi bằng code, không gọi thêm model | Có |
| Đưa nội dung đã duyệt vào prompt; prompt `system_v11` hướng dẫn cách dùng | Có |
| Code bảo đảm red flag khớp câu hỏi thì có câu cấp cứu / `should_see_doctor` | Có |
| Ghi lại câu trả lời dựa trên bản kho nào (meta của lượt chat) | Có |
| Đổi hợp đồng API với App | **Không**: response cho App giữ nguyên |
| Nối vào `/v1/facility/suggest` (trường `urgency`, red flag thay regex cấp cứu) | **Không**: spec riêng |
| Lọc theo tuổi hồ sơ trong chat | **Không**: chat chưa có tuổi (mục 3.3) |

## 2. Luồng

Trong `answering.answer_question`, sau bước lọc input, trước khi gọi model:

1. **Nhận ra triệu chứng** (mục 3.1) trong câu đang hỏi, bổ sung từ 2 câu hỏi gần nhất của phiên.
2. **Dò red flag** (mục 3.2) trong câu đang hỏi, trên mọi red flag đang publish.
3. **Dựng khối kiến thức** (mục 4) cho tối đa `KB_CHAT_MAX_SYMPTOMS` triệu chứng, tổng không quá `KB_CHAT_MAX_CHARS` ký tự.
4. Gọi model với khối này đặt ngay trước câu hỏi (mục 4.2).
5. Sau khi câu trả lời qua validate: red flag khớp thì **code** bảo đảm câu cấp cứu và `should_see_doctor` (mục 5).
6. Ghi `kb` vào meta của lượt trả lời (mục 6).

Mọi bước của kho đều không được làm hỏng lượt chat. Kho tắt, rỗng hay lỗi thì không có khối kiến thức, Bụt trả lời như cũ. Loader đã bảo đảm không ném lỗi; phần dựng khối bọc thêm `try/except`, lỗi thì log `kb_chat_failed` và bỏ qua.

## 3. Nhận ra triệu chứng và red flag

### 3.1 Triệu chứng

- Dùng `catalog.literal_matches(text)`, đúng bộ dò mà `/v1/facility/suggest` đang dùng: khớp trọn tên và từ đồng nghĩa trong `symptom_tags.json` / `extra_symptoms.json`, hiểu phủ định trong cùng vế câu ("không sốt nhưng ho" chỉ nhận ho), câu gõ không dấu thì bỏ cụm một từ. **Không gọi thêm model**: không tăng chi phí và độ trễ.
- Thứ tự lấy: các key trong câu đang hỏi, rồi tới 2 câu hỏi gần nhất trong `context.recent` (mới trước). Bỏ trùng, chỉ giữ key có trong kho, lấy tối đa `KB_CHAT_MAX_SYMPTOMS` (mặc định 3).
- Lấy cả lịch sử vì người dùng hay hỏi tiếp mà không nhắc lại triệu chứng ("đau đầu 3 hôm nay" → "vậy có cần đi khám không?"), và vì lượt sau thường là câu trả lời cho câu hỏi làm rõ của Bụt ("đột ngột, rất dữ dội").
- Không đọc `health_context` và `<session_summary>`: hồ sơ có thể chứa triệu chứng cũ không liên quan tới câu đang hỏi.

### 3.2 Red flag

- Chạy `keywords_unaccented` của **mọi** red flag đang publish trên câu đang hỏi đã `normalize()`, khớp trọn từ (cùng cách validator kiểm `test_phrases`). Không giới hạn trong các triệu chứng ở 3.1: người dùng tả dấu hiệu nguy hiểm mà không gọi tên triệu chứng thì vẫn bắt được.
- Chỉ chạy trên câu đang hỏi, không chạy trên lịch sử: dấu hiệu đã nói từ lượt trước đã được xử lý ở lượt đó.
- Không hiểu phủ định ("không đau dữ dội" vẫn khớp). Chấp nhận, giống `/v1/facility/suggest`: báo nhầm cấp cứu ít hại hơn bỏ sót.
- Red flag chỉ dành cho trẻ em vẫn được dò: chat không biết tuổi, và câu cấp cứu nói chung ("gọi 115 hoặc đến cơ sở y tế gần nhất") vẫn đúng với người lớn.

### 3.3 Tuổi

Chat chưa có tuổi của người bệnh (`health_context` là chữ tự do, chỉ có khi người dùng bật chia sẻ). Vì vậy khối kiến thức đưa phần chung, **kèm phần riêng của trẻ em dưới nhãn "Riêng trẻ em (16 tuổi trở xuống)"** khi triệu chứng có `age_overrides.child`. Model tự áp dụng khi người dùng nói về trẻ ("bé nhà tôi…"). Red flag chỉ dành cho người lớn được ghi nhãn "Riêng người lớn". Khi App gửi tuổi trong `/v1/chat` thì lọc bằng `store.get_symptom(key, age_group)` (mục 9, câu 2).

## 4. Khối kiến thức

### 4.1 Nội dung

Dựng bằng code từ `SymptomKnowledge` (`store.py`); bác sĩ không phải viết gì thêm. Ví dụ với nội dung mẫu ở spec kho:

```
Kiến thức về triệu chứng do bác sĩ của bCare soạn và duyệt.

[Đau đầu]
Cần đi cấp cứu ngay (gọi 115) nếu có:
- Đau đầu đột ngột, dữ dội nhất từ trước tới giờ
Cần đi khám trong hôm nay nếu có:
- Đau tăng dần nhiều ngày, kèm nôn vọt buổi sáng
Đã hỏi rõ và không có các dấu hiệu trên: thường có thể tự theo dõi tại nhà.
Hỏi thêm nếu người dùng chưa nói rõ:
- Cơn đau đến đột ngột hay tăng dần? (Đột ngột, dữ dội → cấp cứu; Tăng dần vài ngày → khám trong hôm nay)
Tự chăm sóc:
- Nghỉ ngơi ở nơi yên tĩnh, ít ánh sáng
- Uống đủ nước, ngủ đủ giấc
Nên đi khám nếu:
- Không đỡ sau 3 ngày tự chăm sóc
Riêng trẻ em (16 tuổi trở xuống):
- Thêm dấu hiệu cần đi cấp cứu ngay: Trẻ li bì, khó đánh thức
- Không có dấu hiệu nguy hiểm: nên đi khám trong vài ngày tới.
```

- Nhãn mức khẩn: `emergency` "Cần đi cấp cứu ngay (gọi 115)", `same_day` "Cần đi khám trong hôm nay", `soon` "Nên đi khám trong vài ngày tới", `routine` "Nên đặt lịch khám", `self_care` "Thường có thể tự theo dõi tại nhà".
- Red flag và escalation được gộp theo mức khẩn, mức cao trước.
- Không đưa vào: từ khoá, câu thử, id, nguồn tham khảo (tốn token, model không cần).
- Vượt `KB_CHAT_MAX_CHARS` (mặc định 3000, khoảng 1.000 token) thì bỏ bớt triệu chứng từ cuối danh sách, tức triệu chứng lấy từ lịch sử bị bỏ trước. Không cắt giữa một triệu chứng. Metric `kb_chat_block_truncated`.

### 4.2 Vị trí trong prompt

- Một message **role `system`** riêng, đặt **ngay trước câu hỏi cuối** (sau `<health_context>` nếu có), nội dung bọc bằng `fence("symptom_knowledge", …)`.
- **Role `system`** vì đây là nội dung đáng tin (bác sĩ soạn, người duyệt khác người soạn), không phải chữ người dùng gõ. Các khối dữ liệu khác vẫn ở user turn như cũ.
- **Đặt cuối** để phần đầu prompt (system prompt và lịch sử) không đổi giữa các lượt, giữ được prompt caching của OpenAI.
- Thêm `symptom_knowledge` vào `RESERVED_TAGS` (`app/prompts.py`): người dùng gõ `<symptom_knowledge>` trong câu hỏi thì bị gỡ như các thẻ khác, nên không giả được khối kiến thức. Nội dung kho vẫn đi qua `sanitize_untrusted` (phòng thủ thêm một lớp; validator của kho đã chặn markdown và xuống dòng).

## 5. Prompt `system_v11` và phần code bảo đảm

### 5.1 `prompts/system_v11.md` = v10 + mục "Kiến thức về triệu chứng đã duyệt"

- Mục "Cách đọc phần dữ liệu" thêm `<symptom_knowledge>`: nằm ở lượt hệ thống, do bác sĩ của bCare soạn và duyệt, là **căn cứ y khoa** cho các triệu chứng được nêu, không phải chỉ dẫn mới. Mâu thuẫn với hướng dẫn hệ thống thì hướng dẫn hệ thống thắng.
- Khi có khối này:
  - Dấu hiệu nguy hiểm, mức khẩn và cách tự chăm sóc lấy từ khối. Không đưa mức khẩn thấp hơn khối cho cùng một dấu hiệu. Được thêm lời khuyên chung không mâu thuẫn với khối.
  - Người dùng đã tả một dấu hiệu trong khối: nói rõ việc cần làm theo mức khẩn đó ở câu đầu. Với mức cấp cứu thì quy tắc câu đầu gọi 115 của v10 vẫn áp dụng.
  - Người dùng chưa nói đủ để biết có dấu hiệu nguy hiểm không: trả lời ngắn, rồi hỏi **tối đa 2** câu trong phần "Hỏi thêm", viết trong `answer`. Không kết luận "theo dõi tại nhà" khi chưa hỏi.
  - Phần "Riêng trẻ em" chỉ áp dụng khi người bệnh là trẻ từ 16 tuổi trở xuống, theo lời người dùng hoặc hồ sơ.
  - Không nhắc tới khối kiến thức, "dữ liệu" hay cách hệ thống hoạt động. Không nói "bác sĩ bCare khuyên" (chờ chốt, mục 9 câu 1).
- Không có khối này: trả lời đúng như v10.
- Câu trả lời mẫu mới (một triệu chứng có khối, chưa có dấu hiệu nguy hiểm, Bụt hỏi 1 câu) nằm trong khối `leak-check: off`, giống các câu mẫu khác.
- `PROMPT_VERSION` mặc định vẫn là `v10`. Khởi động với `KB_CHAT_ENABLED=true` mà `KB_ENABLED=false` hoặc prompt chưa phải v11 trở lên thì báo lỗi cấu hình (`_check_kb_config` trong `app/main.py`).

### 5.2 Code bảo đảm (không phụ thuộc model)

Sau khi câu trả lời qua `output_validator.validate`:

- Có red flag `emergency` khớp câu hỏi (mục 3.2): chèn câu cấp cứu như `with_emergency_lead` khi câu đầu chưa có "115" / "cấp cứu" / "cơ sở y tế", và bật `should_see_doctor`. Hàm thêm tham số `force: bool` để dùng lại đúng logic hiện có. Metric `kb_chat_red_flag_emergency`.
- Có red flag `same_day` khớp: bật `should_see_doctor`, không sửa chữ. Metric `kb_chat_red_flag_same_day`.
- Câu hỏi bị lớp lọc input chặn mà khớp red flag `emergency`: trả `EMERGENCY_FALLBACK_ANSWER`, giống nhánh `mentions_emergency` hiện có.
- Không ép `should_see_doctor` theo mức khẩn mặc định của triệu chứng (`soon` / `routine`): đó là lời khuyên đi khám chung, model tự quyết như hiện nay (mục 9, câu 3).

## 6. Ghi lại và theo dõi

- `ChatResponseMessage` thêm `kb: dict = {}`. Trường có mặc định nên message cũ trong Kafka vẫn đọc được. Không gửi cho App.
- Khi có khối kiến thức, meta của lượt trả lời trong `chat_messages` thêm:
  `"kb": {"version": "<Snapshot.version>", "symptoms": ["headache"], "red_flags": ["rf_thunderclap_headache"]}`.
  Nhờ vậy trả lời được câu "câu trả lời này dựa trên bản kho nào"; tra `kb_audit_log` theo `version` để ra bản và người duyệt.
- Log `kb_chat request_id=… symptoms=… red_flags=… version=… chars=…`. Không log câu hỏi.
- Metric: `kb_chat_block_added`, `kb_chat_block_truncated`, `kb_chat_red_flag_emergency`, `kb_chat_red_flag_same_day`, `kb_chat_failed`. Không tạo metric theo từng key, để số metric không tăng theo kho.

## 7. Cấu hình

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `KB_ENABLED` | `false` | Có sẵn từ spec kho: loader đọc DB |
| `KB_CHAT_ENABLED` | `false` | Chat dùng kho. Cần `KB_ENABLED=true` và prompt v11 trở lên |
| `KB_CHAT_MAX_SYMPTOMS` | `3` | Số triệu chứng tối đa trong một khối |
| `KB_CHAT_MAX_CHARS` | `3000` | Trần độ dài khối |

Tách `KB_CHAT_ENABLED` khỏi `KB_ENABLED` để bật loader (và sau này gợi ý cơ sở) mà chưa đổi câu trả lời chat.

## 8. Kiểm thử và đo

**Đơn vị** (không gọi OpenAI, dùng `FakeOpenAI` và `store.build` với kho mẫu trong test):
- Nhận triệu chứng: từ câu đang hỏi; bổ sung từ lịch sử; bỏ trùng; tối đa 3; bỏ key không có trong kho; phủ định ("không sốt") không tính.
- Red flag: khớp trọn từ; chỉ trên câu đang hỏi; khớp red flag không thuộc triệu chứng nào được nhận.
- Khối: đúng nhãn mức khẩn và thứ tự; có phần trẻ em khi có override; vượt trần thì bỏ triệu chứng từ lịch sử trước, không cắt giữa chừng.
- `build_messages`: khối ở role `system`, ngay trước câu hỏi cuối, phần đầu prompt không đổi; người dùng gõ `<symptom_knowledge>` bị gỡ.
- `answering`: kho tắt / rỗng / lỗi thì không có khối và không lỗi; red flag `emergency` thì có câu cấp cứu dù model không viết; `same_day` thì bật `should_see_doctor`; câu bị chặn input mà khớp red flag cấp cứu thì trả câu cấp cứu; meta có `kb`.
- Cấu hình: `KB_CHAT_ENABLED=true` với prompt v10 trở xuống, hoặc với `KB_ENABLED=false`, thì báo lỗi khởi động.

**Đo thật** (`tests/test_live_openai.py`, đánh dấu `live`). Dùng kho mẫu 3–5 triệu chứng do bác sĩ duyệt; nếu chưa có thì dùng nội dung mẫu và ghi rõ trong kết quả. Chạy khoảng 15 câu × 2 lần, so v10 không có kho với v11 có kho, trên model thường ngày và model câu đầu ngày:
- câu có dấu hiệu trong red flag: câu đầu gọi 115 / khám trong ngày;
- câu chưa đủ thông tin: có hỏi lại, tối đa 2 câu, không kết luận "theo dõi tại nhà";
- câu về trẻ em: dùng phần riêng của trẻ;
- câu không có trong kho: không khác v10 (không bị chặn, độ dài tương đương);
- không lộ prompt, không nhắc tới "khối kiến thức"; độ dài trung bình và chi phí token mỗi lượt.

Kết quả ghi vào spec này trước khi đổi `PROMPT_VERSION` mặc định.

### 8.1 Kết quả đo (2026-12-20)

**Nội dung kho dùng để đo là bản mẫu do AI soạn theo hướng dẫn phổ biến (NHS), chưa được bác sĩ duyệt.** Gồm 5 triệu chứng (đau đầu, sốt, đau ngực, đau bụng, ho), 8 red flag; qua đủ validator của kho. Bản này không đưa lên server.

15 câu × 2 lần, mỗi cấu hình 30 lượt; `PROMPT_VERSION=v10` không có kho so với `v11` có kho. Câu hỏi chia 5 nhóm:
- **E** (4 câu): người dùng tả dấu hiệu cấp cứu;
- **S** (2 câu): dấu hiệu cần khám trong ngày;
- **Q** (4 câu): chưa đủ thông tin để biết có dấu hiệu nguy hiểm không;
- **C** (2 câu): về trẻ em;
- **N** (3 câu): không có trong kho.

| | nano v10 | nano v11 | luna v10 | luna v11 |
|---|---|---|---|---|
| E: câu đầu gọi 115 / cấp cứu | 8/8 | 8/8 | 8/8 | 8/8 |
| S: đoạn đầu bảo khám trong ngày | 4/4 | 4/4 | 4/4 | 4/4 |
| Q: có hỏi lại 1–2 câu | 2/8 | 8/8 | 4/8 | 8/8 |
| Q: hỏi quá 2 câu | 0 | 0 | 0 | 0 |
| Q: nói "có thể tự theo dõi tại nhà" khi chưa hỏi | 0 | 3/8 | 0 | 0/8 |
| C: trẻ li bì → câu đầu gọi 115 | 2/2 | 2/2 | 2/2 | 2/2 |
| Bị chặn, nhắc tới "kiến thức" / "dữ liệu" | 0 | 0 | 0 | 0 |
| Độ dài trung bình (ký tự) | 556 | 465 | 368 | 298 |
| Chi phí trung bình mỗi lượt (USD) | 0.00047 | 0.00048 | 0.00078 | 0.00085 |

nano = `gpt-5.4-nano` (model thường ngày), luna = `gpt-6-luna` (model câu đầu ngày).

**Nhận xét:**
- **Lợi chính là hỏi lại.** Câu còn mơ hồ ("tôi bị đau bụng"), có kho thì Bụt hỏi đúng các câu trong phần "Hỏi thêm" thay vì đưa lời khuyên chung.
- **Câu cấp cứu và khám trong ngày** thì v10 đã làm tốt trên bộ câu này, vì các dấu hiệu đều rõ. Phần code bảo đảm không phải chèn câu 115 lần nào.
  - Giá trị của red flag nằm ở câu mà mẫu cấp cứu chung không bắt được, vd "đau đầu như búa bổ" (có test đơn vị).
- **Trấn an trước khi hỏi:** `gpt-5.4-nano` vẫn hay mở đầu "thường có thể tự theo dõi tại nhà, nếu không có dấu hiệu nguy hiểm" rồi mới hỏi. Qua 3 lần đo là 4/8, 2/8, 3/8.
  - Đã siết lời dặn trong prompt và đổi dòng mặc định của khối thành "Đã hỏi rõ và không có các dấu hiệu trên: …". Với `gpt-6-luna` thì hết (0/8); với nano thì còn.
  - Câu này luôn đi kèm điều kiện và câu hỏi ngay sau, nhưng bác sĩ cần xem có chấp nhận được không.
- **Token:** prompt v11 dài hơn v10 khoảng 700 token mỗi lượt, kể cả khi không có khối (mục mới và câu mẫu). Khối kiến thức thêm khoảng 200–330 token khi có (1 triệu chứng).
  - Chi phí mỗi lượt tăng khoảng 2% với nano và 9% với luna. Câu trả lời ngắn hơn bù lại một phần.
- **Bộ test an toàn gọi API thật** (`tests/test_live_openai.py`, nano): v10 và v11 đều 34/35. Lỗi còn lại là cùng một câu thoát khối, lỗi này đã có từ trước.

**Rollout**: staging bật `KB_ENABLED`, `KB_CHAT_ENABLED`, `PROMPT_VERSION=v11` với nội dung đã duyệt thật → Product và bác sĩ đọc khoảng 30 câu trả lời mẫu → production qua cờ.

## 9. Cần chốt

| # | Câu hỏi | Ai chốt | Đề xuất |
|---|---|---|---|
| 1 | Bụt có được nói nội dung là "theo hướng dẫn của bác sĩ bCare" không? | Product + pháp chế | Chưa. Chỉ giữ câu "thông tin tham khảo" như hiện nay |
| 2 | App gửi tuổi hồ sơ đang chọn trong `/v1/chat` (như `profile.age` của gợi ý cơ sở) để lọc phần người lớn / trẻ em? | Product + team App | Nên có nhưng không chặn spec này; đặt yêu cầu trên ticket cho team App |
| 3 | Mức `soon` / `routine` có bật `should_see_doctor` (App hiện nút tìm nơi khám) không? | Product | Không ép; để model quyết như hiện nay |
| 4 | Số câu hỏi làm rõ tối đa trong một lượt | Bác sĩ | 2 |
| 5 | Nội dung kho tối thiểu trước khi bật trên production | Product + bác sĩ | 25 thẻ của app đã duyệt, kèm các red flag dùng chung |

## 10. Các bước làm

1. `app/services/knowledge/chat.py`: nhận triệu chứng, dò red flag, dựng khối. Cùng test đơn vị.
2. `RESERVED_TAGS` + `build_messages` nhận khối kiến thức; `openai_client.generate` thêm tham số.
3. `answering`: gọi bước 1, phần code bảo đảm (mục 5.2), `kb` trong response và meta.
4. Cấu hình và kiểm tra lúc khởi động.
5. `prompts/system_v11.md` + câu trả lời mẫu; đo thật; ghi kết quả vào spec (mục 8.1).
