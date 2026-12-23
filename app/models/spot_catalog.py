"""Audit records; geographic entries remain in fishing_spots."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, JSON, ForeignKey, Text
from app.core.config import Base

class SpotImportBatch(Base):
    __tablename__ = "spot_import_batches"
    id = Column(String(36), primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(20), nullable=False, default="applied")
    entries = Column(JSON, nullable=False)
    summary = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    rolled_back_at = Column(DateTime, nullable=True)

class SpotReview(Base):
    __tablename__ = "spot_reviews"
    id = Column(Integer, primary_key=True)
    spot_id = Column(Integer, ForeignKey("fishing_spots.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(20), default="pending_review", nullable=False)
    reason = Column(Text, nullable=False)
    proposal = Column(JSON, nullable=True)
    before_snapshot = Column(JSON, nullable=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewed_at = Column(DateTime, nullable=True)
