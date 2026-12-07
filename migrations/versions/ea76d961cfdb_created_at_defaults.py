"""created_at defaults

Revision ID: ea76d961cfdb
Revises: 316336200c77
Create Date: 2026-12-07 10:04:08.039412

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ea76d961cfdb'
down_revision: Union[str, Sequence[str], None] = '316336200c77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("users", "payments", "queries", "exports"):
        op.alter_column(table, "created_at", server_default=sa.text("now()"))


def downgrade() -> None:
    for table in ("users", "payments", "queries", "exports"):
        op.alter_column(table, "created_at", server_default=None)