"""Stage imports in the existing batch journal. Apply and revert whole batches."""
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import unicodedata
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from app.models import FishingSpot, FishSpecies, CatchLog, SpotReview, SpotImportBatch
from app.models import sea as db
from app.services import sea_sheet as sheet
from app.services.spot_catalog import digest, normalize_name, snapshot, lock_import_keys

KIND = "sea_v1"
TTL = timedelta(minutes=30)


def identity(base):
    return (base["province"], base["city"], normalize_name(base["name"]))


async def evaluate(session, items):
    keys = [i["data"]["key"] for i in items]
    names = [identity(i["data"]["base"]) for i in items]
    counts, key_counts = Counter(names), Counter(keys)
    existing = (await session.scalars(select(FishingSpot).where(or_(FishingSpot.catalog_key.in_(keys),
                                                                    FishingSpot.city.in_({n[1] for n in names}))))).all()
    used = {p.catalog_key for p in existing if p.catalog_key}
    seen = {(p.province, p.city, normalize_name(p.name)) for p in existing}
    species_names = {s for i in items for s in i["data"]["species"]}
    canon = dict((await session.execute(select(FishSpecies.name, FishSpecies.id).where(FishSpecies.name.in_(species_names)))).all())
    def norm(s): return unicodedata.normalize("NFKC", s).casefold().strip()
    aliases = (await session.scalars(select(db.SpeciesAlias).where(db.SpeciesAlias.normalized_name.in_({norm(s) for s in species_names})))).all()
    areas = (await session.scalars(select(db.SeaArea))).all()
    regions = (await session.scalars(select(db.SeaRegion))).all()
    errors = []
    for item in items:
        d = item["data"]
        key = identity(d["base"])
        issues = []
        if counts[key] > 1 or key_counts[d["key"]] > 1:
            issues.append("文件中资料标识或同城名称重复")
        if d["key"] in used or key in seen:
            issues.append("已有相同资料标识或同城同名地点，请核对原记录")
        profile = d["profile"]
        region_ids = [r for r in regions if r.province == key[0] and r.city == key[1] and r.kind ==
                      "administrative" and (r.district or "") == (d["base"].get("district") or "")]
        profile["region_id"] = region_ids[0].id if len(region_ids) == 1 else None
        matched = [a.id for a in areas if d["area"] in {a.name, a.code}]
        if len(matched) > 1:
            issues.append("海域名称有歧义，请使用唯一海域代码")
        profile["area_id"] = matched[0] if len(matched) == 1 else None
        resolved = set()
        for name in d["species"]:
            local = region_ids[0].code if len(region_ids) == 1 else None
            matches = [a for a in aliases if a.normalized_name == norm(name)]
            chosen = {a.species_id for a in matches if local and a.region_scope == local}
            chosen = chosen or ({canon[name]} if name in canon else {
                                a.species_id for a in matches if a.region_scope == "global"})
            if len(chosen) == 1:
                resolved.update(chosen)
            else:
                issues.append(f"鱼种“{name}”需要在统一鱼种或地区别名中确认")
        profile["species_ids"] = sorted(resolved)
        if issues:
            errors.append({"line": item["line"], "name": d["base"]["name"], "error": "；".join(issues)})
    return errors


def info(batch):
    return dict(id=batch.id, status=batch.status, created_at=batch.created_at, actor_id=batch.actor_id, **batch.summary)


async def preview(session, content, filename, mapping, actor):
    headers, rows = sheet.spreadsheet(content, filename)
    mapping = sheet.map_columns(headers, sheet.suggested(headers) if mapping is None else mapping)
    entries, errors = [], []
    for line, original in rows:
        mapped = {dest: original.get(src, "") for src, dest in mapping.items()}
        try:
            entries.append({"line": line, "data": sheet.parse_row(mapped), "raw": original})
        except (ValueError, KeyError) as exc:
            errors.append({"line": line, "name": mapped.get("name", ""), "error": sheet.row_error(exc)})
    errors.extend(await evaluate(session, entries))
    batch_id = str(uuid5(NAMESPACE_URL, "anglrlog/sea/v1/"+digest([headers, mapping, rows])))
    preview_rows = [{"line": i["line"], "name": i["data"]["base"]["name"], "role": i["data"]["profile"]["role"],
                     "accuracy": (i["data"]["location"] or {}).get("accuracy", "unverified")} for i in entries]
    now = datetime.utcnow()
    summary = dict(kind=KIND, filename=Path(filename).name[:140], total=len(rows), errors=errors,
                   invalid=len({e["line"] for e in errors}), ready=len(rows)-len({e["line"] for e in errors}),
                   applied=0, rows=preview_rows, headers=headers, mapping=mapping, preview_hash=digest([entries, errors]),
                   expires=(now+TTL).isoformat(), previewed_by=actor)
    data = dict(id=batch_id, actor_id=actor, created_at=now, status="invalid" if errors else "preview", summary=summary,
                entries={"items": entries, "failed_rows": [[n, r] for n, r in rows if any(e["line"] == n for e in errors)]})
    await session.execute(insert(SpotImportBatch).values(**data).on_conflict_do_nothing(index_elements=["id"]))
    batch = await get_batch(session, batch_id, lock=True)
    if batch.status in {"preview", "invalid"}:
        batch.status, batch.summary, batch.entries = data["status"], summary, data["entries"]
    await session.commit()
    return info(batch)


async def get_batch(session, key, lock=False):
    q = select(SpotImportBatch).where(SpotImportBatch.id == key)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    batch = await session.scalar(q)
    if not batch or batch.summary.get("kind") != KIND:
        raise HTTPException(404, "海钓批次不存在")
    return batch


