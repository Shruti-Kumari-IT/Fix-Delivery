"""data retention: encrypted project vault, retention policy, deletion certificates

Revision ID: c4e8a1d2f6b3
Revises: 9b1f3c2d7e10
Create Date: 2026-12-12 22:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = 'c4e8a1d2f6b3'
down_revision = '9b1f3c2d7e10'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('retention_policy', sa.String(length=20), server_default='keep', nullable=False))
        batch_op.add_column(sa.Column('data_key_wrapped', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('data_deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        'deletion_certificates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('number', sa.String(length=40), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=True),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('project_name', sa.String(length=200), nullable=False),
        sa.Column('reason', sa.String(length=40), nullable=False),
        sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('key_destroyed', sa.Boolean(), nullable=False),
        sa.Column('signature', sa.String(length=128), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('deletion_certificates', schema=None) as batch_op:
        batch_op.create_index('ix_deletion_certificates_number', ['number'], unique=True)
        batch_op.create_index('ix_deletion_certificates_project_id', ['project_id'], unique=False)
        batch_op.create_index('ix_deletion_certificates_owner_id', ['owner_id'], unique=False)
        batch_op.create_index('ix_deletion_certificates_created_at', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('deletion_certificates')
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('data_deleted_at')
        batch_op.drop_column('data_key_wrapped')
        batch_op.drop_column('retention_policy')
