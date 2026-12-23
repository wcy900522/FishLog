"""Sea resources extend the existing spot, species and user identities."""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer,
    JSON, Numeric, String, Text, UniqueConstraint,
)
from app.core.config import Base


class SeaArea(Base):
    __tablename__ = "sea_areas"
    id = Column(Integer, primary_key=True)
    code = Column(String(60), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    parent_id = Column(ForeignKey("sea_areas.id"))


class SeaRegion(Base):
    __tablename__ = "sea_regions"
    id = Column(Integer, primary_key=True)
    code = Column(String(60), nullable=False, unique=True)
    name = Column(String(100), nullable=False)
    kind = Column(String(24), nullable=False)
    parent_id = Column(ForeignKey("sea_regions.id"))
    province = Column(String(50))
    city = Column(String(50))
    district = Column(String(50))


class AreaRegion(Base):
    __tablename__ = "sea_area_regions"
    area_id = Column(ForeignKey("sea_areas.id"), primary_key=True)
    region_id = Column(ForeignKey("sea_regions.id"), primary_key=True)


class SeaSpotProfile(Base):
    __tablename__ = "sea_spot_profiles"
    __table_args__ = (
        CheckConstraint("depth_min_m IS NULL OR depth_min_m >= 0"),
        CheckConstraint("depth_max_m IS NULL OR depth_max_m >= COALESCE(depth_min_m, 0)"),
    )
    spot_id = Column(ForeignKey("fishing_spots.id"), primary_key=True)
    area_id = Column(ForeignKey("sea_areas.id"), index=True)
    region_id = Column(ForeignKey("sea_regions.id"), index=True)
    island_id = Column(ForeignKey("sea_regions.id"))
    role = Column(String(30), nullable=False)
    depth_min_m = Column(Numeric(8, 2))
    depth_max_m = Column(Numeric(8, 2))
    seabed = Column(Text)
    terrain = Column(Text)
    current_notes = Column(Text)
    tide_conditions = Column(Text)
    techniques = Column(Text)
    equipment = Column(Text)
    precautions = Column(Text)
    history_notes = Column(Text)


class SpotMethod(Base):
    __tablename__ = "sea_spot_methods"
    spot_id = Column(ForeignKey("sea_spot_profiles.spot_id"), primary_key=True)
    method = Column(String(30), primary_key=True, index=True)


class SpotType(Base):
    __tablename__ = "sea_spot_types"
    spot_id = Column(ForeignKey("sea_spot_profiles.spot_id"), primary_key=True)
    kind = Column(String(30), primary_key=True, index=True)


class SpotMonth(Base):
    __tablename__ = "sea_spot_months"
    __table_args__ = (CheckConstraint("month BETWEEN 1 AND 12"),)
    spot_id = Column(ForeignKey("sea_spot_profiles.spot_id"), primary_key=True)
    month = Column(Integer, primary_key=True)


class SpotSpecies(Base):
    __tablename__ = "sea_spot_species"
    spot_id = Column(ForeignKey("sea_spot_profiles.spot_id"), primary_key=True)
    species_id = Column(ForeignKey("fish_species.id"), primary_key=True, index=True)


class SpeciesAlias(Base):
    __tablename__ = "fish_species_aliases"
    __table_args__ = (UniqueConstraint("species_id", "region_scope", "normalized_name"),)
    id = Column(Integer, primary_key=True)
    species_id = Column(ForeignKey("fish_species.id"), nullable=False)
    region_scope = Column(String(60), nullable=False)
    name = Column(String(80), nullable=False)
    normalized_name = Column(String(120), nullable=False, index=True)
    source = Column(String(500), nullable=False)


class BoatOperator(Base):
    __tablename__ = "boat_operators"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    region_id = Column(ForeignKey("sea_regions.id"))
    submitted_by = Column(ForeignKey("users.id"))
    introduction = Column(Text)
    operating_status = Column(String(30), nullable=False)
    verification_status = Column(String(30), nullable=False)


class FishingBoat(Base):
    __tablename__ = "fishing_boats"
    __table_args__ = (CheckConstraint("passenger_capacity IS NULL OR passenger_capacity >= 0"),)
    id = Column(Integer, primary_key=True)
    operator_id = Column(ForeignKey("boat_operators.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    boat_type = Column(String(60))
    length_m = Column(Numeric(7, 2))
    width_m = Column(Numeric(7, 2))
    horsepower = Column(Numeric(9, 2))
    passenger_capacity = Column(Integer)
    registration_notes = Column(Text)
    safety_equipment = Column(Text)
    communications = Column(Text)
    fish_finder = Column(Text)
    other_equipment = Column(Text)
    active = Column(Boolean, nullable=False)


class CharterService(Base):
    __tablename__ = "charter_services"
    id = Column(Integer, primary_key=True)
    boat_id = Column(ForeignKey("fishing_boats.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    region_id = Column(ForeignKey("sea_regions.id"))
    duration_minutes = Column(Integer)
    passengers = Column(Integer)
    included = Column(Text)
    excluded = Column(Text)
    booking_notes = Column(Text)
    active = Column(Boolean, nullable=False)


class SpotServiceRelation(Base):
    __tablename__ = "spot_service_relations"
    service_id = Column(ForeignKey("charter_services.id"), primary_key=True)
    spot_id = Column(ForeignKey("sea_spot_profiles.spot_id"), primary_key=True, index=True)


class SpotSource(Base):
    __tablename__ = "spot_sources"
    id = Column(Integer, primary_key=True)
    spot_id = Column(ForeignKey("fishing_spots.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False)
    title = Column(String(200), nullable=False)
    url = Column(String(2000), nullable=False)
    published_on = Column(Date)
    notes = Column(Text)


class SpotVerification(Base):
    __tablename__ = "spot_verifications"
    id = Column(Integer, primary_key=True)
    spot_id = Column(ForeignKey("fishing_spots.id"), nullable=False, index=True)
    source_id = Column(ForeignKey("spot_sources.id"), nullable=False)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    subject = Column(String(40), nullable=False)
    result = Column(String(30), nullable=False)
    notes = Column(Text, nullable=False)
    verified_at = Column(DateTime(timezone=True), nullable=False)


class SalinityObservation(Base):
    __tablename__ = "spot_salinity_observations"
    __table_args__ = (CheckConstraint("salinity_value >= 0"),)
    id = Column(Integer, primary_key=True)
    spot_id = Column(ForeignKey("fishing_spots.id"), nullable=False, index=True)
    source_id = Column(ForeignKey("spot_sources.id"), nullable=False)
    salinity_value = Column(Numeric(10, 4), nullable=False)
    salinity_unit = Column(String(20), nullable=False)
    salinity_observed_at = Column(DateTime(timezone=True), nullable=False)


class PublicPosition(Base):
    """Approved publication geometry, separate from the recorded location."""
    __tablename__ = "spot_public_positions"
    spot_id = Column(ForeignKey("fishing_spots.id"), primary_key=True)
    source_id = Column(ForeignKey("spot_sources.id"), nullable=False)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    accuracy = Column(String(20), nullable=False)
    latitude = Column(Numeric(10, 6), nullable=False)
    longitude = Column(Numeric(10, 6), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class SpotMedia(Base):
    __tablename__ = "spot_media_assets"
    key = Column(String(32), primary_key=True)
    owner_id = Column(ForeignKey("users.id"), nullable=False)
    kind = Column(String(12), nullable=False)
    approved = Column(Boolean, nullable=False, default=False)
    consent = Column(Boolean, nullable=False, default=False)


class CharterRate(Base):
    __tablename__ = "charter_service_rates"
    __table_args__ = (CheckConstraint("amount >= 0 AND ends_on >= starts_on"),)
    id = Column(Integer, primary_key=True)
    service_id = Column(ForeignKey("charter_services.id"), nullable=False, index=True)
    kind = Column(String(16), nullable=False)
    currency = Column(String(3), nullable=False)
    unit = Column(String(24), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=False)
    source = Column(String(500), nullable=False)


class PrivatePosition(Base):
    __tablename__ = "spot_private_positions"
    spot_id = Column(ForeignKey("fishing_spots.id"), primary_key=True)
    source_id = Column(ForeignKey("spot_sources.id"), nullable=False)
    latitude = Column(Numeric(10, 6), nullable=False)
    longitude = Column(Numeric(10, 6), nullable=False)
    coordinate_crs = Column(String(16), nullable=False)


class CatchPublication(Base):
    __tablename__ = "catch_publications"
    log_id = Column(ForeignKey("catch_logs.id", ondelete="CASCADE"), primary_key=True)
    consent = Column(Boolean, nullable=False, default=False)
    reviewer_id = Column(ForeignKey("users.id"))


class FleetReview(Base):
    """Time-limited publication decision for exactly one fleet resource."""
    __tablename__ = "sea_fleet_reviews"
    __table_args__ = (CheckConstraint(
        "(CASE WHEN operator_id IS NULL THEN 0 ELSE 1 END + CASE WHEN boat_id IS NULL THEN 0 ELSE 1 END + "
        "CASE WHEN service_id IS NULL THEN 0 ELSE 1 END + CASE WHEN rate_id IS NULL THEN 0 ELSE 1 END) = 1"),)
    id = Column(Integer, primary_key=True)
    operator_id = Column(ForeignKey("boat_operators.id"), index=True)
    boat_id = Column(ForeignKey("fishing_boats.id"), index=True)
    service_id = Column(ForeignKey("charter_services.id"), index=True)
    rate_id = Column(ForeignKey("charter_service_rates.id"), index=True)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    evidence = Column(Text, nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    approved = Column(Boolean, nullable=False)
    retired_at = Column(DateTime(timezone=True))
    photo_key = Column(ForeignKey("spot_media_assets.key"))


class FleetContact(Base):
    __tablename__ = "sea_fleet_contacts"
    __table_args__ = (CheckConstraint("ends_at > starts_at"),)
    id = Column(Integer, primary_key=True)
    operator_id = Column(ForeignKey("boat_operators.id"), nullable=False, index=True)
    service_id = Column(ForeignKey("charter_services.id"), index=True)
    channel = Column(String(12), nullable=False)
    value = Column(String(80), nullable=False)
    grantor = Column(String(100), nullable=False)
    evidence = Column(Text, nullable=False)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))
    revoked_by = Column(ForeignKey("users.id"))


class FleetFeedback(Base):
    __tablename__ = "sea_fleet_feedback"
    id = Column(Integer, primary_key=True)
    operator_id = Column(ForeignKey("boat_operators.id"), nullable=False, index=True)
    comment_id = Column(ForeignKey("comments.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("operator_id", "comment_id"),)
    reviewed_content = Column(Text, nullable=False)
    reviewer_id = Column(ForeignKey("users.id"), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=False)
    active = Column(Boolean, nullable=False)


class SeaCatchProfile(Base):
    __tablename__ = "sea_catch_profiles"
    log_id = Column(ForeignKey("catch_logs.id", ondelete="CASCADE"), primary_key=True)
    method = Column(String(30))
    depth_m = Column(Numeric(8, 2))
    lure = Column(String(100))
    rig = Column(String(100))
    tide_source = Column(String(24))
    __table_args__ = (CheckConstraint("depth_m >= 0"),)


class SeaCatchSpecies(Base):
    __tablename__ = "sea_catch_species"
    log_id = Column(ForeignKey("sea_catch_profiles.log_id", ondelete="CASCADE"), primary_key=True)
    species_id = Column(ForeignKey("fish_species.id"), primary_key=True, index=True)


class SeaCatchSubmission(Base):
    __tablename__ = "sea_catch_submissions"
    user_id = Column(ForeignKey("users.id"), primary_key=True)
    request_key = Column(String(36), primary_key=True)
    log_id = Column(ForeignKey("catch_logs.id", ondelete="CASCADE"), nullable=False, unique=True)
    payload_hash = Column(String(64), nullable=False)
