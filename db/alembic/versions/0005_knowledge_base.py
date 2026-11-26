"""Kho kiến thức triệu chứng: kb_items, kb_item_versions, kb_sources, kb_audit_log.

Spec: docs/superpowers/specs/2026-11-26-symptom-knowledge-base-design.md

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

JsonType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "kb_items",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("published_version", sa.Integer()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.String(128)),
        *_timestamps(),
        sa.CheckConstraint("kind IN ('symptom', 'red_flag')", name="ck_kb_items_kind"),
    )
    op.create_table(
        "kb_item_versions",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("content", JsonType, nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("author", sa.String(128), nullable=False),
        sa.Column("reviewer", sa.String(128)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["kind", "key"], ["kb_items.kind", "kb_items.key"], name="fk_kb_item_versions_item"
        ),
        sa.CheckConstraint("status IN ('draft', 'approved', 'rejected')", name="ck_kb_item_versions_status"),
        sa.CheckConstraint(
            "status <> 'approved' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_kb_item_versions_approved_reviewed",
        ),
    )
    op.create_table(
        "kb_sources",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("license", sa.String(32), nullable=False),
        sa.Column("use", sa.String(16), nullable=False),
        sa.Column("accessed_at", sa.Date(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("use IN ('reference', 'adapted')", name="ck_kb_sources_use"),
    )
    op.create_table(
        "kb_audit_log",
        sa.Column(
            "id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True
        ),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actor", sa.String(128), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer()),
        sa.Column("note", sa.Text()),
        sa.CheckConstraint(
            "action IN ('import', 'approve', 'reject', 'publish', 'rollback', 'retire')",
            name="ck_kb_audit_log_action",
        ),
    )
    op.create_index("idx_kb_audit_log_item", "kb_audit_log", ["kind", "key", "id"])


def downgrade() -> None:
    op.drop_table("kb_audit_log")
    op.drop_table("kb_sources")
    op.drop_table("kb_item_versions")
    op.drop_table("kb_items")
