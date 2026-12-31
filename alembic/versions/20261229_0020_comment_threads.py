"""Keep thread identity across hard deletes and deduplicate retried submissions."""
import sqlalchemy as sa
from alembic import op

revision = '20261229_0020'
down_revision = '20261228_0019'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('comments', sa.Column('root_id', sa.Integer()))
    op.add_column('comments', sa.Column('parent_id', sa.Integer()))
    op.add_column('comments', sa.Column('request_key', sa.String(36)))
    op.create_foreign_key('fk_comments_parent', 'comments', 'comments', ['parent_id'], ['id'], ondelete='SET NULL')
    op.create_check_constraint('ck_comments_thread', 'comments',
                               '(parent_id IS NULL OR (root_id IS NOT NULL AND parent_id <> id)) '
                               'AND (root_id IS NULL OR root_id <> id)')
    op.create_index('ix_comments_thread', 'comments', ['post_id', 'root_id', 'created_at', 'id'])
    op.create_index('ix_comments_parent', 'comments', ['parent_id'], postgresql_where=sa.text('parent_id IS NOT NULL'))
    op.create_index('uq_comments_request', 'comments', ['user_id', 'request_key'], unique=True,
                    postgresql_where=sa.text('request_key IS NOT NULL'))


def downgrade():
    for name in ('uq_comments_request', 'ix_comments_parent', 'ix_comments_thread'):
        op.drop_index(name, table_name='comments')
    op.drop_constraint('ck_comments_thread', 'comments', type_='check')
    op.drop_constraint('fk_comments_parent', 'comments', type_='foreignkey')
    for name in ('request_key', 'parent_id', 'root_id'):
        op.drop_column('comments', name)
