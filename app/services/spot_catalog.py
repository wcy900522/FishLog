"""Validation, atomic imports and reviewed publication for the existing spot table."""
import csv
import hashlib
import io
import json
import re
from pydantic import ValidationError
from datetime import datetime
from uuid import uuid4
from sqlalchemy import select, text
from app.models import FishingSpot, CatchLog, SpotImportBatch, SpotReview
from app.schemas.spot_catalog import Candidate
from app.services.public_spots import published
from app.models.sea import SeaSpotProfile, SpotSource, PublicPosition

MAX_BYTES = 2 * 1024 * 1024
FIELDS = list(Candidate.model_fields)
SNAPSHOT_FIELDS = FIELDS + ['user_id', 'image_url', 'tags']


def visible(spot, user=None):
    if spot is None:
        return False
    if user and (getattr(user, "is_admin", False) or spot.user_id == user.id):
        return True
    return published(spot)


def snapshot(spot):
    result = {key: getattr(spot, key) for key in SNAPSHOT_FIELDS}
    if getattr(spot, 'fishing_status_source', None) is not None:
        result['fishing_status_source'] = spot.fishing_status_source
    for key in ['latitude', 'longitude']:
        result[key] = round(float(result[key]), 6) if result[key] is not None else None
    if result['last_verified_at']:
        result['last_verified_at'] = result['last_verified_at'].isoformat()
    return result


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()).hexdigest()


def apply_values(spot, values):
    for key, value in values.items():
        if key == 'last_verified_at' and isinstance(value, str):
            value = datetime.fromisoformat(value).replace(tzinfo=None)
        setattr(spot, key, value)


def parse_file(content: bytes, filename: str):
    if len(content) > MAX_BYTES:
        raise ValueError('文件超过 2 MiB')
    decoded = content.decode('utf-8-sig')
    if filename.lower().endswith('.csv'):
        reader = csv.DictReader(io.StringIO(decoded))
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError('CSV 表头缺失或重复')
        rows = list(reader)
        for row in rows:
            for key in row:
                if row[key] == '':
                    row[key] = None
            if isinstance(row.get('catalog_data'), str):
                row['catalog_data'] = json.loads(row['catalog_data'])
    else:
        rows = json.loads(decoded)
        if isinstance(rows, dict) and rows.get('type') == 'FeatureCollection':
            parsed = []
            for feature in rows.get('features', []):
                row = dict(feature['properties'])
                geometry = feature.get('geometry')
                if geometry is not None:
                    if geometry.get('type') != 'Point' or len(geometry.get('coordinates', [])) != 2:
                        raise ValueError('仅接收 WGS84 Point 或 null geometry')
                    lon, lat = geometry['coordinates']
                    if any(row.get(key) is not None and float(row[key]) != float(value) for key, value in [('latitude', lat), ('longitude', lon)]):
                        raise ValueError('GeoJSON 坐标与 properties 不一致')
                    row.update(latitude=lat, longitude=lon)
                elif row.get('latitude') is not None or row.get('longitude') is not None:
                    raise ValueError('null geometry 不得携带坐标')
                parsed.append(row)
            rows = parsed
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError('每批须包含 1–200 条记录')
    return rows


def normalize_name(value):
    return re.sub(r'[\s·・（）()]', '', value).casefold()


def validate_rows(rows):
    valid, errors, seen_keys, seen_names = [], [], set(), set()
    for index, row in enumerate(rows, 1):
        try:
            candidate = Candidate.model_validate(row)
            key = candidate.catalog_key
            name_key = (candidate.province, candidate.city, normalize_name(candidate.name))
            if key in seen_keys or name_key in seen_names:
                raise ValueError('批次内标识或同城名称重复')
            seen_keys.add(key)
            seen_names.add(name_key)
            valid.append(candidate)
        except (ValueError, TypeError) as exc:
            message = '; '.join('.'.join(map(str, e['loc'])) + ': ' + e['msg'] for e in exc.errors(include_input=False)) if isinstance(exc, ValidationError) else str(exc)
            errors.append({'row': index, 'error': message[:1200]})
    return valid, errors


