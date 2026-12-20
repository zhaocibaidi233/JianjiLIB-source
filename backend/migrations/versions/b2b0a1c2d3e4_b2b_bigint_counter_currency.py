"""B2b：计数器序号升 BigInteger；币种列扩到 String(8)

- `callno_counters.current_seq` 原 `Integer`（INT4，上限 2,147,483,647）：条码
  允许 4–16 位，10 位年份条码（如 `2026000001`）已贴近上限，16 位号段必然溢出 500。
  升 `BigInteger`（INT8），书次号 / 条码流水 / 注销号共用这张计数器表。
- `records.price_currency` 原 `String(3)`：定价解析（core/pricing.py）允许 2–6 位
  字母币种码，字典中心还可自加币种；3 位列宽装不下，超长写入会 500。扩到 `String(8)`。

 downgrade 可逆：列宽 / 类型缩回原状。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b2b0a1c2d3e4"
down_revision = "e8f9a0b1c2d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "callno_counters", "current_seq",
        existing_type=sa.Integer(), type_=sa.BigInteger(), nullable=False)
    op.alter_column(
        "records", "price_currency",
        existing_type=sa.String(length=3), type_=sa.String(length=8), nullable=True)


def downgrade() -> None:
    op.alter_column(
        "records", "price_currency",
        existing_type=sa.String(length=8), type_=sa.String(length=3), nullable=True)
    op.alter_column(
        "callno_counters", "current_seq",
        existing_type=sa.BigInteger(), type_=sa.Integer(), nullable=False)
