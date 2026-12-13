"""bug scan table; free WhatsApp alerts through CallMeBot

Revision ID: e9b2c4d6f8a1
Revises: d7a3e5b9c1f4
Create Date: 2026-12-13 17:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'e9b2c4d6f8a1'
down_revision = 'd7a3e5b9c1f4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'bug_scans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('findings', sa.JSON(), nullable=False),
        sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('bug_scans', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bug_scans_owner_id'), ['owner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_bug_scans_project_id'), ['project_id'], unique=False)
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('callmebot_apikey', sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('callmebot_apikey')
    with op.batch_alter_table('bug_scans', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bug_scans_project_id'))
        batch_op.drop_index(batch_op.f('ix_bug_scans_owner_id'))
    op.drop_table('bug_scans')
