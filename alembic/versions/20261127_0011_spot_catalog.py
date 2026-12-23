"""Add reviewed catalog metadata without changing existing business values."""
from alembic import op
import sqlalchemy as sa

revision = '20261127_0011'
down_revision = '20261127_0010'
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("SET LOCAL lock_timeout = '3s'")
        op.execute("SET LOCAL statement_timeout = '45s'")
    for column in [
        sa.Column('catalog_key', sa.String(100), nullable=True),
        sa.Column('district', sa.String(50), nullable=True),
        sa.Column('sea_area', sa.String(40), nullable=True),
        sa.Column('coastal_area', sa.String(100), nullable=True),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('location_type', sa.String(30), nullable=True),
        sa.Column('fishing_status', sa.String(30), nullable=False, server_default='unknown'),
        sa.Column('publish_status', sa.String(30), nullable=False, server_default='published'),
        sa.Column('verification_level', sa.String(1), nullable=False, server_default='D'),
        sa.Column('last_verified_at', sa.DateTime(), nullable=True),
        sa.Column('catalog_data', sa.JSON(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    ]:
        op.add_column('fishing_spots', column)
    op.create_unique_constraint('uq_fishing_spots_catalog_key', 'fishing_spots', ['catalog_key'])
    op.create_foreign_key('fk_fishing_spots_parent', 'fishing_spots', 'fishing_spots', ['parent_id'], ['id'])
    for name in ['sea_area', 'location_type', 'publish_status']:
        op.create_index('ix_fishing_spots_' + name, 'fishing_spots', [name])
    op.alter_column('fishing_spots', 'latitude', existing_type=sa.Numeric(10, 6), nullable=True)
    op.alter_column('fishing_spots', 'longitude', existing_type=sa.Numeric(10, 6), nullable=True)
    op.create_check_constraint('ck_spot_coordinate_pair', 'fishing_spots', '(latitude IS NULL) = (longitude IS NULL)')
    op.create_table('spot_import_batches',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('actor_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('entries', sa.JSON(), nullable=False), sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False), sa.Column('rolled_back_at', sa.DateTime()))
    op.create_table('spot_reviews',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('spot_id', sa.Integer(), sa.ForeignKey('fishing_spots.id'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('proposal', sa.JSON()), sa.Column('before_snapshot', sa.JSON()),
        sa.Column('reviewer_id', sa.Integer(), sa.ForeignKey('users.id')),
        sa.Column('created_at', sa.DateTime(), nullable=False), sa.Column('reviewed_at', sa.DateTime()))
    op.create_index('ix_spot_reviews_spot_id', 'spot_reviews', ['spot_id'])


def downgrade():
    raise RuntimeError('Use application rollback retaining additive schema; do not discard reviewed catalog data.')
