# Nghiên cứu nguồn dữ liệu chuyên ngành cho Bụt — ghi chép

Ngày: 2026-12-19. Trạng thái: nghiên cứu, chưa crawl, chưa code.

Ba nguồn được đề xuất: danh mục hướng dẫn chẩn đoán và điều trị của Bộ Y tế (medinet.gov.vn), MedlinePlus (NLM, Mỹ), Dược thư Quốc gia Việt Nam 2 (PDF 2015). Mục tiêu: crawl về, hệ thống hoá, dùng cho câu trả lời chat (thuật ngữ, kiến thức bệnh, an toàn thuốc).

## Tóm tắt

| Nguồn | Thực chất là gì | Quy mô | Được dùng lại? | Crawl? | Giá trị cho Bụt |
|---|---|---|---|---|---|
| medinet.gov.vn (Sở Y tế TP.HCM) | **Danh mục** 132 QĐ/TT hướng dẫn chẩn đoán-điều trị của BYT còn hiệu lực (11/2026), không có toàn văn | 132 văn bản, 27 chuyên khoa, 2002–2026 | Văn bản hành chính nhà nước: không thuộc đối tượng bảo hộ quyền tác giả (Điều 15 Luật SHTT) | **Không**: robots.txt `Disallow: /`. Chỉ dùng trang này làm danh mục (manifest) | Danh sách chuẩn để biết lấy văn bản nào, bản nào còn hiệu lực |
| Toàn văn các hướng dẫn BYT | PDF/DOCX trên kcb.vn, vbpl.vn, moh.gov.vn, cổng các Sở Y tế | ước vài chục nghìn trang | Như trên | Được (robots các nguồn chính thức cho phép đường dẫn file); tải từng file theo danh mục, không crawl lan | Kiến thức bệnh chuẩn Việt Nam, tên bệnh/thuật ngữ tiếng Việt chuẩn, dấu hiệu cần đi khám/cấp cứu |
| MedlinePlus Health Topics | Tóm tắt bệnh cho người bệnh, tiếng Anh + Tây Ban Nha | 1.017 chủ đề EN, 928 "also called", MeSH | **Public domain**, phải ghi nguồn "MedlinePlus, National Library of Medicine" | Không cần: NLM phát hành file XML hằng ngày (4,7 MB zip) | Bảng thuật ngữ Anh (tên gọi khác, viết tắt: Stroke = Brain attack = CVA) |
| MedlinePlus — trang tiếng Việt | **Link tới tài liệu của ~20 tổ chức khác**, không phải nội dung MedlinePlus | 438 tài liệu (623 PDF) | Tuỳ tổ chức: cơ quan liên bang Mỹ (CDC, FDA, NIAMS, CMS, FEMA… ≈ 90 tài liệu) là public domain; Health Information Translations (179), Hội Ung thư Mỹ (43), CDA (53)… **có bản quyền, phải hỏi** | Tải theo danh sách link, không crawl | Ít: nội dung kiểu Mỹ (gọi 911, bảo hiểm Mỹ); dùng tham khảo cách viết tiếng Việt dễ hiểu |
| MedlinePlus — thuốc (ASHP), bách khoa A.D.A.M. | | | **Cấm** nạp vào hệ thống ("may not ingest… in a health IT system") | Không | Không dùng |
| Dược thư Quốc gia VN 2 (PDF bạn có) | Sách chuyên luận thuốc cho cán bộ y tế, ban hành kèm QĐ 2033/QĐ-BYT (2015) | 1.666 trang, ~680 chuyên luận + 24 chuyên luận chung | **Trang 2 ghi: bản quyền thuộc Hội đồng Dược thư quốc gia và Trung tâm Dược điển - Dược thư VN; in lại, sao chép phải được đồng ý bằng văn bản.** File lấy từ vnras.com, không phải bản phát hành chính thức | Không áp dụng | Cao (tên thương mại → hoạt chất, chống chỉ định, mang thai/cho con bú, tương tác) nhưng **đã cũ**: có bản lần 3 (QĐ 3445/QĐ-BYT, 23/12/2022, 743 chuyên luận; có sách điện tử) |

