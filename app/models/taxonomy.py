from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    JSON, String, Table, UniqueConstraint, func, true,
)

from app.core.config import Base


class ClassificationTerm(Base):
    __tablename__ = "classification_terms"
    __table_args__ = (
        UniqueConstraint("dimension", "label", name="uq_classification_dimension_label"),
        CheckConstraint("parent_key IS NULL OR parent_key <> key", name="ck_classification_parent"),
        CheckConstraint("redirect_key IS NULL OR (redirect_key <> key AND NOT active)", name="ck_classification_redirect"),

    )

    key = Column(String(96), primary_key=True)
    dimension = Column(String(30), nullable=False, index=True)
    label = Column(String(80), nullable=False)
    english = Column(String(120))
    description = Column(String(500))
    icon = Column(String(80))
    cover = Column(String(160))
    redirect_key = Column(String(96), ForeignKey("classification_terms.key", name="fk_classification_redirect"), index=True)

    parent_key = Column(String(96), ForeignKey("classification_terms.key"))
    sort_order = Column(Integer, nullable=False, server_default="0")
    active = Column(Boolean, nullable=False, server_default=true())
    channels = Column(JSON, nullable=False, default=list, server_default="[]")
    aliases = Column(JSON, nullable=False, default=list, server_default="[]")
    biological_group = Column(String(30))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


def owner_table(owner):
    table = Table(
        f"{owner}_classification", Base.metadata,
        Column("owner_id", Integer, ForeignKey(f"{owner}.id", ondelete="CASCADE"), primary_key=True),
        Column("term_key", String(96), ForeignKey("classification_terms.key"), primary_key=True),
        Column("is_primary", Boolean, nullable=False, server_default="false"),
        CheckConstraint("NOT is_primary OR term_key LIKE 'channel:%'"),
    )
    Index(f"ix_{owner}_classification_reverse", table.c.term_key, table.c.owner_id)
    Index(f"uq_{owner}_classification_primary", table.c.owner_id, unique=True,
          postgresql_where=table.c.is_primary, sqlite_where=table.c.is_primary)
    return table


LINKS = {owner: owner_table(owner) for owner in (
    "posts", "fishing_spots", "catch_logs", "equipment", "baits", "fish_species"
)}


class IceFishingEvidence(Base):
    __tablename__ = "ice_fishing_evidence"

    spot_id = Column(Integer, ForeignKey("fishing_spots.id", ondelete="CASCADE"), primary_key=True)
    status = Column(String(20), nullable=False)
    source_url = Column(String(500), nullable=False)
    verified_on = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (CheckConstraint("status IN ('open_notice','restricted','unverified')"),)


PostClassificationSpot = Table(
    "post_classification_spots", Base.metadata,
    Column("post_id", Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
    Column("spot_id", Integer, ForeignKey("fishing_spots.id", ondelete="CASCADE"), nullable=False, index=True),
)


class ClassificationProposal(Base):
    __tablename__ = "classification_proposals"
    __table_args__ = (
        CheckConstraint("status IN ('pending','accepted','rejected')", name="ck_classification_proposal_status"),
        CheckConstraint("status <> 'accepted' OR term_key IS NOT NULL", name="ck_classification_proposal_resolution"),
        UniqueConstraint("user_id", "dimension", "normalized_label", name="uq_classification_proposal_author_label"),
        Index("ix_classification_proposals_queue", "status", "id"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    dimension = Column(String(30), nullable=False)
    label = Column(String(80), nullable=False)
    normalized_label = Column(String(160), nullable=False)
    note = Column(String(700), nullable=False)
    status = Column(String(12), nullable=False, server_default="pending")
    term_key = Column(String(96), ForeignKey("classification_terms.key"))
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    review_note = Column(String(600))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reviewed_at = Column(DateTime(timezone=True))


class ClassificationMerge(Base):
    __tablename__ = "classification_merges"

    id = Column(Integer, primary_key=True)
    source_key = Column(String(96), ForeignKey("classification_terms.key"), nullable=False, index=True)
    target_key = Column(String(96), ForeignKey("classification_terms.key"), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    counts = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    reverted_at = Column(DateTime(timezone=True))
    reverted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
