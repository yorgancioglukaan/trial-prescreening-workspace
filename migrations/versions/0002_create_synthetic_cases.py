"""Create synthetic cases and their profile revisions."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "synthetic_cases",
        sa.Column("id", sa.Uuid(), primary_key=True),
    )
    op.create_table(
        "synthetic_case_revisions",
        sa.Column(
            "case_id",
            sa.Uuid(),
            sa.ForeignKey("synthetic_cases.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("condition", sa.String(200), nullable=False),
        sa.Column("age", sa.Integer()),
        sa.CheckConstraint("revision >= 1", name="synthetic_case_revision_positive"),
        sa.CheckConstraint(
            "btrim(condition) <> ''", name="synthetic_case_condition_present"
        ),
        sa.CheckConstraint("age >= 18", name="synthetic_case_adult_age"),
    )


def downgrade() -> None:
    op.drop_table("synthetic_case_revisions")
    op.drop_table("synthetic_cases")
