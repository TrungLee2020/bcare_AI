from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Cấu hình cho AI-answering service.
    Các biến OpenAI sẽ được thêm ở Phase 3.
    """

    # extra="ignore": `.env` dùng chung với docker-compose (POSTGRES_PASSWORD,
    # APP_PORT...). Mặc định của pydantic-settings là cấm biến lạ trong file
    # .env, nên chỉ cần thêm một biến cho compose là app, pytest và mọi script
    # chạy ngoài Docker đều không khởi động được.
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # "production" bật các kiểm tra fail-closed lúc khởi động (app/main.py):
    # thiếu secret, còn bật endpoint test, topic Kafka ít bản sao... thì từ
    # chối chạy thay vì chạy "tạm" với cấu hình của môi trường test.
    app_env: Literal["dev", "production"] = "dev"

    # Kafka
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic_chat_requests: str = "chat_requests"
    kafka_topic_chat_responses: str = "chat_responses"
    kafka_consumer_group: str = "bcare-ai-answering"

    # Số partition khi tạo topic (scripts/create_topics.py). Là TRẦN số message
    # xử lý song song của cả hệ thống: mỗi partition một worker tuần tự (để giữ
    # thứ tự theo user). Tăng số partition của topic đang chạy sẽ đổi user nào
    # rơi vào partition nào — chỉ làm khi topic đang trống.
    kafka_num_partitions: int = 24
    # Production: 3 (kèm min.insync.replicas=2). 1 chỉ dành cho local.
    kafka_replication_factor: int = 1
    kafka_min_insync_replicas: int = 1
    # Số bản sao tối thiểu mà APP_ENV=production đòi ở topic có sẵn. Hạ xuống 1
    # chỉ khi CỐ Ý chạy production trên cụm 1 broker (vd docker-compose.yml):
    # chấp nhận mất câu hỏi khi broker chết, nhưng KHÔNG phải tắt luôn các
    # kiểm tra bảo mật như khi để APP_ENV=dev.
    kafka_production_min_replication: int = 3
    # Số câu trả lời một instance xử lý CÙNG LÚC (qua mọi partition nó giữ).
    # Chặn trên bởi rate limit OpenAI của tài khoản (RPM/TPM) chia cho số
    # instance, và bởi DB_POOL_SIZE + DB_MAX_OVERFLOW.
    max_concurrent_answers: int = 16
    # Partition dồn quá ngần này message chưa xử lý thì tạm ngừng đọc nó.
    kafka_max_buffered_per_partition: int = 50
    # Câu hỏi nằm trong topic lâu hơn ngần này thì bỏ qua, không gọi OpenAI:
    # người hỏi đã thôi chờ từ lâu. Chặn luôn trường hợp consumer group mới
    # (auto_offset_reset=earliest) đọc lại dữ liệu test cũ còn trong topic, và
    # trường hợp consumer ngừng lâu rồi chạy lại trả lời cả đống câu hỏi cũ.
    request_max_age_seconds: int = 600

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Quota theo tier (Phase 0 đã chốt: free 2 câu/ngày, premium 5 câu/ngày)
    quota_free_per_day: int = 2
    quota_premium_per_day: int = 5
    # Quota reset theo ngày ở múi giờ VN, không phải UTC — user hiểu "hôm nay"
    # theo giờ địa phương, nếu dùng UTC thì quota reset lúc 7h sáng.
    quota_timezone: str = "Asia/Ho_Chi_Minh"

    # Idempotency: giữ dấu vết request_id đã xử lý trong 48h (đủ dài cho mọi
    # retry hợp lý từ client, đủ ngắn để không phình Redis).
    dedup_ttl_seconds: int = 172800

    # OpenAI
    openai_api_key: str = ""
    openai_model: str = "gpt-5-nano"
    # Model cho câu hỏi THỨ 1 TRONG NGÀY của mỗi user (đếm theo quota, reset
    # 0h giờ VN): model mạnh cho câu đầu, các câu sau và bước tóm tắt dùng
    # OPENAI_MODEL (model nhỏ, rẻ). Trống = mọi câu dùng OPENAI_MODEL.
    # Lượt bị hoàn quota (lỗi hệ thống) thì lần hỏi lại vẫn là câu thứ 1.
    openai_model_first: str = ""
    # SLA trả lời đã chốt ở Phase 0; timeout phải nhỏ hơn timeout của SSE để
    # client nhận được thông báo lỗi thay vì treo.
    openai_timeout_seconds: float = 25.0
    # Phải đủ chỗ cho cả `answer` (~1500 ký tự tiếng Việt ≈ 600 token) lẫn
    # `follow_up_questions` và phần khung JSON. Cắt cụt giữa chừng thì JSON
    # hỏng -> parse lỗi -> tốn tiền API mà user không nhận được gì, nên để dư
    # hơn là để vừa khít: chỉ token SINH RA mới bị tính tiền, trần cao không
    # làm đắt thêm câu trả lời ngắn.
    openai_max_output_tokens: int = 1000
    # Chỉ dùng model reasoning (gpt-5*, gpt-6*): chúng không nhận `temperature`
    # khác mặc định, độ ổn định chỉnh bằng mức suy luận.
    # Thấp = nhanh, rẻ, và ít nguy cơ tiêu hết max_completion_tokens vào suy luận.
    openai_reasoning_effort: str = "low"
    # Token suy luận được tính vào max_completion_tokens: cộng thêm khoản này
    # cho model reasoning, không thì hết ngân sách giữa chừng và trả về rỗng.
    openai_reasoning_token_budget: int = 2000

    # Prompt version đang chạy (file prompts/system_<version>.md).
    # Đổi prompt = đổi biến này, không cần sửa code.
    prompt_version: str = "v10"
    # Câu "chỉ tham khảo" App hiển thị cố định dưới mỗi tin của Bụt (KAN-134).
    chat_disclaimer: str = "Thông tin mang tính tham khảo, không thay thế khám chữa bệnh."
    # Bật khi App đã hiển thị `disclaimer`: Bụt thôi tự viết câu đó (bỏ khỏi
    # prompt, xoá nếu model vẫn viết) để không lặp hai lần.
    chat_disclaimer_in_app: bool = False
    # Chặn câu trả lời dài bất thường (dấu hiệu model lan man hoặc bị dẫn dắt)
    answer_max_chars: int = 2000
    # Bảng thuật ngữ Anh–Việt (app/glossary_data/glossary.json): dò từ tiếng Anh
    # trong câu hỏi, đưa nghĩa đã duyệt vào prompt. INCLUDE_DRAFTS chỉ để đo trên
    # máy dev (dùng cả mục chưa duyệt), không bật trên server.
    glossary_enabled: bool = False
    glossary_include_drafts: bool = False
    glossary_max_terms: int = 8

    # Postgres (lịch sử chat)
    database_url: str = "postgresql+asyncpg://bcare:bcare@localhost:5432/bcare"
    # Phải đủ cho MAX_CONCURRENT_ANSWERS câu xử lý cùng lúc.
    db_pool_size: int = 10
    db_max_overflow: int = 10

    # Ngữ cảnh hội thoại: số message gần nhất chở nguyên văn vào prompt
    # (10 message = 5 lượt hỏi-đáp). Tăng số này là tăng thẳng chi phí mỗi
    # câu hỏi, nên đổi thì phải đo lại chi phí.
    history_window_messages: int = 10
    # Trần độ dài MỖI message cũ khi chở lại vào prompt. Không có trần thì
    # 10 message × 2000 ký tự (giới hạn của ChatAskRequest) được chở lại ở MỌI
    # câu hỏi sau trong phiên — user tự bơm chi phí lên vài lần chỉ bằng cách
    # gửi câu hỏi thật dài. Phần bị cắt vẫn còn nguyên trong DB và trong summary.
    history_message_max_chars: int = 600
    # Trần độ dài transcript gửi đi tóm tắt, vì lý do y hệt.
    summary_transcript_max_chars: int = 8000
    # Tóm tắt khi số message chưa tóm tắt vượt ngưỡng này
    summary_trigger_messages: int = 20
    summary_prompt_version: str = "v3"
    summary_max_chars: int = 1500
    # Tóm tắt thất bại (lỗi API, bị cắt cụt, summary không qua kiểm tra an
    # toàn) thì chờ thêm ngần này message mới thử lại. Không có khoảng chờ thì
    # một phiên có summary luôn bị từ chối (vd người dùng từng thử injection và
    # model cứ chép lại) sẽ tốn thêm một lần gọi tóm tắt ở MỌI lượt hỏi sau.
    summary_retry_after_messages: int = 6
    # Lịch sử lưu tới khi user xoá. Xoá (DELETE /v1/conversations...) thì ẩn
    # ngay, sau ngần này ngày mới xoá hẳn khỏi DB: Luật BVDLCN 2025 / NĐ
    # 356/2025 cho khoảng 20 ngày để xoá theo yêu cầu, nên không đặt quá 20.
    history_purge_after_days: int = 14
    history_purge_interval_seconds: int = 3600

    # Retry khi gọi OpenAI lỗi tạm thời (rate limit, timeout, 5xx)
    openai_max_attempts: int = 3
    openai_retry_base_delay: float = 1.0
    openai_retry_max_delay: float = 8.0
    # Message hỏng hoặc lỗi hết retry được đẩy sang đây thay vì bị bỏ im lặng
    kafka_topic_dead_letter: str = "chat_requests_dlq"

    # SSE
    # Nhịp heartbeat: proxy/load balancer thường đóng kết nối idle sau 30-60s,
    # gửi comment rỗng định kỳ để giữ kết nối sống.
    sse_heartbeat_seconds: float = 15.0
    # Quá mốc này mà chưa trả lời xong thì đẩy 1 event "đang xử lý" để client
    # không tưởng mất kết nối. Phải NHỎ HƠN openai_timeout_seconds.
    sse_processing_notice_seconds: float = 5.0
    # Số response gần nhất giữ lại cho mỗi user để replay khi client reconnect
    sse_replay_buffer_size: int = 20
    sse_replay_ttl_seconds: int = 3600
    # Kết nối MỚI (không kèm mốc) vẫn được phát lại câu trả lời phát ra trong
    # ngần này giây gần nhất. Không có nó thì câu trả lời tới NHANH HƠN lúc SSE
    # kịp mở (vd câu bị chặn ở lớp input: vài ms) sẽ không bao giờ tới client.
    # Để ngắn: mở lại trang trong khoảng này sẽ nhận lại câu trả lời vừa rồi
    # (cùng id, client bỏ qua được).
    sse_replay_on_connect_seconds: int = 10
    # Trần số kết nối SSE đang mở của MỘT user trên một instance (nhiều tab).
    # Không có trần thì một token mở được vô hạn kết nối, mỗi cái một hàng đợi.
    sse_max_connections_per_user: int = 5
    # Kết nối sống quá ngần này thì server chủ động đóng; EventSource tự nối
    # lại (kèm Last-Event-ID) và token được kiểm lại từ đầu — không thì một
    # kết nối mở bằng token sắp hết hạn vẫn nghe tiếp mãi mãi.
    sse_max_connection_seconds: int = 1800

    # Xác thực (Phase 6). Mặc định BẬT: user_id/tier lấy từ token đã ký, không
    # phải từ body do client gửi.
    auth_required: bool = True
    # Token HMAC cũ cho /chat/* (công cụ dev, client cũ). Trống = tắt loại này.
    auth_secret: str = ""

    # Supabase — app mobile gửi access token Supabase (xem app/auth.py).
    # SUPABASE_URL: https://<project-ref>.supabase.co. Dùng để tải JWKS (project
    # ký bằng signing key ES256/RS256), kiểm `iss`, và đọc bảng user_consents.
    supabase_url: str = ""
    # Chỉ khi project còn ký bằng JWT secret kiểu cũ (HS256).
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"
    supabase_jwks_cache_seconds: int = 600
    # Anon key (công khai, app mobile cũng nhúng). Đọc user_consents bằng anon
    # key + access token của chính user: RLS chỉ cho user đọc dòng của mình,
    # nên backend không cần service role key (vượt RLS toàn database).
    supabase_anon_key: str = ""

    # Đồng ý riêng cho AI (user_consents.ai_chat_version / ai_share_profile).
    # Tắt CHỈ khi bảng chưa có trên Supabase; production bắt buộc bật.
    consent_required: bool = True
    # Trống = có ai_chat_version (không null) là được. Đặt giá trị = bắt buộc
    # đúng version đó (đổi nội dung đồng ý -> người cũ phải đồng ý lại).
    consent_required_version: str = ""
    # Cache kết quả kiểm consent; rút lại đồng ý có hiệu lực sau tối đa ngần này.
    consent_cache_seconds: int = 60
    consent_table: str = "user_consents"
    consent_user_column: str = "user_id"

    # /v1/chat: chờ câu trả lời tối đa ngần này giây trong cùng request. Phải
    # lớn hơn thời gian xử lý tối đa của consumer (timeout × số lần thử +
    # backoff), và nhỏ hơn proxy_read_timeout của nginx cho /v1/.
    # Bất biến cho tin có ảnh (tests/test_documents_timing.py): đọc ảnh
    # ocr_message_budget_seconds (30) + trả lời có retry (25 × 3 + backoff ≈ 78)
    # ≤ SHUTDOWN_GRACE_SECONDS của consumer (110) < stop_grace_period (120),
    # và ≤ v1_answer_timeout_seconds (120).
    v1_answer_timeout_seconds: float = 120.0
    # health_context dài hơn ngần này (JSON) thì cắt — chặn chi phí prompt.
    health_context_max_chars: int = 2000

    # /v1/report/monthly
    report_prompt_version: str = "v1"
    report_max_per_day: int = 5
    report_cache_seconds: int = 7 * 24 * 3600
    report_input_max_chars: int = 6000
    report_summary_max_chars: int = 1200

    # /v1/facility/suggest (KAN-115)
    facility_prompt_version: str = "v3"
    facility_table: str = "facilities"
    # Bật khi cột facilities.audience đã có trên DB (child / adult / all).
    facility_audience_column: bool = False
    # Hỏi max(updated_at) mỗi ngần này giây; đổi thì kéo lại cả bảng.
    facility_refresh_seconds: int = 600
    # Số lần ĐỌC CÂU GÕ BẰNG MODEL mỗi ngày mỗi user. Lượt chỉ có thẻ, lượt dùng
    # lại kết quả đã cache (nới bán kính, trả lời câu hỏi làm rõ) không tính.
    facility_max_per_day: int = 30
    # Trần thời gian cho bước gọi model (gồm cả retry). Quá trần thì gợi ý theo
    # thẻ / đa khoa. App chờ tối đa 30 giây cho cả request.
    facility_llm_budget_seconds: float = 15.0
    facility_text_max_chars: int = 500
    facility_default_radius_km: float = 10.0
    facility_max_radius_km: float = 50.0
    facility_default_limit: int = 10
    facility_max_limit: int = 30
    facility_emergency_count: int = 3
    # Cache kết quả đọc câu gõ (theo hash câu, không kèm user): trả lời câu hỏi
    # làm rõ hay nới bán kính không phải gọi model lại.
    facility_interpret_cache_seconds: int = 24 * 3600

    # Kho kiến thức triệu chứng do bác sĩ duyệt (app/services/knowledge/).
    # Tắt thì không đọc DB và mọi tra cứu trả None. Bản vừa publish được dùng
    # chậm nhất sau KB_REFRESH_SECONDS.
    kb_enabled: bool = False
    kb_refresh_seconds: int = 300
    # /v1/chat dùng kho (docs/superpowers/specs/2026-11-26-kb-chat-integration-design.md).
    # Cần KB_ENABLED=true và prompt v11+ (kiểm lúc khởi động, app/main.py). Tách cờ để bật loader mà chưa đổi câu trả lời chat.
    kb_chat_enabled: bool = False
    kb_chat_max_symptoms: int = 3
    # Trần độ dài khối kiến thức trong prompt (~1.000 token)
    kb_chat_max_chars: int = 3000

    # Rollout dần
    rollout_enabled: bool = True
    # % user được bật, chia theo hash của user_id. 0 = chỉ allowlist.
    rollout_percentage: int = 0
    # Danh sách user_id luôn được bật, cách nhau bằng dấu phẩy (nhóm nội bộ)
    rollout_allowlist: str = ""
    # user_id (UUID Supabase) chat không giới hạn lượt (admin, tài khoản test),
    # cách nhau bằng dấu phẩy. Luôn được bật dù nằm ngoài rollout.
    quota_unlimited_users: str = ""

    # Giá OpenAI (USD / 1 triệu token) để ước tính chi phí.
    # !! Phải đối chiếu lại với bảng giá hiện hành của OpenAI trước khi tin số
    # liệu báo cáo — giá thay đổi theo thời gian và theo model.
    price_input_per_1m: float = 0.05
    price_output_per_1m: float = 0.40
    # Đơn giá riêng theo model khi dùng nhiều model (OPENAI_MODEL_FIRST):
    # "model=in,out;model2=in,out" (USD / 1M token). Model không có ở đây thì
    # dùng PRICE_INPUT_PER_1M / PRICE_OUTPUT_PER_1M ở trên.
    model_prices: str = ""

    # Bật /test/enqueue (bypass quota, chỉ để verify pipeline Phase 1).
    # Mặc định TẮT — endpoint này bỏ qua quota nên không được bật ở production.
    enable_test_endpoints: bool = False

    # Bearer token để đọc /metrics (số liệu chi phí, lưu lượng). Trống = không
    # cần token (chỉ dành cho dev); production bắt buộc đặt.
    metrics_token: str = ""

    # Đọc ảnh giấy tờ y tế gửi qua chat (OCR).
    # docs/superpowers/specs/2026-11-06-chat-image-ocr-design.md
    ocr_enabled: bool = False
    ocr_classify_model: str = "gpt-5-nano"
    # Trống = dùng OPENAI_MODEL.
    ocr_extract_model: str = ""
    ocr_classify_prompt_version: str = "v1"
    ocr_extract_prompt_version: str = "v1"
    # Cạnh dài (px) của ảnh gửi model: phân loại / OCR. Token tính theo điểm ảnh.
    ocr_classify_side: int = 512
    ocr_max_side: int = 1280
    # Mỗi cạnh cắt viền tối đa ngần này phần kích thước.
    ocr_max_crop_ratio: float = 0.2
    # Phân loại chắc chắn dưới mức này thì không OCR.
    ocr_min_confidence: float = 0.6
    # Ảnh được OCR mỗi ngày mỗi user (mọi gói).
    ocr_max_per_day: int = 3
    ocr_max_attachments: int = 3
    ocr_max_image_bytes: int = 10 * 1024 * 1024
    # Ảnh đặt tạm trong Redis chờ consumer xử lý.
    ocr_image_ttl_seconds: int = 3600
    # Trần cho MỘT lần gọi model đọc ảnh; phải ≤ ocr_message_budget_seconds mới có tác dụng.
    ocr_llm_budget_seconds: float = 25.0
    # Tổng thời gian đọc ảnh của MỘT tin (các ảnh đọc song song); quá thì ảnh chưa xong bị đánh failed.
    # Xem bất biến thời gian ở v1_answer_timeout_seconds.
    ocr_message_budget_seconds: float = 30.0
    # Chữ OCR của một phiếu xét nghiệm dài vượt trần chat (openai_max_output_tokens).
    ocr_max_output_tokens: int = 4000
    ocr_context_documents: int = 3
    ocr_context_max_chars: int = 4000
    storage_bucket: str = "health-documents"

    def model_for_question(self, question_no: int | None) -> str:
        """Model cho câu hỏi thứ `question_no` trong ngày của user. None =
        message cũ trước khi có trường này -> model mặc định."""
        if question_no == 1 and self.openai_model_first:
            return self.openai_model_first
        return self.openai_model

    def quota_limit_for_tier(self, tier: str) -> int:
        return {
            "free": self.quota_free_per_day,
            "premium": self.quota_premium_per_day,
        }[tier]


settings = Settings()
