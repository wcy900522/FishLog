"""Allow verified private positions for every water environment; retain all rows."""
from alembic import op

revision = "20261203_0015"
down_revision = "20261202_0014"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.drop_constraint("spot_private_positions_spot_id_fkey", "spot_private_positions", type_="foreignkey")
    op.create_foreign_key("spot_private_positions_spot_id_fkey", "spot_private_positions", "fishing_spots", ["spot_id"], ["id"])


def downgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute("LOCK TABLE spot_private_positions IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().exec_driver_sql("SELECT EXISTS (SELECT 1 FROM spot_private_positions p LEFT JOIN sea_spot_profiles s ON s.spot_id=p.spot_id WHERE s.spot_id IS NULL)").scalar_one():
        raise RuntimeError("已有淡水点位授权资料，请保留数据并向前修复")
    op.drop_constraint("spot_private_positions_spot_id_fkey", "spot_private_positions", type_="foreignkey")
    op.create_foreign_key("spot_private_positions_spot_id_fkey", "spot_private_positions", "sea_spot_profiles", ["spot_id"], ["spot_id"])
