"""Track the selected recoveries and shared reservation for each Report batch."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_recovery_batches",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("scan_id", sa.String(32), sa.ForeignKey("report_table_scans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cap_rub", sa.Float(), nullable=False),
        sa.Column("reservations", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_report_recovery_batches_scan_id", "report_recovery_batches", ["scan_id"])


def downgrade() -> None:
    op.drop_table("report_recovery_batches")
