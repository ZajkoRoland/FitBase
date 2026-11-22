"""Egyedi (user_id, session_date) kényszer és opcionális időtartam/kalória a workout_sessions táblán

Revision ID: e5f9a1c23d78
Revises: d4a8e7f12b90
Create Date: 2026-11-22 12:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f9a1c23d78"
down_revision: str | None = "d4a8e7f12b90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(insp: sa.Inspector, table: str, column: str) -> bool:
    if not insp.has_table(table):
        return False
    return any(c["name"] == column for c in insp.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("user_stats"):
        if not _has_column(insp, "user_stats", "gender"):
            op.add_column("user_stats", sa.Column("gender", sa.String(32), nullable=True))
        if not _has_column(insp, "user_stats", "age"):
            op.add_column("user_stats", sa.Column("age", sa.Integer(), nullable=True))

    if not insp.has_table("workout_sessions"):
        return

    # Esetleges korábbi duplikált (user_id, session_date) sorok tisztítása, a legfrissebb megtartásával
    bind.execute(
        sa.text(
            """
            DELETE FROM workout_sessions
            WHERE id NOT IN (
                SELECT id FROM (
                    SELECT id,
                           ROW_NUMBER() OVER (
                               PARTITION BY user_id, session_date
                               ORDER BY completed_at DESC, id DESC
                           ) AS rn
                    FROM workout_sessions
                ) ranked
                WHERE ranked.rn = 1
            )
            """
        )
    )

    with op.batch_alter_table("workout_sessions") as batch_op:
        batch_op.alter_column("duration_minutes", existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column("calories_burned", existing_type=sa.Integer(), nullable=True)
        existing_uqs = {uq["name"] for uq in insp.get_unique_constraints("workout_sessions")}
        if "uq_workout_sessions_user_date" not in existing_uqs:
            batch_op.create_unique_constraint(
                "uq_workout_sessions_user_date", ["user_id", "session_date"]
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("workout_sessions"):
        return

    existing_uqs = {uq["name"] for uq in insp.get_unique_constraints("workout_sessions")}
    with op.batch_alter_table("workout_sessions") as batch_op:
        if "uq_workout_sessions_user_date" in existing_uqs:
            batch_op.drop_constraint("uq_workout_sessions_user_date", type_="unique")
        batch_op.alter_column("duration_minutes", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("calories_burned", existing_type=sa.Integer(), nullable=False)
