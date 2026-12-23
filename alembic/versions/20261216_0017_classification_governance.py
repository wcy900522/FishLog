"""Add moderated classification proposals, reversible redirects and cover references."""
import sqlalchemy as sa
from alembic import op

from app.models.taxonomy import ClassificationMerge, ClassificationProposal

revision = "20261216_0017"
down_revision = "20261216_0016"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("classification_terms")}
    if not {"cover", "redirect_key"} <= columns:
        with op.batch_alter_table("classification_terms") as table:
            if "cover" not in columns:
                table.add_column(sa.Column("cover", sa.String(160)))
            if "redirect_key" not in columns:
                table.add_column(sa.Column("redirect_key", sa.String(96)))
                table.create_foreign_key("fk_classification_redirect", "classification_terms", ["redirect_key"], ["key"])
                table.create_check_constraint("ck_classification_redirect", "redirect_key IS NULL OR (redirect_key <> key AND NOT active)")
                table.create_index("ix_classification_terms_redirect_key", ["redirect_key"])
    for model in (ClassificationProposal, ClassificationMerge):
        model.__table__.create(op.get_bind())


def downgrade():
    for model in (ClassificationMerge, ClassificationProposal):
        model.__table__.drop(op.get_bind())
    with op.batch_alter_table("classification_terms") as table:
        table.drop_index("ix_classification_terms_redirect_key")
        table.drop_constraint("ck_classification_redirect", type_="check")
        table.drop_constraint("fk_classification_redirect", type_="foreignkey")
        table.drop_column("redirect_key")
        table.drop_column("cover")
