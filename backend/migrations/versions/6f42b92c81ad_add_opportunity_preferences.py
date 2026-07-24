"""add opportunity preferences

Revision ID: 6f42b92c81ad
Revises: e42991f573ed
Create Date: 2026-07-24
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "6f42b92c81ad"
down_revision: str | Sequence[str] | None = "e42991f573ed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "opportunity_preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("age_group", sa.String(length=24), nullable=True),
        sa.Column("career_stage", sa.String(length=24), nullable=False),
        sa.Column("interests", sa.JSON(), nullable=False),
        sa.Column("preferred_locations", sa.JSON(), nullable=False),
        sa.Column("work_mode", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "age_group IS NULL OR age_group IN ("
            "'under_18', '18_20', '21_24', '25_34', '35_44', "
            "'45_plus', 'prefer_not_to_say')",
            name="ck_opportunity_preferences_age_group",
        ),
        sa.CheckConstraint(
            "career_stage IN ("
            "'student', 'recent_graduate', 'early_career', "
            "'experienced', 'career_switcher', 'any')",
            name="ck_opportunity_preferences_career_stage",
        ),
        sa.CheckConstraint(
            "work_mode IN ('any', 'remote', 'hybrid', 'onsite')",
            name="ck_opportunity_preferences_work_mode",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            name="uq_opportunity_preferences_user_id",
        ),
    )
    op.create_index(
        "ix_opportunity_preferences_user_id",
        "opportunity_preferences",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_opportunity_preferences_user_id",
        table_name="opportunity_preferences",
    )
    op.drop_table("opportunity_preferences")
