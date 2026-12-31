"""Visitor queries use the same publication policy as the original spot directory."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode
import unicodedata

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload, undefer

from app.api.spots import public_user_nickname
from app.models import CatchLog, FishingSpot, FishSpecies, sea as db
from app.schemas.sea import Depth, Method, PlaceType, PositiveId
from app.services.public_spots import public_catch_condition, public_conditions, public_geometry_condition, public_spot, verified_access_condition, display_status_expression
from app.services import sea_catches, sea_fleet as fleet, fishing_taxonomy as classifications
from app.services.spot_media import allowed_urls

METHODS = dict(boat="船钓", shore="岸钓", rock="矶钓", raft="筏钓", lure="路亚", jigging="铁板", bottom="船底钓")
TYPES = dict(nearshore_reef="近海礁石区", deep_reef="深水礁石区", wreck="沉船区", artificial_reef="人工鱼礁",
             aquaculture="养殖区", trench="海沟", breakwater="防波堤", estuary="河口", island_coast="海岛岸线", sand="近海沙底")
ROLES = dict(region="地区", island="海岛", port="渔港", marine_ranch="海洋牧场", aquaculture="养殖区",
             fishing_spot="作钓钓点", boarding_site="登船地点")
STATUS = dict(confirmed_fishing="可垂钓", conditional_fishing="需许可或购票", prohibited="禁钓", unknown="待核实")
PROFILE = db.SeaSpotProfile
MAP_LIMIT = 200

# Keep old sea method codes usable by matching only confirmed equivalent labels.
SEA_METHOD_TERMS = {
    "boat": "scene:boat", "shore": "scene:shore", "raft": "scene:raft",
    "rock": "topic:rock", "lure": "channel:lure", "jigging": "method:jigging",
    "bottom": "method:boat_bottom",
}



class Filters(BaseModel):
    q: str | None = Field(None, max_length=100)
    term: tuple[str, ...] = Field(default=(), max_length=16)
    area_id: PositiveId | None = None
    region_id: PositiveId | None = None
    species_id: PositiveId | None = None
    method: Method | None = None
    kind: PlaceType | None = None
    status: Literal["unknown","location_only","conditional_fishing","confirmed_fishing","prohibited"] | None = None
    month: int | None = Field(None, ge=1, le=12)
    min_depth: Depth | None = None
    max_depth: Depth | None = None
    has_service: bool | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.min_depth is not None and self.max_depth is not None and self.min_depth > self.max_depth:
            raise ValueError("水深范围无效")
        return self

    def url(self, path, **changes):
        params = self.model_dump(exclude_none=True)
        params.update(changes)
        query = urlencode({key: value for key, value in params.items() if value is not None}, doseq=True)
        return path + ("?" + query if query else "")


def filters(request: Request):
    try:
        params = {key: value.strip() for key, value in request.query_params.items() if key != "term" and value.strip()}
        params["term"] = [value for value in request.query_params.getlist("term") if value]
        return Filters.model_validate(params)
    except ValidationError:
        raise HTTPException(422, "筛选条件无效，请检查地区、方式和水深范围") from None


def services_query():
    return fleet.spot_services()


def matched(f, include_prohibited=False):
    query = select(FishingSpot.id).join(PROFILE).where(*public_conditions(include_prohibited=include_prohibited))
    if f.q:
        region_scope = select(db.SeaRegion.code).where(db.SeaRegion.id == PROFILE.region_id).correlate(PROFILE).scalar_subquery()
        alias = select(db.SpeciesAlias.species_id).where(
            db.SpeciesAlias.normalized_name == unicodedata.normalize("NFKC", f.q).casefold(),
            or_(db.SpeciesAlias.region_scope == "global", db.SpeciesAlias.region_scope == region_scope)
        ).correlate(PROFILE)
        species = select(db.SpotSpecies.spot_id).join(FishSpecies).where(
            or_(FishSpecies.name.contains(f.q, autoescape=True), db.SpotSpecies.species_id.in_(alias))
        ).correlate(PROFILE)
        query = query.where(or_(FishingSpot.id.in_(species), *(c.contains(f.q, autoescape=True) for c in
                                  (FishingSpot.name, FishingSpot.city, FishingSpot.district, FishingSpot.target_species))))
    if f.region_id is not None:
        query = query.where(PROFILE.region_id == f.region_id)
    if f.status == "location_only":
        query = query.where(FishingSpot.fishing_status == "location_only")
    elif f.status:
        query = query.where(display_status_expression() == f.status)
    if f.area_id:
        tree = select(db.SeaArea.id).where(db.SeaArea.id == f.area_id).cte(recursive=True)
        tree = tree.union(select(db.SeaArea.id).join(tree, db.SeaArea.parent_id == tree.c.id))
        query = query.where(PROFILE.area_id.in_(select(tree.c.id)))
    for column, value in ((db.SpotSpecies.species_id, f.species_id), (db.SpotMonth.month, f.month),
                          (db.SpotMethod.method, f.method), (db.SpotType.kind, f.kind)):
        if value is not None:
            query = query.where(FishingSpot.id.in_(select(column.table.c.spot_id).where(column == value)))
    if f.min_depth is not None:
        query = query.where(PROFILE.depth_max_m >= f.min_depth)
    if f.max_depth is not None:
        query = query.where(PROFILE.depth_min_m <= f.max_depth)
    if f.has_service is not None:
        exists = services_query().where(db.SpotServiceRelation.spot_id == FishingSpot.id).exists()
        query = query.where(exists if f.has_service else ~exists)
    return query


def legacy_classification(keys):
    methods = [method for method, key in SEA_METHOD_TERMS.items() if key in keys]
    condition = select(db.SpotMethod.spot_id).where(
        db.SpotMethod.spot_id == FishingSpot.id, db.SpotMethod.method.in_(methods)
    ).exists()
    return or_(condition, FishingSpot.water_type == "sea") if "channel:sea" in keys else condition


async def classified_matches(session, f, include_prohibited=False):
    return await classifications.apply_filters(session, matched(f, include_prohibited), "fishing_spots", FishingSpot.id, f.term,
                                                compatibility=legacy_classification)


async def rows(session, query):
    return (await session.execute(query)).all()


async def taxonomy(session, ids):
    applied = await classifications.for_owners(session, "fishing_spots", ids)
    info = {spot_id: dict(methods=[], types=[], months=[], species=[], classification=applied.get(spot_id, []))
            for spot_id in ids}
    if not info:
        return info
    for key, col in (("methods", db.SpotMethod.method), ("types", db.SpotType.kind), ("months", db.SpotMonth.month)):
        id_col = col.table.c.spot_id
        for spot_id, value in await rows(session, select(id_col, col).where(id_col.in_(ids)).order_by(col)):
            info[spot_id][key].append(value)
    for spot_id, fish_id, name in await rows(session, select(db.SpotSpecies.spot_id, FishSpecies.id, FishSpecies.name)
            .join(FishSpecies).where(db.SpotSpecies.spot_id.in_(ids)).order_by(FishSpecies.name)):
        info[spot_id]["species"].append(dict(id=fish_id,name=name))
    return info


async def cards(session, f, offset=0, limit=24, spot_id=None, featured=False):
    identity_date = (select(db.SpotVerification.verified_at).where(
        db.SpotVerification.spot_id == FishingSpot.id, db.SpotVerification.subject == "identity",
        db.SpotVerification.result == "verified").order_by(db.SpotVerification.id.desc()).limit(1)
        .correlate(FishingSpot).scalar_subquery())
    last_review = func.coalesce(identity_date, FishingSpot.last_verified_at)
    query = (select(FishingSpot, PROFILE, db.SeaArea.name, db.SeaRegion.name, identity_date).select_from(FishingSpot).join(PROFILE,PROFILE.spot_id == FishingSpot.id)
             .outerjoin(db.SeaArea, PROFILE.area_id == db.SeaArea.id)
             .outerjoin(db.SeaRegion, PROFILE.region_id == db.SeaRegion.id)
             .where(FishingSpot.id.in_(await classified_matches(session, f, include_prohibited=True)))
             .options(selectinload(FishingSpot.user), selectinload(FishingSpot.public_position),
                      undefer(FishingSpot.water_environment)))
    if spot_id is not None:
        query = query.where(FishingSpot.id == spot_id)
    if featured:
        query = query.where(PROFILE.role == "fishing_spot", last_review.is_not(None),
                            verified_access_condition())
        query = query.order_by(last_review.desc())
    else:
        query = query.order_by((display_status_expression() == "confirmed_fishing").desc(),
                               (display_status_expression() == "conditional_fishing").desc())
    found = await rows(session, query.order_by(FishingSpot.id).offset(offset).limit(limit+1))
    page = found[:limit]
    media = await allowed_urls(session, (spot.image_url for spot, *_ in page), "spots")
    info = await taxonomy(session, [spot.id for spot, *_ in page])
    items = []
    for spot, profile, area, region, review in page:
        item = public_spot(spot, public_user_nickname(spot.user), media)
        item.update(info[spot.id], area_name=area, region_name=region, role=profile.role,
                    depth_min_m=profile.depth_min_m, depth_max_m=profile.depth_max_m)
        if spot_id is not None:
            item["identity_reviewed_at"] = review
            item.update({k:getattr(profile,k) for k in ("terrain","seabed","current_notes","tide_conditions",
                                                       "techniques","equipment","precautions")})
            item["services"] = [dict(id=i,name=n) for _,i,n in await rows(session,
                services_query().where(db.SpotServiceRelation.spot_id == spot_id).order_by(db.CharterService.id))]
        items.append(item)
    return items, len(found) > limit


async def directory(session):
    fish = (select(FishSpecies.id, FishSpecies.name).join(db.SpotSpecies)
            .where(db.SpotSpecies.spot_id.in_(matched(Filters()))).distinct().order_by(FishSpecies.name))
    return dict(areas=await rows(session,select(db.SeaArea.id,db.SeaArea.name).order_by(db.SeaArea.id)),
                regions=await rows(session,select(db.SeaRegion.id,db.SeaRegion.name).order_by(db.SeaRegion.name)),
                fishes=await rows(session,fish))


def catch_query():
    return (select(CatchLog.id, CatchLog.spot_id, FishingSpot.name, CatchLog.fishing_at,
                   CatchLog.species, CatchLog.quantity, CatchLog.weight)
            .select_from(CatchLog).join(FishingSpot,FishingSpot.id == CatchLog.spot_id).join(PROFILE,PROFILE.spot_id == FishingSpot.id).where(CatchLog.id.in_(sea_catches.public_ids(sea_catches.CatchFilters()))))


async def catch_summaries(session,query):
    records=[dict(row) for row in (await session.execute(query)).mappings()]
    extra=await sea_catches.profiles(session,[r["id"] for r in records if not r["species"]])
    for record in records:
        if record["id"] in extra:
            record["species"]="、".join(fish["name"] for fish in extra[record["id"]]["species"])
    return records


async def home_data(session):
    month = datetime.now(timezone(timedelta(hours=8))).month
    today = sea_catches.local_date(datetime.now(timezone.utc))
    recent = catch_query().where(verified_access_condition(), CatchLog.fishing_at >= sea_catches.midnight(today-timedelta(days=29)))
    popularity = (recent.with_only_columns(PROFILE.region_id.label("region_id"),func.count().label("total"))
                 .group_by(PROFILE.region_id).subquery())
    popular = await rows(session,select(db.SeaRegion.id,db.SeaRegion.name,popularity.c.total)
                         .join(popularity,popularity.c.region_id == db.SeaRegion.id)
                         .order_by(popularity.c.total.desc(),db.SeaRegion.id).limit(7))
    charters = await rows(session,fleet.query("services").with_only_columns(fleet.S.id,fleet.S.name)
                          .order_by(fleet.S.id).limit(6))
    return dict(featured=(await cards(session,Filters(),limit=4,featured=True))[0],
                seasonal=(await cards(session,Filters(month=month),limit=4,featured=True))[0],
                month=month, popular=popular, charters=charters,
                catches=await catch_summaries(session,recent.order_by(CatchLog.fishing_at.desc(),CatchLog.id.desc()).limit(6)))


def marker_kind(types, methods, role):
    if "wreck" in types:
        return "wreck"
    if any(v in types for v in ("nearshore_reef","deep_reef","artificial_reef")):
        return "reef"
    if "aquaculture" in types or role == "aquaculture":
        return "farm"
    if "boat" in methods:
        return "boat"
    return "shore" if {"rock","shore"}.intersection(methods) else "other"


async def map_data(session, f, west, south, east, north, zoom):
    if south >= north or east == west:
        raise HTTPException(422, "地图范围无效")
    p = db.PublicPosition
    # Only the separately granted geometry may participate, including in aggregates and viewport tests.
    lon = p.longitude.between(west,east) if west < east else or_(p.longitude >= west,p.longitude <= east)
    query = (select(p.spot_id, FishingSpot.name, PROFILE.role, p.latitude, p.longitude, p.accuracy)
             .select_from(p).join(FishingSpot, FishingSpot.id == p.spot_id).join(PROFILE)
             .where(FishingSpot.id.in_(await classified_matches(session, f)), public_geometry_condition(),
                    p.latitude.between(south,north),lon))
    if zoom < 9:
        size = max(1, 90 / (2 ** zoom))
        cell_y = func.floor((p.latitude + 90)/size)
        cell_x = func.floor((p.longitude + 180)/size)
        groups = await rows(session,query.with_only_columns(func.avg(p.latitude),func.avg(p.longitude),func.count())
                            .group_by(cell_y,cell_x).order_by(cell_y,cell_x).limit(MAP_LIMIT+1))
        return dict(mode="clusters",truncated=len(groups)>MAP_LIMIT,items=[
            dict(lat=float(y),lng=float(x),count=n) for y,x,n in groups[:MAP_LIMIT]])
    points = await rows(session,query.order_by(p.spot_id).limit(MAP_LIMIT+1))
    info = await taxonomy(session,[p.spot_id for p in points[:MAP_LIMIT]])
    items = []
    for spot_id,name,role,y,x,accuracy in points[:MAP_LIMIT]:
        terms = info[spot_id]
        items.append(dict(id=spot_id,name=name,role=role,lat=float(y),lng=float(x),accuracy=accuracy,
                          kind=marker_kind(terms["types"],terms["methods"],role),
                          types=terms["types"],methods=terms["methods"],classification=terms["classification"]))
    return dict(mode="points",truncated=len(points)>MAP_LIMIT,items=items)
