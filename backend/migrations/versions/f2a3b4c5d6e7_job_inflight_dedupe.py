"""后台导入任务在途去重键与部分唯一索引

- `jobs` 新增 `dedupe_key`（sha256：操作人 + 任务类型 + 文件内容摘要 + 规范化参数）。
- 新增部分唯一索引 `uq_jobs_inflight_dedupe`：仅当 `status IN ('pending','running','cancelling')`
  且 `dedupe_key IS NOT NULL` 时唯一，由数据库保证并发/多标签/网络重试下同键只存在一条在途任务；
  任务进入 done/error/cancelled 后自动释放，不阻断合法的再次导入。

downgrade 可逆：删索引与列。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f2a3b4c5d6e7"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None

INFLIGHT_WHERE = "status IN ('pending', 'running', 'cancelling') AND dedupe_key IS NOT NULL"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("dedupe_key", sa.String(length=64), nullable=True))
    op.create_index("uq_jobs_inflight_dedupe", "jobs", ["dedupe_key"], unique=True,
                    postgresql_where=sa.text(INFLIGHT_WHERE))


def downgrade() -> None:
    op.drop_index("uq_jobs_inflight_dedupe", table_name="jobs")
    op.drop_column("jobs", "dedupe_key")