Kết luận ngắn:
1. Hướng dẫn BYT là nguồn chính, dùng được; lấy toàn văn từ nguồn chính thức theo danh mục medinet, không crawl medinet.
2. MedlinePlus chỉ nên lấy file XML Health Topics (public domain) để làm bảng thuật ngữ tiếng Anh. Trang tiếng Việt giá trị thấp, vướng bản quyền nhiều.
3. Dược thư: chưa nên nạp vào hệ thống. Cần (a) xin phép bằng văn bản và (b) dùng bản lần 3. Trong lúc chờ, chỉ dùng nội bộ để tham khảo/đánh giá.

Không phải ý kiến pháp lý: phần bản quyền ở đây là đọc điều khoản công khai; trước khi dùng thương mại cần người phụ trách pháp chế xác nhận.

## 1. medinet.gov.vn — danh mục hướng dẫn BYT

- Trang: "Cập nhật danh mục Hướng dẫn chẩn đoán và điều trị do Bộ Y tế ban hành (đến tháng 11 năm 2026)", cập nhật 12/11/2026, kèm 1 file DOCX danh mục.
- 132 văn bản còn hiệu lực theo rà soát của Sở Y tế TP.HCM. Theo chuyên khoa: Truyền nhiễm 26, Hô hấp 9, Nhi 9, Ung bướu 9, Ký sinh trùng 8, Tiêu hoá - Gan mật 7, Nội tiết - Dinh dưỡng 7, Tim mạch 6, Bệnh lây truyền qua đường tình dục 6, Tâm thần 5, Da liễu 5, còn lại 1–4 mỗi khoa. Theo năm: 32 văn bản trước 2015, 100 văn bản từ 2015 (2022 nhiều nhất: 20).
- Mỗi dòng có số hiệu, ngày, tên tài liệu: đủ để tìm toàn văn ở nguồn chính thức.
- `robots.txt` (UTF-16): `User-agent: * / Disallow: /`. Không chạy bot trên trang này. Đọc danh mục bằng tay khi Sở cập nhật (trang ghi "đến tháng 11 năm 2026": có cập nhật định kỳ).
- Danh mục đã tách (132 dòng, chuyên khoa, số hiệu, tên) ở `data/raw/medinet/medinet_list.json` (chỉ có trên máy, không commit; xem `data/README.md`).

Nguồn toàn văn: kcb.vn (Cục Quản lý Khám, chữa bệnh — vd `kcb.vn/upload/.../Truyen-nhiem-1.pdf`, robots cho phép `/upload/`), vbpl.vn (CSDL quốc gia văn bản pháp luật, `/FileData/` được phép), moh.gov.vn, cổng các Sở Y tế. Không dùng thuvienphapluat.vn / luatvietnam.vn làm nguồn nạp (nội dung đã biên tập lại, điều khoản sử dụng riêng, nhiều file sau tường phí).

Đặc điểm nội dung: viết cho bác sĩ (phác đồ, liều thuốc, chỉ định cận lâm sàng). Văn bản cũ (2004–2014) có thể bị văn bản sau thay một phần: dùng đúng danh mục "còn hiệu lực", lưu số hiệu và ngày.

## 2. MedlinePlus

- Điều khoản ("Linking to and Using Content from MedlinePlus"): public domain gồm tóm tắt Health Topics, Medical Tests, Genetics, hình có watermark NLM, công thức nấu ăn, video. Có bản quyền: A.D.A.M. Medical Encyclopedia, chuyên luận thuốc ASHP, thảo dược Natural Medicines; với phần này "may not ingest and/or brand… in an EHR, patient portal, or other health IT system".
- Phải ghi nguồn: "Courtesy of MedlinePlus from the National Library of Medicine". Không dùng logo, không ngụ ý NLM xác nhận sản phẩm.
- XML Health Topics (`medlineplus.gov/xml.html`, phát hành thứ Ba–thứ Bảy): file 2026-12-18 có 2.033 chủ đề (1.017 EN, 1.016 ES). Mỗi chủ đề: tiêu đề, URL, `full-summary` (HTML), `also-called` (928 tên khác trên 508 chủ đề), `see-reference`, `mesh-heading`, nhóm, chủ đề liên quan, `other-language` (215 chủ đề EN có link tài liệu tiếng Việt). Ví dụ Stroke: also-called Brain attack, CVA, Cerebrovascular Accident; MeSH Stroke.
- `robots.txt` chặn `/xml/` cho bot; file vẫn được NLM mời tải từ trang `xml.html`. Tải 1 file/lần cập nhật theo link trên trang đó, không quét thư mục.
- Không có tiếng Việt. Nội dung theo bối cảnh Mỹ (gọi 911, Medicare): không đưa nguyên văn cho người dùng; dùng làm nguồn thuật ngữ và đối chiếu kiến thức.
- Trang tiếng Việt `languages/vietnamese.html`: 438 tài liệu, 22 nhóm chữ cái. Nhà cung cấp: Health Information Translations 179, California Dental Association 53, CDC 52, American Cancer Society 43, Reproductive Health Access Project 33, FDA 16, Immunization Action Coalition 13, NIAMS 10, còn lại ≤ 7. Chưa tìm được điều khoản của Health Information Translations.

