"""Persist spot access evidence, content reports and email registration consent."""
from alembic import op
import sqlalchemy as sa

revision = '20261218_0018'
down_revision = '20261216_0017'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('fishing_spots', sa.Column('fishing_status_source', sa.Text(), nullable=True))
    op.add_column('posts', sa.Column('is_hidden', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('email', sa.String(254), nullable=True))
    op.add_column('users', sa.Column('agreement_accepted_at', sa.DateTime(), nullable=True))
    op.create_index('uq_users_email', 'users', ['email'], unique=True)
    op.create_table('post_reports',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('post_id', sa.Integer(), sa.ForeignKey('posts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('reporter_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('reason', sa.String(40), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='pending'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('reviewed_at', sa.DateTime()),
        sa.Column('resolution', sa.Text()),
        sa.UniqueConstraint('post_id', 'reporter_id', name='uq_post_report_user'))
    op.create_index('ix_post_reports_status', 'post_reports', ['status'])
    op.create_table('email_registration_codes',
        sa.Column('email', sa.String(254), primary_key=True),
        sa.Column('digest', sa.String(64), nullable=False),
        sa.Column('sent_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    op.drop_table('email_registration_codes')
    op.drop_index('ix_post_reports_status', table_name='post_reports')
    op.drop_table('post_reports')
    op.drop_index('uq_users_email', table_name='users')
    op.drop_column('users', 'agreement_accepted_at')
    op.drop_column('users', 'email')
    op.drop_column('posts', 'is_hidden')
    op.drop_column('fishing_spots', 'fishing_status_source')
