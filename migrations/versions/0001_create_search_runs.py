"""Create the search runs table."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "search_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("profile", JSONB(), nullable=False),
        sa.Column("result_limit", sa.Integer(), nullable=False),
        sa.Column("candidates", JSONB(), nullable=False),
        sa.CheckConstraint(
            "result_limit BETWEEN 1 AND 100", name="search_runs_result_limit_range"
        ),
    )


def downgrade() -> None:
    op.drop_table("search_runs")