async def lock_import_keys(session, identities):
    if session.get_bind().dialect.name != "postgresql":
        return
    keys=set()
    for key, province, city, name in identities:
        for value in (["spot-key",key], ["spot-name",province,city,normalize_name(name)]):
            keys.add(int.from_bytes(bytes.fromhex(digest(value)[:16]),"big",signed=True))
    if keys:
        await session.execute(text("SELECT pg_advisory_xact_lock(k) FROM "
              "(SELECT unnest(CAST(:keys AS bigint[])) AS k ORDER BY k) ordered_keys"), {"keys":sorted(keys)})


async def import_candidates(session, rows, actor_id, dry_run=True, expected_hash=None):
    candidates, errors = validate_rows(rows)
    if not dry_run:
        await lock_import_keys(session, [(c.catalog_key,c.province,c.city,c.name) for c in candidates])
    # Related parents may span cities; read their chain and lock only rows touched by this batch.
    if not dry_run and candidates:
        keys=[c.catalog_key for c in candidates]
        await session.execute(select(FishingSpot.id).where(FishingSpot.catalog_key.in_(keys)).order_by(FishingSpot.id).with_for_update())
    existing = (await session.execute(select(FishingSpot).order_by(FishingSpot.id))).scalars().all()
    sea_ids=set((await session.scalars(select(SeaSpotProfile.spot_id).join(FishingSpot)
                        .where(FishingSpot.catalog_key.in_([c.catalog_key for c in candidates])))).all())
    by_key = {s.catalog_key: s for s in existing if s.catalog_key}
    reviewed_ids = set((await session.execute(select(SpotReview.spot_id).where(SpotReview.status == 'accepted'))).scalars().all())
    changes, results = [], []
    for candidate in candidates:
        old = by_key.get(candidate.catalog_key)
        next_value = candidate.model_dump(mode='json')
        next_value['publish_status'] = 'pending_review'
        if next_value['last_verified_at']:
            next_value['last_verified_at'] = datetime.fromisoformat(next_value['last_verified_at'].replace('Z', '+00:00')).replace(tzinfo=None).isoformat()
        if old and (old.user_id is not None or old.id in reviewed_ids or old.id in sea_ids or old.publish_status not in {'draft', 'pending_review', 'archived'}):
            errors.append({'key': candidate.catalog_key, 'error': '已审核资料或用户内容不能被导入覆盖，请走审核修订'})
            continue
        duplicates = [s.id for s in existing if s.catalog_key != candidate.catalog_key and s.province == candidate.province and s.city == candidate.city and normalize_name(s.name) == normalize_name(candidate.name)]
        if duplicates:
            errors.append({'key': candidate.catalog_key, 'error': '与已有同城同名地点冲突', 'spot_ids': duplicates})
            continue
        if candidate.parent_id:
            parent = next((s for s in existing if s.id == candidate.parent_id), None)
            if not parent or (old and old.id == parent.id):
                errors.append({'key': candidate.catalog_key, 'error': '父地点不存在或自引用'})
                continue
            visited = {old.id} if old else set()
            while parent:
                if parent.id in visited:
                    errors.append({'key': candidate.catalog_key, 'error': '地点层级存在循环'})
                    break
                visited.add(parent.id)
                parent = next((s for s in existing if s.id == parent.parent_id), None)
        before = snapshot(old) if old else None
        next_value.update(user_id=None, image_url=None, tags=None)
        action = 'unchanged' if before == next_value else ('update' if old else 'create')
        results.append({'key': candidate.catalog_key, 'name': candidate.name, 'action': action, 'coordinates': 'missing' if candidate.latitude is None else candidate.catalog_data.coordinate_accuracy})
        if action != 'unchanged':
            changes.append((old, before, next_value))
    preview_hash = digest({'rows': rows, 'database': [(s.id, digest(snapshot(s))) for s in existing]})
    report = {'dry_run': dry_run, 'valid': not errors, 'total': len(rows), 'errors': errors, 'results': results, 'preview_hash': preview_hash,
              'summary': {key: sum(r['action'] == key for r in results) for key in ['create', 'update', 'unchanged']}}
    if errors and not dry_run:
        await session.rollback()
        batch = SpotImportBatch(id=str(uuid4()), actor_id=actor_id, status='failed', entries=[], summary={'total': len(rows), 'errors': errors, 'changed': 0})
        session.add(batch)
        await session.commit()
        report['batch_id'] = batch.id
    if dry_run or errors:
        return report
    if expected_hash != preview_hash:
        raise ValueError('预览后资料发生变化，请重新预览')
    if not changes:
        report['batch_id'] = None
        return report
    entries = []
    for old, before, values in changes:
        spot = old or FishingSpot()
        apply_values(spot, values)
        session.add(spot)
        await session.flush()
        entries.append({'id': spot.id, 'before': before, 'after_hash': digest(snapshot(spot))})
    batch = SpotImportBatch(id=str(uuid4()), actor_id=actor_id, entries=entries, summary=report['summary'])
    session.add(batch)
    await session.commit()
    report['batch_id'] = batch.id
    return report


