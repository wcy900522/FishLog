from sqlalchemy import CheckConstraint, Index, text, Column, Integer, String, VARCHAR, DECIMAL, DateTime, Text, ForeignKey, func, JSON, Boolean, UniqueConstraint
from sqlalchemy.orm import relationship, deferred
from app.core.config import Base
from datetime import datetime

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nickname = Column(VARCHAR(50), nullable=False)
    avatar = Column(VARCHAR(255), nullable=True)
    phone = Column(VARCHAR(20), nullable=True, unique=True)
    email = Column(VARCHAR(254), nullable=True, unique=True)
    agreement_accepted_at = Column(DateTime, nullable=True)
    password_hash = Column(VARCHAR(255), nullable=False)
    wechat_openid = Column(VARCHAR(128), nullable=True, unique=True)
    wechat_unionid = Column(VARCHAR(128), nullable=True, unique=True)
    is_admin = Column(Boolean, default=False, nullable=False)
    is_disabled = Column(Boolean, default=False, nullable=False)
    can_post = Column(Boolean, default=True, nullable=False)
    xp = Column(Integer, default=0, nullable=False)
    level = Column(Integer, default=1, nullable=False)
    title = Column(VARCHAR(50), default="初学钓手", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    catch_logs = relationship("CatchLog", back_populates="user", passive_deletes="all")
    posts = relationship("Post", back_populates="user", cascade="all, delete-orphan")
    comments = relationship("Comment", back_populates="user", cascade="all, delete-orphan")
    fishing_spots = relationship("FishingSpot", back_populates="user", passive_deletes="all")
    xp_logs = relationship("XPLog", back_populates="user", cascade="all, delete-orphan")


class XPLog(Base):
    __tablename__ = "xp_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    xp_delta = Column(Integer, nullable=False)
    reason = Column(VARCHAR(100), nullable=False)
    target_type = Column(VARCHAR(50), nullable=True, index=True)
    target_id = Column(Integer, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="xp_logs")

class FishingSpot(Base):
    __tablename__ = "fishing_spots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    name = Column(VARCHAR(100), nullable=False)
    province = Column(VARCHAR(50), nullable=True)
    city = Column(VARCHAR(50), nullable=True)
    latitude = Column(DECIMAL(10, 6), nullable=True)
    longitude = Column(DECIMAL(10, 6), nullable=True)
    coordinate_crs = Column(VARCHAR(16), nullable=False, default="UNKNOWN", server_default="UNKNOWN")
    coordinate_source = Column(VARCHAR(80), nullable=False, default="legacy_unverified", server_default="legacy_unverified")
    water_environment = deferred(Column(String(12), nullable=True))
    water_type = Column(VARCHAR(20), nullable=True)  # sea, river, lake, reservoir, pond, pay_pond
    target_species = Column(VARCHAR(255), nullable=True)
    best_season = Column(VARCHAR(100), nullable=True)
    image_url = Column(VARCHAR(255), nullable=True)
    tags = Column(VARCHAR(255), nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    catalog_key = Column(VARCHAR(100), nullable=True, unique=True)
    district = Column(VARCHAR(50), nullable=True)
    sea_area = Column(VARCHAR(40), nullable=True, index=True)
    coastal_area = Column(VARCHAR(100), nullable=True)
    parent_id = Column(Integer, ForeignKey("fishing_spots.id"), nullable=True)
    location_type = Column(VARCHAR(30), nullable=True, index=True)
    fishing_status = Column(VARCHAR(30), nullable=False, default="unknown", server_default="unknown")
    publish_status = Column(VARCHAR(30), nullable=False, default="published", server_default="published", index=True)
    verification_level = Column(VARCHAR(1), nullable=False, default="D", server_default="D")
    last_verified_at = Column(DateTime, nullable=True)
    fishing_status_source = Column(Text, nullable=True)
    catalog_data = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="fishing_spots")
    public_position = relationship("PublicPosition", uselist=False, lazy="raise")
    catch_logs = relationship("CatchLog", back_populates="spot", passive_deletes="all")

class CatchLog(Base):
    __tablename__ = "catch_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    spot_id = Column(Integer, ForeignKey("fishing_spots.id"), nullable=False)
    fishing_at = Column(DateTime, nullable=False)
    duration = Column(Integer, nullable=False)  # minutes
    bait = Column(VARCHAR(100), nullable=True)
    species = Column(VARCHAR(100), nullable=True)
    quantity = Column(Integer, nullable=True)
    weight = Column(DECIMAL(8, 2), nullable=True)
    tide = Column(VARCHAR(100), nullable=True)
    equipment = Column(VARCHAR(255), nullable=True)
    rod = Column(VARCHAR(100), nullable=True)
    line_group = Column(VARCHAR(100), nullable=True)
    photo_urls = Column(JSON, nullable=True)
    note = Column(Text, nullable=True)
    temperature = Column(DECIMAL(5, 2), nullable=True)
    pressure = Column(DECIMAL(6, 2), nullable=True)
    wind_speed = Column(DECIMAL(5, 2), nullable=True)
    weather_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="catch_logs")
    spot = relationship("FishingSpot", back_populates="catch_logs")

    @property
    def spot_name(self):
        spot = self.__dict__.get('spot')
        return spot.name if spot else None

    @property
    def spot_status(self):
        spot = self.__dict__.get('spot')
        return spot.publish_status if spot else None

    @property
    def image_count(self) -> int:
        if isinstance(self.photo_urls, list):
            return len([url for url in self.photo_urls if url])
        return 0

