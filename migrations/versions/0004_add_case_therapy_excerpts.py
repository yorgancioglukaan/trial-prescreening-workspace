"""Store fictional therapy excerpts with their case revision."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column(
        "synthetic_case_revisions",
        sa.Column(
            "therapy_excerpts",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("synthetic_case_revisions", "therapy_excerpts")