async def rollback_batch(session, batch_id, dry_run=True):
    batch = (await session.execute(select(SpotImportBatch).where(SpotImportBatch.id == batch_id).with_for_update())).scalar_one_or_none()
    if not batch or batch.summary.get("kind")=="sea_v1":
        raise ValueError('批次不存在')
    if batch.status == 'rolled_back':
        return {'status': 'already_rolled_back', 'batch_id': batch.id}
    if batch.status != 'applied':
        raise ValueError('失败批次没有业务数据变更，无需回滚')
    changes, errors = [], []
    for entry in batch.entries:
        spot = (await session.execute(select(FishingSpot).where(FishingSpot.id == entry['id']).with_for_update())).scalar_one_or_none()
        if not spot or digest(snapshot(spot)) != entry['after_hash']:
            errors.append({'id': entry['id'], 'error': '导入后有变更，不能覆盖'})
            continue
        references = (await session.execute(select(CatchLog.id).where(CatchLog.spot_id == spot.id).limit(1))).first()
        children = (await session.execute(select(FishingSpot.id).where(FishingSpot.parent_id == spot.id).limit(1))).first()
        reviews = (await session.execute(select(SpotReview.id).where(SpotReview.spot_id == spot.id).limit(1))).first()
        extended = False
        for model in (SeaSpotProfile, SpotSource, PublicPosition):
            if (await session.execute(select(model.spot_id).where(model.spot_id == spot.id).limit(1))).first():
                extended = True
                break
        if references or children or reviews or extended:
            errors.append({'id': spot.id, 'error': '地点已有记录、档案、来源、子地点或审核，不执行回滚'})
            continue
        changes.append((spot, entry['before']))
    if not dry_run and not errors:
        for spot, before in changes:
            if before:
                apply_values(spot, before)
            else:
                spot.publish_status = 'archived'
        batch.status, batch.rolled_back_at = 'rolled_back', datetime.utcnow()
        await session.commit()
    return {'dry_run': dry_run, 'valid': not errors, 'errors': errors, 'count': len(changes), 'batch_id': batch.id}


def publication_errors(spot):
    errors = []
    if spot.latitude is None or spot.longitude is None or spot.coordinate_crs != 'WGS84':
        errors.append('缺少已核实 WGS84 坐标')
    data = spot.catalog_data or {}
    if spot.catalog_key:
        try:
            Candidate.model_validate({key: getattr(spot, key) for key in FIELDS})
        except ValueError:
            errors.append('资料结构或证据不完整')
        if not data.get('rights_cleared') or not data.get('rights_notes'):
            errors.append('资料使用许可尚未复核')
        if not data.get('access_evidence'):
            errors.append('进入/开放条件尚未核实')
        if data.get('sensitive') or spot.fishing_status == 'prohibited' or data.get('operating_status') == 'closed':
            errors.append('敏感或禁止垂钓地点不进入公开目录')
        if data.get('next_review_at') and data['next_review_at'] < datetime.utcnow().date().isoformat():
            errors.append('资料已到复核期限')
    return errors