## 3. Dược thư Quốc gia Việt Nam 2 (2015)

- File: `VNRAS-Dược-thư-Quốc-gia-Việt-Nam-2-2015.pdf`, 17 MB, 1.666 trang, xuất từ InDesign: **có lớp chữ, không cần OCR**; trích bằng pypdf đọc đúng thứ tự cột. Có mục lục (bookmark): chuyên luận chung tr. 37–96, chuyên luận thuốc tr. 97–1.494, phụ lục (mã ATC…) tr. 1.495–1.526, mục lục tra cứu tr. 1.527.
- Chuyên luận rất đều. Đếm tiêu đề mục trên tr. 97–1.494: Tên chung quốc tế 683, Mã ATC 675, Loại thuốc 682, Dạng thuốc và hàm lượng 678, Chỉ định 716, Chống chỉ định 785, Thận trọng 976, Thời kỳ mang thai 674, Thời kỳ cho con bú 663, Tác dụng không mong muốn 722, Liều lượng và cách dùng 683, Tương tác thuốc 655, Quá liều và xử trí 588, Tên thương mại 494. → Tách tự động theo chuyên luận/mục được, và **bỏ riêng mục "Liều lượng và cách dùng"** được.
- Bản quyền: xem bảng tóm tắt. Thêm: QĐ 2033/QĐ-BYT ban hành bộ sách là văn bản hành chính, nhưng phần sách do Hội đồng Dược thư biên soạn có ghi bản quyền rõ ràng. Coi như phải xin phép.
- Đã có bản lần 3 (QĐ 3445/QĐ-BYT ngày 23/12/2022: 743 chuyên luận thuốc, 25 chuyên luận chung, rút 46 chuyên luận thuốc không còn số đăng ký). Bản 2015 có thể lệch với thông tin hiện hành.

## 4. Đối chiếu với nguyên tắc của Bụt

Prompt hiện tại cấm viết liều, cấm chẩn đoán xác định; kho triệu chứng hiện có do bác sĩ bCare soạn và duyệt (`2026-11-26-symptom-knowledge-base-design.md`). Cả ba nguồn đều viết cho cán bộ y tế (trừ MedlinePlus) và đầy liều thuốc. Vì vậy:
- Không đưa nguyên văn hướng dẫn BYT hay Dược thư vào prompt. Mục liều (phác đồ, "Liều lượng và cách dùng", "Quá liều") gắn nhãn và **không bao giờ** được truy xuất cho chat.
- Nội dung tới người dùng vẫn đi qua quy trình duyệt như kho triệu chứng; dữ liệu mới là nguyên liệu cho bác sĩ soạn/duyệt và cho bước truy xuất có trích nguồn, không thay quy trình duyệt.

## 5. Hệ thống hoá dữ liệu — đề xuất

Ba lớp, mỗi lớp có thể dựng lại từ lớp dưới:

