"""Fleet publication decisions, scoped contact grants and moderated feedback."""
from alembic import op
import sqlalchemy as sa

revision = "20261202_0013"
down_revision = "20261202_0012"
branch_labels = None
depends_on = None

tables = ("sea_fleet_reviews", "sea_fleet_contacts", "sea_fleet_feedback")


def upgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.add_column("boat_operators", sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("users.id")))
    op.create_table(tables[0],
                    sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("operator_id", sa.Integer(), sa.ForeignKey("boat_operators.id"), index=True),
                    sa.Column("boat_id", sa.Integer(), sa.ForeignKey("fishing_boats.id"), index=True),
                    sa.Column("service_id", sa.Integer(), sa.ForeignKey("charter_services.id"), index=True),
                    sa.Column("rate_id", sa.Integer(), sa.ForeignKey("charter_service_rates.id"), index=True),
                    sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("evidence", sa.Text(), nullable=False),
                    sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("approved", sa.Boolean(), nullable=False),
                    sa.Column("retired_at", sa.DateTime(timezone=True)),
                    sa.Column("photo_key", sa.String(32), sa.ForeignKey("spot_media_assets.key")),
                    sa.CheckConstraint("num_nonnulls(operator_id, boat_id, service_id, rate_id) = 1"))
    op.create_table(tables[1],
                    sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("operator_id", sa.Integer(), sa.ForeignKey(
                        "boat_operators.id"), nullable=False, index=True),
                    sa.Column("service_id", sa.Integer(), sa.ForeignKey("charter_services.id"), index=True),
                    sa.Column("channel", sa.String(12), nullable=False),
                    sa.Column("value", sa.String(80), nullable=False),
                    sa.Column("grantor", sa.String(100), nullable=False),
                    sa.Column("evidence", sa.Text(), nullable=False),
                    sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("revoked_at", sa.DateTime(timezone=True)),
                    sa.Column("revoked_by", sa.Integer(), sa.ForeignKey("users.id")),
                    sa.CheckConstraint("ends_at > starts_at"))
    op.create_table(tables[2],
                    sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("operator_id", sa.Integer(), sa.ForeignKey(
                        "boat_operators.id"), nullable=False, index=True),
                    sa.Column("comment_id", sa.Integer(), sa.ForeignKey(
                        "comments.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("reviewed_content", sa.Text(), nullable=False),
                    sa.Column("reviewer_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("active", sa.Boolean(), nullable=False),
                    sa.UniqueConstraint("operator_id", "comment_id"))


def downgrade():
    op.execute("SET LOCAL lock_timeout = '3s'")
    conn = op.get_bind()
    conn.exec_driver_sql("LOCK TABLE " + ", ".join(("boat_operators", *tables)) + " IN ACCESS EXCLUSIVE MODE")
    if conn.exec_driver_sql("SELECT EXISTS (SELECT 1 FROM boat_operators WHERE submitted_by IS NOT NULL)").scalar_one():
        raise RuntimeError("请保留钓友提交的船长资料来源")
    if any(conn.exec_driver_sql("SELECT EXISTS (SELECT 1 FROM "+name+")").scalar_one() for name in tables):
        raise RuntimeError("船队已有审核、联系授权或反馈记录，请保留数据并向前修复")
    for name in reversed(tables):
        op.drop_table(name)
    op.drop_column("boat_operators", "submitted_by")
