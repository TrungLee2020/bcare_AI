# data/ — dữ liệu nguồn tải về

Chỉ để trên máy, **không commit**. Git chỉ theo dõi file README này (xem `.gitignore`).
Lý do và điều kiện dùng từng nguồn: `docs/superpowers/specs/2026-12-19-medical-sources-research.md`.

## raw/medlineplus/ — dùng được

- `mplus_topics_2026-12-18.xml`: toàn bộ Health Topics, lấy từ `medlineplus.gov/xml.html`. `topics.zip` là file gốc đã tải.
- Phần tóm tắt Health Topics thuộc phạm vi công cộng. Không lấy chuyên khảo thuốc ASHP và bách khoa A.D.A.M. từ MedlinePlus.
- `pages/`: các trang giới thiệu và điều khoản đã đọc khi nghiên cứu.
- Dùng để lấy thuật ngữ gợi ý cho bảng thuật ngữ:

  ```
  python scripts/glossary.py export --medlineplus data/raw/medlineplus/mplus_topics_2026-12-18.xml --draft-vi --out data/review/glossary_review.xlsx
  ```

## raw/medinet/ — mới có danh mục

- `medinet_list.json`: 132 hướng dẫn chẩn đoán và điều trị của Bộ Y tế (chuyên khoa, số hiệu, tên). Tách từ `medinet.html`.
- `medinet_robots.txt` của medinet là `Disallow: /`, nên không crawl medinet.
- Văn bản của Bộ Y tế không được bảo hộ quyền tác giả. Khi cần, tải từng văn bản từ nguồn chính thức.

## raw/duocthu/ — CHƯA được dùng

- `duocthu_monographs.txt`: chữ lấy từ PDF Dược thư Quốc gia Việt Nam 2 (2015), chỉ để nghiên cứu.
- Bản quyền thuộc Hội đồng Dược thư. Sao chép cần có văn bản đồng ý.
- Không đưa vào prompt, kho kiến thức hay bảng thuật ngữ khi chưa có phép.

## review/ — file Excel chờ duyệt

- `glossary_review_full.xlsx`: 1085 thuật ngữ gợi ý từ MedlinePlus, 1082 thuật ngữ có nghĩa tiếng Việt do AI dịch nháp.
- `glossary_review.xlsx`: bản thử nhỏ. Gồm 72 mục đang có trong `app/glossary_data/glossary.json` và 40 thuật ngữ gợi ý từ MedlinePlus.
- Cần bác sĩ duyệt thuật ngữ y khoa, phía bảo hiểm duyệt thuật ngữ bảo hiểm. Sau đó chạy:

  ```
  python scripts/glossary.py import data/review/<file>.xlsx
  ```
