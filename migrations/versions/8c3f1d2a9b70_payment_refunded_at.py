"""Track refunded Telegram Stars payments."""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c3f1d2a9b70"
down_revision: str | Sequence[str] | None = "ab857dda5e4d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "refunded_at")
