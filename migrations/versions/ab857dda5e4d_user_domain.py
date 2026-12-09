"""user domain

Revision ID: ab857dda5e4d
Revises: 0a765a726f5f
Create Date: 2026-12-09 09:31:54.057733

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ab857dda5e4d'
down_revision: Union[str, Sequence[str], None] = '0a765a726f5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("domain", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "domain")