class Post(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(VARCHAR(255), nullable=False)
    tag = Column(VARCHAR(20), nullable=False, default="钓友交流")
    section = Column(VARCHAR(20), nullable=False, default="community", server_default="community", index=True)
    content = Column(Text, nullable=False)
    image_urls = Column(JSON, nullable=True)
    view_count = Column(Integer, default=0, nullable=False)
    is_featured = Column(Boolean, default=False, nullable=False)
    pinned_at = Column(DateTime, nullable=True)
    is_hidden = Column(Boolean, default=False, nullable=False, server_default="false")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="posts")
    comments = relationship("Comment", back_populates="post", cascade="all, delete-orphan")
    likes = relationship("PostLike", back_populates="post", cascade="all, delete-orphan")

class PostReport(Base):
    __tablename__ = "post_reports"
    __table_args__ = (UniqueConstraint("post_id", "reporter_id", name="uq_post_report_user"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    reporter_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason = Column(String(40), nullable=False)
    detail = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default="pending", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at = Column(DateTime)
    resolution = Column(Text)


class EmailRegistrationCode(Base):
    __tablename__ = "email_registration_codes"

    email = Column(String(254), primary_key=True)
    digest = Column(String(64), nullable=False)
    sent_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False, default=0)


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint('(parent_id IS NULL OR (root_id IS NOT NULL AND parent_id <> id)) '
                        'AND (root_id IS NULL OR root_id <> id)', name='ck_comments_thread'),
        Index('ix_comments_thread', 'post_id', 'root_id', 'created_at', 'id'),
        Index('ix_comments_parent', 'parent_id', postgresql_where=text('parent_id IS NOT NULL')),
        Index('uq_comments_request', 'user_id', 'request_key', unique=True,
              postgresql_where=text('request_key IS NOT NULL')),
    )

    # Stable group key even after the root is physically deleted.
    root_id = Column(Integer)
    parent_id = Column(Integer, ForeignKey('comments.id', name='fk_comments_parent', ondelete='SET NULL'))
    request_key = Column(String(36))

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    post = relationship("Post", back_populates="comments")
    user = relationship("User", back_populates="comments")
    likes = relationship("CommentLike", back_populates="comment", cascade="all, delete-orphan")


class PostLike(Base):
    __tablename__ = "post_likes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_post_likes_post_user"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    post = relationship("Post", back_populates="likes")
    user = relationship("User")


class CommentLike(Base):
    __tablename__ = "comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_comment_likes_comment_user"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    comment_id = Column(Integer, ForeignKey("comments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    comment = relationship("Comment", back_populates="likes")
    user = relationship("User")


class Badge(Base):
    __tablename__ = "badges"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(VARCHAR(50), nullable=False, unique=True)
    name = Column(VARCHAR(50), nullable=False)
    icon = Column(VARCHAR(20), nullable=False)
    description = Column(VARCHAR(255), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class UserBadge(Base):
    __tablename__ = "user_badges"
    __table_args__ = (UniqueConstraint("user_id", "badge_code", name="uq_user_badges_user_code"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    badge_code = Column(VARCHAR(50), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User")


class FishSpecies(Base):
    __tablename__ = "fish_species"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(VARCHAR(80), nullable=False, unique=True)
    category = Column(VARCHAR(50), nullable=True)
    image_url = Column(VARCHAR(255), nullable=True)
    description = Column(Text, nullable=True)
    common_methods = Column(Text, nullable=True)
    common_baits = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Bait(Base):
    __tablename__ = "baits"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(VARCHAR(100), nullable=False)
    bait_type = Column(VARCHAR(50), nullable=False)
    brand = Column(VARCHAR(100), nullable=True)
    target_species = Column(Text, nullable=True)
    water_type = Column(VARCHAR(50), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Equipment(Base):
    __tablename__ = "equipment"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(VARCHAR(100), nullable=False)
    equipment_type = Column(VARCHAR(50), nullable=False)
    brand = Column(VARCHAR(100), nullable=True)
    model = Column(VARCHAR(100), nullable=True)
    parameters = Column(Text, nullable=True)
    purchased_at = Column(DateTime, nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User")

from app.models.spot_catalog import SpotImportBatch, SpotReview

from app.models import sea  # Register the sea resource metadata with Alembic.

from app.models import taxonomy  # Register classification metadata with Alembic.
