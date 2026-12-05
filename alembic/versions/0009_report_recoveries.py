"""Store bounded Report model recovery attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_recoveries",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("report_table_scans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("slide", sa.Integer(), nullable=False),
        sa.Column("table_number", sa.Integer(), nullable=False),
        sa.Column("input_hash", sa.String(32), nullable=False),
        sa.Column("model_config", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error", sa.String(32)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_report_recoveries_scan_id", "report_recoveries", ["scan_id"])


def downgrade() -> None:
    op.drop_index("ix_report_recoveries_scan_id", table_name="report_recoveries")
    op.drop_table("report_recoveries")
