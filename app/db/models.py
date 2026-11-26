"""
Model SQLAlchemy — nguồn sự thật DUY NHẤT cho schema.

Sửa model thì sinh kèm một revision Alembic rồi đọc lại trước khi commit:

    alembic revision --autogenerate -m "mô tả ngắn"

tests/test_migrations.py đỏ nếu model và các revision trong db/alembic lệch nhau.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# JSONB trên Postgres, JSON thường trên SQLite (test chạy được không cần Postgres)
JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Tóm tắt các tin nhắn CŨ của phiên (sinh ở app/services/summarizer.py).
    # Có nó thì prompt chỉ cần chở summary + N tin gần nhất thay vì toàn bộ
    # lịch sử — vừa rẻ hơn vừa trả lời tốt hơn (prompt dài làm model loãng).
    summary: Mapped[str | None] = mapped_column(Text)
    # Mốc đã tóm tắt tới đâu: chỉ những message có id <= giá trị này mới nằm
    # trong summary. Thiếu mốc này thì không biết tin nào đã được tóm tắt, dẫn
    # tới vừa nhồi trùng vào prompt vừa tóm tắt lại từ đầu mỗi lần.
    summarized_through_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # User xoá hội thoại: ẩn ngay khỏi lịch sử và ngữ cảnh, job xoá hẳn khỏi
    # DB sau HISTORY_PURGE_AFTER_DAYS ngày (luật cho tối đa ~20 ngày).
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("idx_chat_sessions_user_created", "user_id", created_at.desc()),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    session_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # request_id của message gốc từ Kafka. UNIQUE để idempotency không chỉ dựa
    # vào Redis: nếu Redis mất dữ liệu (restart, evict), ràng buộc này vẫn chặn
    # việc ghi trùng 1 lượt hỏi vào lịch sử.
    request_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # model, prompt_version, out_of_scope, refusal_reason... phục vụ debug và
    # phân tích chất lượng trả lời về sau
    meta: Mapped[dict] = mapped_column(JsonType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_messages_role"),
        # (request_id, role) chứ không phải request_id đơn lẻ: mỗi lượt hỏi sinh
        # ra 2 dòng (user + assistant) dùng chung request_id.
        Index("uq_chat_messages_request_role", "request_id", "role", unique=True),
        Index("idx_chat_messages_session_id", "session_id", "id"),
        # Danh sách hội thoại của app (GET /v1/conversations) gom theo user.
        Index("idx_chat_messages_user_id", "user_id", "id"),
    )


DOCUMENT_STATUSES = ("received", "processing", "done", "skipped", "unreadable", "quota_exceeded", "failed")


class HealthDocument(Base):
    """Ảnh giấy tờ y tế user gửi qua chat (docs/superpowers/specs/
    2026-11-06-chat-image-ocr-design.md). Ảnh gốc nằm trên Supabase Storage,
    ở đây chỉ giữ đường dẫn."""

    __tablename__ = "health_documents"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Hội thoại gần nhất user gửi ảnh này: ngữ cảnh chat lấy tài liệu theo cột này.
    conversation_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Chuỗi app tự định nghĩa (thành viên gia đình); None = chủ tài khoản.
    profile_id: Mapped[str | None] = mapped_column(String(64))
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    doc_type: Mapped[str | None] = mapped_column(String(20))
    confidence: Mapped[float | None] = mapped_column(Float)
    title: Mapped[str | None] = mapped_column(Text)
    doc_date: Mapped[date | None] = mapped_column(Date)
    # model, prompt version, token, chi phí, lý do failed
    meta: Mapped[dict] = mapped_column(JsonType, nullable=False, default=dict)
    # Gán ở Python (không server_default): cursor phân trang so theo cột này,
    # cần độ chính xác micro giây cả trên SQLite.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('received', 'processing', 'done', 'skipped', 'unreadable', 'quota_exceeded', 'failed')",
            name="ck_health_documents_status",
        ),
        Index("idx_health_documents_user_created", "user_id", created_at.desc()),
        Index("idx_health_documents_conversation", "conversation_id"),
        # Cùng user gửi lại đúng ảnh cũ thì dùng lại bản ghi, không đọc lại.
        Index(
            "uq_health_documents_user_sha256", "user_id", "sha256", unique=True,
            postgresql_where=text("deleted_at IS NULL"), sqlite_where=text("deleted_at IS NULL"),
        ),
    )


class HealthDocumentOcr(Base):
    """Chữ chép nguyên văn từ ảnh. Tách bảng: dài, và chỉ màn chi tiết cần."""

    __tablename__ = "health_document_ocr"

    document_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("health_documents.id", ondelete="CASCADE"), primary_key=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HealthDocumentExtraction(Base):
    """Dữ liệu có cấu trúc trích từ ảnh. Nhiều phiên bản (đọc lại bằng model
    tốt hơn vẫn giữ lịch sử); bản id lớn nhất là bản dùng."""

    __tablename__ = "health_document_extractions"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    document_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("health_documents.id", ondelete="CASCADE"), nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    data: Mapped[dict] = mapped_column(JsonType, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("idx_health_document_extractions_document", "document_id", "id"),)


# Kho kiến thức triệu chứng (docs/superpowers/specs/2026-11-26-symptom-knowledge-base-design.md).
# Nội dung do bác sĩ viết, nhập qua scripts/kb_import.py, publish qua scripts/kb_publish.py.
KB_KINDS = ("symptom", "red_flag")
KB_VERSION_STATUSES = ("draft", "approved", "rejected")
KB_SOURCE_USES = ("reference", "adapted")
KB_AUDIT_ACTIONS = ("import", "approve", "reject", "publish", "rollback", "retire")


class KbItem(Base):
    """Một triệu chứng hoặc một red flag. Bản đang dùng là published_version;
    NULL = chưa publish hoặc đã gỡ. Quay lại bản cũ chỉ đổi con trỏ này."""

    __tablename__ = "kb_items"

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    # Triệu chứng: key trong symptom_tags.json / extra_symptoms.json.
    # Red flag: id dạng rf_<tên>.
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    published_version: Mapped[int | None] = mapped_column(Integer)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (CheckConstraint("kind IN ('symptom', 'red_flag')", name="ck_kb_items_kind"),)


class KbItemVersion(Base):
    """Mọi phiên bản của một item. Chỉ thêm, không sửa nội dung, không xoá."""

    __tablename__ = "kb_item_versions"

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Cấu trúc theo kind: app/services/knowledge/schemas.py
    content: Mapped[dict] = mapped_column(JsonType, nullable=False)
    # sha256 của content đã chuẩn hoá: import lại đúng nội dung cũ thì không sinh bản mới.
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    author: Mapped[str] = mapped_column(String(128), nullable=False)
    reviewer: Mapped[str | None] = mapped_column(String(128))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Nơi nhập: tên file xlsx, tab, dòng.
    origin: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["kind", "key"], ["kb_items.kind", "kb_items.key"], name="fk_kb_item_versions_item"
        ),
        CheckConstraint(
            "status IN ('draft', 'approved', 'rejected')", name="ck_kb_item_versions_status"
        ),
        CheckConstraint(
            "status <> 'approved' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_kb_item_versions_approved_reviewed",
        ),
    )


class KbSource(Base):
    """Nguồn tham khảo. use=adapted chỉ hợp lệ khi license cho dùng thương mại
    và cho phái sinh (validator kiểm, DB không kiểm license)."""

    __tablename__ = "kb_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    license: Mapped[str] = mapped_column(String(32), nullable=False)
    use: Mapped[str] = mapped_column(String(16), nullable=False)
    accessed_at: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (CheckConstraint("use IN ('reference', 'adapted')", name="ck_kb_sources_use"),)


class KbAuditLog(Base):
    """Ai làm gì với item nào, lúc nào. Chỉ thêm dòng."""

    __tablename__ = "kb_audit_log"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "action IN ('import', 'approve', 'reject', 'publish', 'rollback', 'retire')",
            name="ck_kb_audit_log_action",
        ),
        Index("idx_kb_audit_log_item", "kind", "key", "id"),
    )
