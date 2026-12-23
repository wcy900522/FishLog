"""Optional sea observations on the original catch log."""
from alembic import op
import sqlalchemy as sa

revision = "20261202_0014"
down_revision = "20261202_0013"
branch_labels = None
depends_on = None
tables = ("sea_catch_profiles", "sea_catch_species", "sea_catch_submissions")


def upgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.create_table(tables[0],
                    sa.Column("log_id", sa.Integer, sa.ForeignKey(
                        "catch_logs.id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("method", sa.String(30)), sa.Column("depth_m", sa.Numeric(8, 2)),
                    sa.Column("lure", sa.String(100)), sa.Column("rig", sa.String(100)),
                    sa.Column("tide_source", sa.String(24)), sa.CheckConstraint("depth_m >= 0"))
    op.create_table(tables[1],
                    sa.Column("log_id", sa.Integer, sa.ForeignKey(
                        "sea_catch_profiles.log_id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("species_id", sa.Integer, sa.ForeignKey("fish_species.id"), primary_key=True, index=True))
    op.create_table(tables[2],
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
                    sa.Column("request_key", sa.String(36), primary_key=True),
                    sa.Column("log_id", sa.Integer, sa.ForeignKey("catch_logs.id",
                                                                  ondelete="CASCADE"), unique=True, nullable=False),
                    sa.Column("payload_hash", sa.String(64), nullable=False))


def downgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    conn = op.get_bind()
    conn.exec_driver_sql("LOCK TABLE "+", ".join(tables)+" IN ACCESS EXCLUSIVE MODE")
    if any(conn.exec_driver_sql("SELECT EXISTS (SELECT 1 FROM "+name+")").scalar_one() for name in tables):
        raise RuntimeError("请保留已产生的海钓记录和提交凭据，使用向前修复")
    for table in reversed(tables):
        op.drop_table(table)
