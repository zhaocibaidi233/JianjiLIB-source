"""预览缓存迁到数据库表；荐购备案操作人/时间独立成列

- 新增 `preview_cache` 表：ISO 预览解析缓存从进程本地磁盘目录（`backend/.preview-cache`）
  迁到数据库，多 worker / 多实例共享、不依赖可写磁盘；按 `accessed_at` 最旧淘汰。
- `acquisition_requests` 增加 `filed_by` / `filed_at`：备案（FILED）操作人与时间
  不再复用 `reviewed_by` / `reviewed_at`（避免审议人与备案人混为一列）。

downgrade 可逆：删两列、删表。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c3d4e5f6a7b8"
down_revision = "b2b0a1c2d3e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preview_cache",
        sa.Column("key", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("operator", sa.String(length=128), nullable=True),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("accessed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_preview_cache_accessed_at", "preview_cache", ["accessed_at"])
    op.add_column("acquisition_requests",
                  sa.Column("filed_by", sa.String(length=64), nullable=True))
    op.add_column("acquisition_requests",
                  sa.Column("filed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("acquisition_requests", "filed_at")
    op.drop_column("acquisition_requests", "filed_by")
    op.drop_index("ix_preview_cache_accessed_at", table_name="preview_cache")
    op.drop_table("preview_cache")