async def insert_candidate(session, item):
    d = item["data"]
    position = d["location"]
    meta = dict(d["catalog"])
    # Original claims and attachments are available to administrators in the batch only.
    meta.pop("public_contact", None)
    meta.pop("vessel_information", None)
    meta.pop("price_range", None)
    meta.update(rights_cleared=False, coordinate_accuracy="unverified", geometry_type="unknown")
    if position and position["accuracy"] == "area_reference":
        meta["intake_area_reference"] = position
    spot = FishingSpot(**d["base"], catalog_key=d["key"], water_type=d["water_type"], sea_area=d["area"],
                       fishing_status=d["status"], publish_status="pending_review", description=d["description"],
                       catalog_data=meta, location_type=d["profile"]["role"])
    session.add(spot)
    await session.flush()
    profile = d["profile"]
    assoc = {"methods": (db.SpotMethod, "method"), "types": (db.SpotType, "kind"),
             "species_ids": (db.SpotSpecies, "species_id")}
    session.add(db.SeaSpotProfile(spot_id=spot.id, **
                {k: v for k, v in profile.items() if k not in {*assoc, "months", "water_environment"}}))
    await session.flush()
    for k, (model, field) in assoc.items():
        for value in set(profile[k]):
            session.add(model(spot_id=spot.id, **{field: value}))
    for source in d["sources"]:
        record = db.SpotSource(spot_id=spot.id, **{k: v for k,
                               v in source.items() if k not in {"ref", "published_on"}})
        if source.get("published_on"):
            record.published_on = datetime.fromisoformat(source["published_on"]).date()
        session.add(record)
        if position and position["accuracy"] == "point" and source["ref"] == position["source_ref"]:
            await session.flush()
            session.add(db.PrivatePosition(spot_id=spot.id, source_id=record.id, coordinate_crs="WGS84",
                                           latitude=position["latitude"], longitude=position["longitude"]))
    return spot


async def fingerprints(session, spots):
    ids = [s.id for s in spots]
    env = dict((await session.execute(select(FishingSpot.id, FishingSpot.water_environment).where(FishingSpot.id.in_(ids)))).all())
    states = {s.id: [snapshot(s), env[s.id]] for s in spots}
    for model in [db.SeaSpotProfile, db.SpotMethod, db.SpotType, db.SpotMonth, db.SpotSpecies, db.SpotSource,
                  db.PrivatePosition, db.SalinityObservation, db.SpotVerification, db.PublicPosition,
                  db.SpotServiceRelation, SpotReview, CatchLog]:
        cols = list(model.__table__.columns)
        if model in (CatchLog, SpotReview):
            cols = [model.spot_id, model.id]
        q = select(*cols).where(model.spot_id.in_(ids)).order_by(*model.__table__.primary_key.columns)
        grouped = {key: [] for key in ids}
        for row in (await session.execute(q)).mappings():
            grouped[row["spot_id"]].append(dict(row))
        for key, values in grouped.items():
            states[key].append(values)
    for child, parent in (await session.execute(select(FishingSpot.id, FishingSpot.parent_id)
                                                .where(FishingSpot.parent_id.in_(ids)).order_by(FishingSpot.id))).all():
        states[parent].append(child)
    return {str(key): digest(value) for key, value in states.items()}


async def apply_batch(session, key, token, actor):
    batch = await get_batch(session, key, True)
    if batch.summary["preview_hash"] != token:
        raise HTTPException(409, "预览已变化，请重新预览")
    if batch.status == "applied":
        return info(batch)
    if batch.status != "preview" or datetime.fromisoformat(batch.summary["expires"]) < datetime.utcnow():
        raise HTTPException(409, "批次有错误、已撤回或预览过期")
    items = batch.entries["items"]
    await lock_import_keys(session, [(i["data"]["key"], *identity(i["data"]["base"])) for i in items])
    errors = await evaluate(session, items)
    if errors or digest([items, errors]) != token:
        raise HTTPException(409, "地点、鱼种或地区资料已变化，请重新预览")
    try:
        spots = [await insert_candidate(session, i) for i in items]
        await session.flush()
        marks = await fingerprints(session, spots)
        batch.entries = {**batch.entries, "fingerprints": marks}
        batch.summary = {**batch.summary, "applied": len(spots), "applied_by": actor}
        batch.status = "applied"
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "资料已发生冲突，请重新预览") from None
    return info(batch)


async def rollback(session, key, dry_run, actor):
    batch = await get_batch(session, key, True)
    if batch.status == "rolled_back":
        return dict(id=key, status=batch.status, conflicts=[])
    if batch.status != "applied":
        raise HTTPException(409, "仅已入库的批次可回退")
    marks = batch.entries["fingerprints"]
    spots = (await session.scalars(select(FishingSpot).where(FishingSpot.id.in_(list(map(int, marks))))
                                   .order_by(FishingSpot.id).with_for_update().execution_options(populate_existing=True))).all()
    current = await fingerprints(session, spots)
    conflicts = [int(k) for k, v in marks.items() if current.get(k) != v]
    if conflicts and not dry_run:
        raise HTTPException(409, {"message": "地点已编辑、审核或被引用，整批保留", "spot_ids": conflicts})
    if not conflicts and not dry_run:
        for spot in spots:
            spot.publish_status = "archived"
        batch.status = "rolled_back"
        batch.rolled_back_at = datetime.utcnow()
        batch.summary = {**batch.summary, "rolled_back_by": actor}
        await session.commit()
    return dict(id=key, status=batch.status, dry_run=dry_run, conflicts=conflicts, count=len(spots))
