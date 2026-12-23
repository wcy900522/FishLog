"""Separate guides and community while preserving posts and discussion links."""
from alembic import op
import sqlalchemy as sa

revision = '20261109_0009'
down_revision = '20260707_0008'
branch_labels = None
depends_on = None


def upgrade():
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('posts')}
    if 'section' not in columns:
        op.add_column('posts', sa.Column('section', sa.String(20), nullable=False, server_default='community'))
        op.execute("UPDATE posts SET section='guide' WHERE tag IN ('技术分享', '装备评测', '钓点攻略', '鱼种知识', '海况解读')")
    indexes = {i['name'] for i in sa.inspect(op.get_bind()).get_indexes('posts')}
    if 'ix_posts_section' not in indexes:
        op.create_index('ix_posts_section', 'posts', ['section'])


def downgrade():
    op.drop_index('ix_posts_section', table_name='posts')
    op.drop_column('posts', 'section')
