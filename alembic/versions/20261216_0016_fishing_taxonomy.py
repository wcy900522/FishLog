"""Add controlled classification vocabulary and FK-bound content associations."""
from alembic import op
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.fishing_taxonomy import legacy_post_mapping, seed_terms
from app.models.taxonomy import ClassificationTerm, IceFishingEvidence, LINKS, PostClassificationSpot

revision = "20261216_0016"
down_revision = "20261203_0015"
branch_labels = None
depends_on = None

TERM = ClassificationTerm.__table__
TABLES = (TERM, *LINKS.values(), IceFishingEvidence.__table__, PostClassificationSpot)


def upgrade():
    connection = op.get_bind()
    for table in TABLES:
        table.create(connection)
    backfill(connection)


def backfill(connection):
    from app.models import FishingSpot, Post

    insert = pg_insert if connection.dialect.name == "postgresql" else sqlite_insert
    entries = list(seed_terms())
    for term in entries:
        values = dict(term, parent_key=None)
        connection.execute(insert(TERM).values(**values).on_conflict_do_nothing(index_elements=["key"]))
    for term in entries:
        if term.get("parent_key"):
            connection.execute(update(TERM).where(TERM.c.key == term["key"], TERM.c.parent_key.is_(None))
                               .values(parent_key=term["parent_key"]))

    def add(owner, column, mapping):
        table = LINKS[owner]
        for value, key, primary in mapping:
            contained = select(table.c.owner_id).where(table.c.owner_id == column.table.c.id)
            if primary:
                contained = contained.where(table.c.is_primary)
            else:
                contained = contained.where(table.c.term_key == key)
            query = select(column.table.c.id).where(column == value, ~contained.exists())
            ids = connection.execute(query).scalars()
            additions = [{"owner_id": item, "term_key": key, "is_primary": primary} for item in ids]
            if additions:
                connection.execute(insert(table).values(additions).on_conflict_do_nothing())

    add("posts", Post.__table__.c.tag, legacy_post_mapping(entries))
    water_types = {term["key"].split(":")[1] for term in entries if term["dimension"] == "water_type"}
    add("fishing_spots", FishingSpot.__table__.c.water_type,
        [(value, "water_type:" + value, False) for value in water_types])
    spot_table = LINKS["fishing_spots"]
    venues = select(FishingSpot.id).where(FishingSpot.water_type == "pay_pond")
    values = [{"owner_id": identifier, "term_key": "venue_type:commercial"} for identifier in connection.scalars(venues)]
    if values:
        connection.execute(insert(spot_table).values(values).on_conflict_do_nothing())


def downgrade():
    connection = op.get_bind()
    for table in reversed(TABLES):
        table.drop(connection)
