"""Store the time a post was pinned, independently of featured status."""
from alembic import op
import sqlalchemy as sa

revision = '20261228_0019'
down_revision = '20261218_0018'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('posts', sa.Column('pinned_at', sa.DateTime(), nullable=True))
    op.create_index('ix_comments_post_id', 'comments', ['post_id'])
    pin_order = 'pinned_at DESC NULLS LAST' if op.get_bind().dialect.name == 'postgresql' else 'pinned_at DESC'
    op.create_index('ix_posts_feed', 'posts', [
        'section', 'is_hidden', sa.text(pin_order), sa.text('created_at DESC'), sa.text('id DESC'),
    ])


def downgrade():
    op.drop_index('ix_comments_post_id', table_name='comments')
    op.drop_index('ix_posts_feed', table_name='posts')
    op.drop_column('posts', 'pinned_at')
