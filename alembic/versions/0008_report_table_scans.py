"""Track per-work table candidates separately from grading."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_table_scans",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("source_run_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.String(32)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "report_table_scan_works",
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("report_table_scans.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("team_id", sa.Integer(), primary_key=True),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("candidate_rows", sa.Integer(), nullable=False),
        sa.Column("candidate_slides", sa.Integer(), nullable=False),
        sa.Column("evidence", sa.JSON()),
    )


def downgrade() -> None:
    op.drop_table("report_table_scan_works")
    op.drop_table("report_table_scans")
