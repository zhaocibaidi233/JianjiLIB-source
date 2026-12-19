"""整班借阅单与册明细（PRD-02）

班级图书角场景：一次扫一摞挂在班级名下、整班归还、清单打印。
与个人 `loans` 表平行，两套台账互不抢占。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c8d9e0f1a2b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "class_loans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("library_id", sa.Integer(), nullable=False),
        sa.Column("class_name", sa.String(length=64), nullable=False),
        sa.Column("note", sa.String(length=256), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("loaned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("returned_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.ForeignKeyConstraint(["library_id"], ["book_libraries.id"],
                                name="fk_class_loans_library_id_book_libraries"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_class_loans_library_id", "class_loans", ["library_id"], unique=False)
    op.create_index("ix_class_loans_library_status", "class_loans",
                    ["library_id", "status"], unique=False)
    op.create_index("ix_class_loans_status", "class_loans", ["status"], unique=False)

    op.create_table(
        "class_loan_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("class_loan_id", sa.Integer(), nullable=False),
        sa.Column("holding_id", sa.Integer(), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("barcode", sa.String(length=32), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("call_no", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.ForeignKeyConstraint(["class_loan_id"], ["class_loans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_class_loan_items_class_loan_id", "class_loan_items",
                    ["class_loan_id"], unique=False)
    op.create_index("ix_class_loan_items_holding_id", "class_loan_items",
                    ["holding_id"], unique=False)
    op.create_index("ix_class_loan_items_status", "class_loan_items", ["status"], unique=False)
    op.create_index("uq_class_loan_items_active_holding", "class_loan_items",
                    ["holding_id"], unique=True,
                    postgresql_where=sa.text("status = 'ACTIVE'"))


def downgrade() -> None:
    op.drop_index("uq_class_loan_items_active_holding", table_name="class_loan_items")
    op.drop_index("ix_class_loan_items_status", table_name="class_loan_items")
    op.drop_index("ix_class_loan_items_holding_id", table_name="class_loan_items")
    op.drop_index("ix_class_loan_items_class_loan_id", table_name="class_loan_items")
    op.drop_table("class_loan_items")
    op.drop_index("ix_class_loans_status", table_name="class_loans")
    op.drop_index("ix_class_loans_library_status", table_name="class_loans")
    op.drop_index("ix_class_loans_library_id", table_name="class_loans")
    op.drop_table("class_loans")
