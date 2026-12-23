"""Link saved searches to the fictional case revision they assessed."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.add_column("search_runs", sa.Column("case_id", sa.Uuid()))
    op.add_column("search_runs", sa.Column("case_revision", sa.Integer()))
    op.create_foreign_key(
        "search_runs_case_revision_fk",
        "search_runs",
        "synthetic_case_revisions",
        ["case_id", "case_revision"],
        ["case_id", "revision"],
        match="FULL",
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "search_runs_case_revision_fk", "search_runs", type_="foreignkey"
    )
    op.drop_column("search_runs", "case_revision")
    op.drop_column("search_runs", "case_id")
