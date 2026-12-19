"""后台任务租约/心跳字段（独立 worker 进程，BE-06）

`jobs.locked_by` 记录认领任务的 worker 标识；`jobs.locked_at` 为租约时间戳，
worker 重启后遗留的 running 任务按超时判死，避免状态行永远停在 running。
"""
import sqlalchemy as sa
from alembic import op

revision = "c8d9e0f1a2b3"
down_revision = "a1b3c5d7e9f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("locked_by", sa.String(64), nullable=True))
    op.add_column("jobs", sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "locked_at")
    op.drop_column("jobs", "locked_by")
