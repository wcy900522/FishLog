from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.orm import aliased

from app.core.fishing_taxonomy import LEGACY_EXTRA
from app.models.taxonomy import ClassificationTerm, LINKS
from app.schemas.taxonomy import TaxonomySelection

TERM = ClassificationTerm.__table__
CHANNEL = "channel:"
TOPIC = "topic:"
LEGACY_WATER = {"river", "lake", "reservoir", "pond", "sea", "brackish", "other"}


def pack(term):
    return {name: getattr(term, name) for name in (
        "key", "dimension", "label", "english", "description", "icon",
        "parent_key", "sort_order", "active", "channels", "aliases", "biological_group", "cover", "redirect_key"
    )}


async def dictionary(session, *, include_inactive=False):
    query = select(ClassificationTerm).order_by(ClassificationTerm.sort_order, ClassificationTerm.key)
    if not include_inactive:
        query = query.where(ClassificationTerm.active)
    return [pack(term) for term in (await session.scalars(query)).all()]


def aliases(term):
    return {value.strip().casefold() for value in (term["label"], term["english"], *term["aliases"]) if value}


async def for_owners(session, owner, ids):
    if not ids:
        return {}
    links = LINKS[owner]
    canonical = aliased(ClassificationTerm)
    terms = await session.execute(
        select(links.c.owner_id, links.c.is_primary, ClassificationTerm, canonical)
        .join(ClassificationTerm, ClassificationTerm.key == links.c.term_key)
        .outerjoin(canonical, canonical.key == ClassificationTerm.redirect_key)
        .where(links.c.owner_id.in_(ids))
        .order_by(links.c.is_primary.desc(), ClassificationTerm.sort_order, ClassificationTerm.key)
    )
    result = defaultdict(list)
    seen = set()
    for owner_id, primary, preserved, target in terms:
        term = target or preserved
        if (owner_id, term.key) in seen:
            continue
        seen.add((owner_id, term.key))
        result[owner_id].append({
            "key": term.key, "label": term.label, "dimension": term.dimension,
            "primary": primary, "active": term.active,
        })
    return result


async def set_selection(session, owner, identifier, selection, *, allowed=None):
    links = LINKS[owner]
    keys = set(selection.terms)
    primary = selection.primary_channel
    if primary:
        if not primary.startswith(CHANNEL):
            raise HTTPException(422, "主频道必须是垂钓频道")
        keys.add(primary)
    if any(len(key) > 96 for key in keys):
        raise HTTPException(422, "分类编码过长")
    existing = set(await session.scalars(select(links.c.term_key).where(links.c.owner_id == identifier)))
    if keys:
        terms = (await session.scalars(select(ClassificationTerm).where(ClassificationTerm.key.in_(keys)))).all()
        if len(terms) != len(keys) or any(
            (not term.active and term.key not in existing) or (allowed and term.dimension not in allowed)
            or (owner == "fish_species" and term.biological_group == "cephalopod")
            for term in terms
        ):
            raise HTTPException(422, "包含不可用或不适用的分类")
    await session.execute(delete(links).where(links.c.owner_id == identifier))
    if keys:
        await session.execute(insert(links), [
            {"owner_id": identifier, "term_key": key, "is_primary": key == primary} for key in sorted(keys)
        ])


def match_any(owner, entities, keys):
    links = LINKS[owner]
    predecessors = select(TERM.c.key).where(TERM.c.redirect_key.in_(keys))
    return select(links.c.owner_id).where(links.c.owner_id == entities,
        or_(links.c.term_key.in_(keys), links.c.term_key.in_(predecessors))).exists()


async def apply_filters(session, query, owner, id_column, terms, *, compatibility=None):
    if not terms:
        return query
    if len(terms) > 16 or any(len(key) > 96 for key in terms):
        raise HTTPException(422, "筛选条件过多")
    canonical = TERM.alias("canonical")
    matches = (await session.execute(
        select(func.coalesce(TERM.c.redirect_key, TERM.c.key), TERM.c.dimension)
        .outerjoin(canonical, canonical.c.key == TERM.c.redirect_key)
        .where(TERM.c.key.in_(set(terms)), or_(TERM.c.active, canonical.c.active))
    )).all()
    if len(matches) != len(set(terms)):
        raise HTTPException(422, "存在无效分类筛选项")
    groups = defaultdict(set)
    for key, dimension in matches:
        groups[dimension].add(key)
    for keys in groups.values():
        matching = match_any(owner, id_column, keys)
        query = query.where(or_(matching, compatibility(keys)) if compatibility else matching)
    return query


async def keyword_keys(session, keyword):
    normalized = keyword.strip().casefold()
    if not normalized:
        return []
    return list(dict.fromkeys(term["redirect_key"] or term["key"]
        for term in await dictionary(session, include_inactive=True)
        if (term["active"] or term["redirect_key"]) and normalized in aliases(term)))[:40]


async def legacy_selection(session, tag):
    options = await dictionary(session)
    if tag in LEGACY_EXTRA:
        active = {term["key"] for term in options}
        return TaxonomySelection(terms=[key for key in LEGACY_EXTRA[tag] if key in active])
    for dimension in ("channel", "content_type", "topic", "method"):
        term = next((item for item in options if item["dimension"] == dimension and tag.casefold() in aliases(item)), None)
        if term:
            return TaxonomySelection(primary_channel=term["key"] if dimension == "channel" else None,
                                     terms=[term["key"]])
    return TaxonomySelection()


async def hydrate(session, owner, records):
    values = await for_owners(session, owner, [record.id for record in records])
    for record in records:
        record.classification = values.get(record.id, [])
    return records



async def set_public_spot(session, post_id, spot_id):
    from app.models import FishingSpot
    from app.models.taxonomy import PostClassificationSpot
    from app.services.public_spots import public_conditions

    table = PostClassificationSpot
    await session.execute(delete(table).where(table.c.post_id == post_id))
    if spot_id is not None:
        visible = await session.scalar(select(FishingSpot.id).where(FishingSpot.id == spot_id, *public_conditions()))
        if not visible:
            raise HTTPException(422, "只能关联公开钓点")
        await session.execute(insert(table).values(post_id=post_id, spot_id=visible))


async def public_post_spot(session, post_id):
    from app.models import FishingSpot
    from app.models.taxonomy import PostClassificationSpot
    from app.services.public_spots import public_conditions

    table = PostClassificationSpot
    return await session.scalar(select(table.c.spot_id).join(FishingSpot, FishingSpot.id == table.c.spot_id)
                                .where(table.c.post_id == post_id, *public_conditions()))
