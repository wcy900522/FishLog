"""Fail-closed projections shared by the legacy and sea discovery APIs."""
from datetime import datetime, timezone
import re
from sqlalchemy import and_, case, func, or_, select
from app.core.spot_water import spot_water_type
from app.models import FishingSpot, CatchLog
from app.models.sea import CatchPublication, PublicPosition
from app.services.weather_forecast import FIELDS, HOURLY

MEDIA_PATH = re.compile(r"/media/(spots|logs)/[0-9a-f]{32}")
POINT_ACCESS = ("confirmed_fishing", "conditional_fishing")
BLOCKED = {"prohibited", "restricted"}


def verified_access_condition():
    return and_(FishingSpot.fishing_status.in_(POINT_ACCESS), FishingSpot.fishing_status_source.is_not(None),
                FishingSpot.fishing_status_source != "", FishingSpot.last_verified_at.is_not(None))


def display_status_expression():
    return case((and_(FishingSpot.fishing_status.in_((*POINT_ACCESS, "prohibited")),
                      FishingSpot.fishing_status_source.is_not(None), FishingSpot.fishing_status_source != "",
                      FishingSpot.last_verified_at.is_not(None)), FishingSpot.fishing_status), else_="unknown")


def display_status(spot):
    if spot.fishing_status in (*POINT_ACCESS, "prohibited") and spot.fishing_status_source and spot.last_verified_at:
        return spot.fishing_status
    return "unknown"


def public_conditions(include_prohibited=False):
    blocked = {"restricted"} if include_prohibited else BLOCKED
    return (FishingSpot.publish_status == "published", ~FishingSpot.fishing_status.in_(blocked),
            func.coalesce(FishingSpot.catalog_data["sensitive"].as_boolean(), False).is_(False),
            func.coalesce(FishingSpot.catalog_data["next_review_at"].as_string(), "9999-12-31") >= datetime.now(timezone.utc).date().isoformat(),
            func.coalesce(FishingSpot.catalog_data["operating_status"].as_string(), "") != "closed")


def public_catch_condition():
    grant = select(CatchPublication.log_id).where(CatchPublication.log_id == CatchLog.id,
        CatchPublication.consent.is_(True), CatchPublication.reviewer_id.is_not(None)).exists()
    return and_(CatchLog.fishing_at <= datetime.now(timezone.utc).replace(tzinfo=None), grant)


def published(spot, include_prohibited=False):
    if spot is None:
        return False
    data = spot.catalog_data or {}
    return (spot.publish_status == "published" and spot.fishing_status not in ({"restricted"} if include_prohibited else BLOCKED)
            and (data.get("next_review_at") or "9999-12-31") >= datetime.now(timezone.utc).date().isoformat()
            and not data.get("sensitive") and data.get("operating_status") != "closed")


def public_geometry_condition():
    return and_(PublicPosition.expires_at > datetime.now(timezone.utc),
                or_(PublicPosition.accuracy == "area_reference",
                    and_(PublicPosition.accuracy == "point", verified_access_condition())))


def safe_location(spot):
    data = spot.catalog_data or {}
    if not published(spot):
        return None
    permit = spot.public_position
    if permit is None:
        return None
    expiry = permit.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    deadline = data.get("next_review_at")
    if deadline and str(deadline) < datetime.now(timezone.utc).date().isoformat():
        return None
    if expiry <= datetime.now(timezone.utc):
        return None
    if permit.accuracy == "point" and (
        display_status(spot) not in POINT_ACCESS
    ):
        return None
    return permit if permit.accuracy in {"point", "area_reference"} else None


def approved_urls(value, allowed):
    entries = value.split(",") if isinstance(value, str) else value or []
    return [url for url in entries if isinstance(url, str) and url in allowed]


def public_spot(spot, nickname, allowed_media=()):
    result = {field: getattr(spot, field) for field in (
        "id", "name", "province", "city", "district", "sea_area", "coastal_area", "location_type",
        "water_type", "water_environment", "target_species", "best_season", "tags", "description", "created_at",
        "publish_status", "verification_level", "fishing_status", "last_verified_at")}
    result["fishing_status"] = display_status(spot)
    result["fishing_status_source"] = spot.fishing_status_source if result["fishing_status"] != "unknown" else None
    if result["fishing_status"] == "unknown":
        result["last_verified_at"] = None
    result["water_type"] = spot_water_type(result["water_type"], result["water_environment"])
    permit = safe_location(spot)
    exact = permit is not None and permit.accuracy == "point"
    result.update(user_nickname=nickname, image_url=",".join(approved_urls(spot.image_url, allowed_media)) or None,
                  latitude=float(permit.latitude) if exact else None, longitude=float(permit.longitude) if exact else None,
                  direct_navigation=exact, coordinates_verified=exact, coordinate_crs="WGS84" if exact else "UNKNOWN",
                  coordinate_source="reviewed" if exact else "unverified",
                  location_accuracy=permit.accuracy if permit else None,
                  catalog_data={"coordinate_accuracy": permit.accuracy} if permit else None)
    if permit and permit.accuracy == "area_reference":
        result["area_reference"] = {"latitude": float(permit.latitude), "longitude": float(permit.longitude)}
    return result


def public_log(log, nickname, allowed_media=()):
    result = {field: getattr(log, field) for field in (
        "id", "user_id", "spot_id", "fishing_at", "duration", "species", "quantity", "weight",
        "temperature", "wind_speed", "pressure", "created_at")}
    from app.core.time import aware_utc
    for field in ("fishing_at", "created_at"):
        if result[field] is not None: result[field] = aware_utc(result[field])
    result.update(weather_snapshot=None, user_nickname=nickname, photo_urls=approved_urls(log.photo_urls, allowed_media),
                  classification=getattr(log, 'classification', []))
    return result


def scalars(data, keys):
    return {k: data[k] for k in keys if k in data and isinstance(data[k], (str, int, float, bool, type(None)))}


def weather_view(data):
    result = scalars(data, (*HOURLY, "status", "source", "observed_at", "retrieved_at", "timezone",
        "forecast_valid_at", "model_updated_at", "data_kind", "cache", "error_code", "retry_after_seconds",
        "cache_age_seconds", "refreshing", "city_reference", "city_observed_at", "weather"))
    result["hourly"] = [scalars(row, (*HOURLY, "weather", "time")) for row in data.get("hourly", []) if isinstance(row, dict)]
    result["daily"] = [scalars(row, ("time", "sunrise", "sunset")) for row in data.get("daily", []) if isinstance(row, dict)]
    for key, keys in [("field_sources", FIELDS), ("units", HOURLY), ("provider_status", ("open_meteo", "met_norway")),
                      ("pressure_trend", ("delta_hpa", "start", "end", "kind")), ("forecast_now", (*HOURLY, "time"))]:
        if isinstance(data.get(key), dict):
            result[key] = scalars(data[key], keys)
    return result
