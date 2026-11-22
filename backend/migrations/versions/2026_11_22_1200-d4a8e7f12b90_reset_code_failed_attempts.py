"""Hibás próbálkozások számlálója a jelszó-visszaállító kódokhoz (brute-force védelem)

Revision ID: d4a8e7f12b90
Revises: c9e1f2a34b56
Create Date: 2026-11-22 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8e7f12b90"
down_revision: str | None = "c9e1f2a34b56"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    if not _has_column("password_reset_codes", "failed_attempts"):
        op.add_column(
            "password_reset_codes",
            sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    if _has_column("password_reset_codes", "failed_attempts"):
        op.drop_column("password_reset_codes", "failed_attempts")
