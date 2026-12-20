"""操作日志可靠性（事务发件箱）+ 登录审计与接口级操作审计

- 新增 `oplog_outbox`：业务事务内写事件，worker / 请求结束快路径幂等投递；
- `record_logs` 增加审计追溯列（event_id 唯一、request_id、用户/角色/模块/结果等）；
- 新增 `operation_audit_logs`：覆盖借还、读者、权限、设置、导入等全部写操作；
- 新增 `login_audit_logs`：登录成功/失败/限速留痕（绝不记口令）。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e8f9a0b1c2d3"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---- record_logs 追溯列 ----
    op.add_column("record_logs", sa.Column("event_id", sa.String(length=36), nullable=True))
    op.add_column("record_logs", sa.Column("request_id", sa.String(length=64), nullable=True))
    op.add_column("record_logs", sa.Column("user_id", sa.Integer(), nullable=True))
    op.add_column("record_logs", sa.Column("username", sa.String(length=64), nullable=True))
    op.add_column("record_logs", sa.Column("role_name", sa.String(length=64), nullable=True))
    op.add_column("record_logs", sa.Column("module", sa.String(length=32), nullable=True))
    op.add_column("record_logs", sa.Column("method", sa.String(length=8), nullable=True))
    op.add_column("record_logs", sa.Column("path", sa.String(length=256), nullable=True))
    op.add_column("record_logs", sa.Column("result", sa.String(length=16), nullable=True))
    op.create_index("ix_record_logs_event_id", "record_logs", ["event_id"], unique=True)

    # ---- 事务发件箱 ----
    op.create_table(
        "oplog_outbox",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(length=512), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=64), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_oplog_outbox_event_id", "oplog_outbox", ["event_id"], unique=True)
    op.create_index("ix_oplog_outbox_created_at", "oplog_outbox", ["created_at"], unique=False)
    op.create_index("ix_oplog_outbox_status_id", "oplog_outbox", ["status", "id"], unique=False)

    # ---- 接口级操作审计 ----
    op.create_table(
        "operation_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("role_name", sa.String(length=64), nullable=True),
        sa.Column("module", sa.String(length=32), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=True),
        sa.Column("path", sa.String(length=256), nullable=True),
        sa.Column("target_type", sa.String(length=32), nullable=True),
        sa.Column("target_id", sa.String(length=64), nullable=True),
        sa.Column("summary", sa.String(length=256), nullable=True),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_operation_audit_logs_event_id", "operation_audit_logs",
                    ["event_id"], unique=True)
    op.create_index("ix_operation_audit_logs_created_at", "operation_audit_logs",
                    ["created_at"], unique=False)
    op.create_index("ix_operation_audit_logs_module", "operation_audit_logs",
                    ["module"], unique=False)

    # ---- 登录审计 ----
    op.create_table(
        "login_audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(length=128), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=256), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_login_audit_logs_username", "login_audit_logs", ["username"], unique=False)
    op.create_index("ix_login_audit_logs_success", "login_audit_logs", ["success"], unique=False)
    op.create_index("ix_login_audit_logs_created_at", "login_audit_logs",
                    ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_login_audit_logs_created_at", table_name="login_audit_logs")
    op.drop_index("ix_login_audit_logs_success", table_name="login_audit_logs")
    op.drop_index("ix_login_audit_logs_username", table_name="login_audit_logs")
    op.drop_table("login_audit_logs")

    op.drop_index("ix_operation_audit_logs_module", table_name="operation_audit_logs")
    op.drop_index("ix_operation_audit_logs_created_at", table_name="operation_audit_logs")
    op.drop_index("ix_operation_audit_logs_event_id", table_name="operation_audit_logs")
    op.drop_table("operation_audit_logs")

    op.drop_index("ix_oplog_outbox_status_id", table_name="oplog_outbox")
    op.drop_index("ix_oplog_outbox_created_at", table_name="oplog_outbox")
    op.drop_index("ix_oplog_outbox_event_id", table_name="oplog_outbox")
    op.drop_table("oplog_outbox")

    op.drop_index("ix_record_logs_event_id", table_name="record_logs")
    for col in ("result", "path", "method", "module", "role_name", "username",
                "user_id", "request_id", "event_id"):
        op.drop_column("record_logs", col)