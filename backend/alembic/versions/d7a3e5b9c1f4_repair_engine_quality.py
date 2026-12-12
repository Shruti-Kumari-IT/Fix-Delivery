"""built-in repair engine: customer reproduction test, repair search log, fix quality report

Revision ID: d7a3e5b9c1f4
Revises: c4e8a1d2f6b3
Create Date: 2026-12-13 03:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'd7a3e5b9c1f4'
down_revision = 'c4e8a1d2f6b3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('issues', schema=None) as batch_op:
        batch_op.add_column(sa.Column('repro_test', sa.Text(), nullable=False, server_default=''))
    with op.batch_alter_table('repair_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('repair_search', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('quality', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('repair_jobs', schema=None) as batch_op:
        batch_op.drop_column('quality')
        batch_op.drop_column('repair_search')
    with op.batch_alter_table('issues', schema=None) as batch_op:
        batch_op.drop_column('repro_test')
