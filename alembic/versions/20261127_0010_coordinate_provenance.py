"""Add provenance without guessing or converting historical coordinates."""
from alembic import op
import sqlalchemy as sa
revision='20261127_0010'
down_revision='20261109_0009'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('fishing_spots',sa.Column('coordinate_crs',sa.String(16),nullable=False,server_default='UNKNOWN'))
    op.add_column('fishing_spots',sa.Column('coordinate_source',sa.String(80),nullable=False,server_default='legacy_unverified'))

def downgrade():
    op.drop_column('fishing_spots','coordinate_source')
    op.drop_column('fishing_spots','coordinate_crs')