1. **Gốc (raw)**: file tải về, không sửa. Metadata: nguồn, URL, số hiệu văn bản, ngày ban hành, trạng thái hiệu lực, giấy phép, ngày tải, hash.
2. **Đã tách (parsed)**: văn bản theo cấu trúc (văn bản → chương → bệnh → mục; chuyên luận thuốc → mục; chủ đề MedlinePlus → tóm tắt). Mỗi đoạn có nhãn: `audience` (chuyên môn / người bệnh), `section_kind` (định nghĩa, triệu chứng, dấu hiệu nặng, điều trị, **liều**, chống chỉ định, tương tác…), chuyên khoa, mã ICD-10 / ATC nếu có, `license`.
3. **Sản phẩm dùng được**:
   - **Bảng thuật ngữ Anh–Việt** (giải quyết thẳng vấn đề từ tiếng Anh của prompt v10): tên Anh và tên khác (MedlinePlus `also-called`, MeSH) ↔ tên bệnh tiếng Việt chuẩn (từ tiêu đề hướng dẫn BYT) ↔ ICD-10; tên thuốc INN ↔ tên thương mại ↔ nhóm thuốc (Dược thư, khi được phép). Dùng như kho triệu chứng: code dò từ trong câu hỏi, chèn gợi ý nghĩa vào prompt, không thêm lần gọi model.
   - **Dữ kiện an toàn thuốc** (cần phép Dược thư): hoạt chất của biệt dược (chống uống trùng paracetamol), chống chỉ định, mang thai/cho con bú, tương tác nặng. Không liều.
   - **Chỉ mục truy xuất** cho kiến thức bệnh, có trích nguồn (số hiệu QĐ). Đặt trong Postgres sẵn có (pgvector) thay vì thêm hạ tầng mới.

Cập nhật: MedlinePlus tải lại theo tuần; danh mục BYT kiểm tra hằng tháng (bằng tay trên medinet hoặc từ nguồn chính thức); Dược thư theo lần xuất bản.

## 6. Cần quyết định trước khi làm

1. Dược thư: ai liên hệ xin phép Hội đồng Dược thư / Trung tâm Dược điển - Dược thư, và lấy bản lần 3 chính thức (sách điện tử)? Trong lúc chờ: chỉ dùng nội bộ hay không dùng?
2. Tài liệu tiếng Việt trên MedlinePlus: chỉ lấy phần cơ quan liên bang Mỹ (public domain), hay bỏ hẳn?
3. Thứ tự làm. Đề xuất:
   - Bước 1 (nhỏ, lợi ngay): bảng thuật ngữ Anh–Việt từ MedlinePlus XML + tiêu đề 132 hướng dẫn BYT, bác sĩ duyệt phần ánh xạ sang tiếng Việt; nối vào chat như kho triệu chứng.
   - Bước 2: tải và tách 10–15 hướng dẫn BYT cho bệnh thường gặp (hô hấp, tiêu hoá, tim mạch, nội tiết, nhi, truyền nhiễm phổ biến), gắn nhãn mục; đo xem truy xuất có giúp câu trả lời không.
   - Bước 3: Dược thư lần 3 khi có phép.
4. Ai duyệt chuyên môn phần thuật ngữ và nội dung trước khi bật cho người dùng (như kho triệu chứng).

## Nguồn

- Danh mục BYT: https://medinet.gov.vn/chuyen-muc/cap-nhat-danh-muc-huong-dan-chan-doan-va-dieu-tri-do-bo-y-te-ban-hanh-den-thang-c4524-76504.aspx
- Ví dụ toàn văn trên kcb.vn: https://kcb.vn/upload/2005611/20210723//Truyen-nhiem-1.pdf
- MedlinePlus — about: https://medlineplus.gov/about/general/aboutmedlineplus/
- MedlinePlus — điều khoản dùng lại: https://medlineplus.gov/about/using/usingcontent/
- MedlinePlus — XML: https://medlineplus.gov/xml.html ; Web service: https://medlineplus.gov/about/developers/webservices/
- MedlinePlus — tiếng Việt: https://medlineplus.gov/languages/vietnamese.html
- Dược thư lần 3 (QĐ 3445/QĐ-BYT, 2022), thông tin thứ cấp: https://trungtamthuoc.com/tin-hoat-chat/quyet-dinh-ban-hanh-va-loi-noi-dau-duoc-thu-quoc-gia-viet-nam-2022-lan-xuat-ban-thu-ba
- Điều 15 Luật SHTT (đối tượng không được bảo hộ quyền tác giả), bài giải thích thứ cấp: https://thuvienphapluat.vn/hoi-dap-phap-luat/doi-tuong-khong-thuoc-pham-vi-bao-ho-quyen-tac-gia-21491.html — cần đối chiếu văn bản hợp nhất hiện hành (luật được sửa năm 2025).
