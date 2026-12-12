"""bug region isolation result on repair jobs

Revision ID: 9b1f3c2d7e10
Revises: 548f748b0f4c
Create Date: 2026-12-12 22:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '9b1f3c2d7e10'
down_revision = '548f748b0f4c'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('repair_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('localization', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('repair_jobs', schema=None) as batch_op:
        batch_op.drop_column('localization')
