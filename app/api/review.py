"""Unified operations desk. Accessible independently of the sea feature switch."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, or_
from datetime import timezone
from sqlalchemy.orm import selectinload
from app.core.config import get_db
from app.core.deps import require_admin_user
from app.models import CatchLog, FishingSpot, FishSpecies, SpotReview, sea as db
from pydantic import BaseModel, Field
from typing import Literal
from app.api import sea, sea_catches, spot_media
from app.schemas import sea as schema
from app.services import sea_catches as catches
from app.services.spot_catalog import snapshot

router = APIRouter(prefix='/api/admin/review', dependencies=[Depends(require_admin_user)])


@router.get('/options')
async def options(kind:str, q:str=Query('',max_length=100), ids:str=Query('',max_length=1000),session=Depends(get_db)):
    models={'areas':db.SeaArea,'regions':db.SeaRegion,'islands':db.SeaRegion,'operators':db.BoatOperator,
            'boats':db.FishingBoat,'services':db.CharterService,'spots':FishingSpot,'species':FishSpecies,'sources':db.SpotSource}
    model=models.get(kind)
    if model is None: raise HTTPException(422,'未知资源类型')
    title=model.title if kind=='sources' else model.name
    query=select(model.id,title)
    if kind=='islands': query=query.where(model.kind=='island')
    if q: query=query.where(title.contains(q,autoescape=True))
    if ids:
        try: keys=[int(v) for v in ids.split(',') if v]
        except ValueError: raise HTTPException(422,'编号无效')
        if len(keys)>100: raise HTTPException(422,'一次最多查询100项')
        query=query.where(model.id.in_(keys))
    rows=(await session.execute(query.order_by(title,model.id).limit(50))).all()
    return [dict(id=key,name=name) for key,name in rows]


@router.get('/catches')
async def catch_queue(offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=100), session=Depends(get_db)):
    query = (select(CatchLog.id, FishingSpot.name, CatchLog.fishing_at, db.CatchPublication.reviewer_id)
             .select_from(CatchLog).join(FishingSpot).join(db.CatchPublication)
             .where(db.CatchPublication.consent.is_(True)).order_by(db.CatchPublication.reviewer_id.is_not(None), CatchLog.id.desc()))
    rows = (await session.execute(query.offset(offset).limit(limit+1))).all()
    return dict(items=[dict(id=key,name=name,date=catches.local_date(when),approved=reviewer is not None)
                       for key,name,when,reviewer in rows[:limit]], has_more=len(rows)>limit)


@router.get('/catches/{key}')
async def catch_detail(key: int, session=Depends(get_db)):
    log = await session.scalar(select(CatchLog).join(db.CatchPublication).where(CatchLog.id==key,db.CatchPublication.consent.is_(True)))
    if not log:
        raise HTTPException(404,'没有已授权的记录')
    result=await catches.review_snapshot(session,log)
    result['photos']=await sea_catches.review_photos(session,log)
    return result


@router.get('/spots')
async def spot_queue(q: str = Query('',max_length=100), offset: int = Query(0,ge=0), session=Depends(get_db)):
    query=select(FishingSpot).order_by(FishingSpot.id.desc())
    if q:
        query=query.where(FishingSpot.name.contains(q,autoescape=True))
    rows=(await session.scalars(query.offset(offset).limit(25))).all()
    return dict(items=[dict(id=s.id,name=s.name,status=s.publish_status) for s in rows[:24]],has_more=len(rows)>24)


@router.get('/spots/{key}')
async def spot_detail(key: int,session=Depends(get_db)):
    spot=await session.get(FishingSpot,key)
    if not spot: raise HTTPException(404,'地点不存在')
    result=snapshot(spot)
    result['id']=key
    for label,model in (('sources',db.SpotSource),('verifications',db.SpotVerification)):
        result[label]=[sea.fields(v) for v in (await session.scalars(select(model).where(model.spot_id==key).order_by(model.id))).all()]
    for label,model in (('public_position',db.PublicPosition),('private_position',db.PrivatePosition)):
        row=await session.get(model,key)
        result[label]=sea.fields(row) if row else None
    result['is_sea']=bool(await session.get(db.SeaSpotProfile,key))
    return result


@router.post('/spots/{key}/sources')
async def source(key:int,body:schema.Source,session=Depends(get_db)):
    return await sea.add_source(key,body,session)


@router.post('/spots/{key}/verifications')
async def verify(key:int,body:schema.Verification,admin=Depends(require_admin_user),session=Depends(get_db)):
    return await sea.verify(key,body,admin,session)


@router.put('/spots/{key}/public-position')
async def position(key:int,body:schema.Position,admin=Depends(require_admin_user),session=Depends(get_db)):
    return await sea.approve_position(key,body,admin,session)


@router.put('/spots/{key}/private-position')
async def private_position(key:int,body:schema.PrivatePosition,session=Depends(get_db)):
    return await sea.private_position(key,body,session)


@router.delete('/spots/{key}/public-position')
async def revoke(key:int,session=Depends(get_db)):
    return await sea.revoke_position(key,session)


class AccessDecision(BaseModel):
    fishing_status:Literal['unknown','confirmed_fishing','conditional_fishing','restricted','prohibited']
    reason:str=Field(min_length=1,max_length=1000)


@router.put('/spots/{key}/access')
async def access(key:int,body:AccessDecision,admin=Depends(require_admin_user),session=Depends(get_db)):
    from sqlalchemy import delete
    spot=await session.get(FishingSpot,key,with_for_update=True)
    if not spot or spot.publish_status=='archived': raise HTTPException(409,'地点不存在或已归档')
    latest = None
    if body.fishing_status != 'unknown':
        latest=await session.scalar(select(db.SpotVerification).where(db.SpotVerification.spot_id==key,db.SpotVerification.subject=='access').order_by(db.SpotVerification.id.desc()).limit(1))
        allowed_results = {'verified'} if body.fishing_status in {'confirmed_fishing','conditional_fishing'} else {'verified','restricted','closed'}
        if not latest or latest.result not in allowed_results: raise HTTPException(422,'请先完成准入核验')
        source = await session.get(db.SpotSource, latest.source_id)
        if not source or source.kind in {'unverified','community'}: raise HTTPException(422,'请提供可靠的准入资料')
    before=snapshot(spot);spot.fishing_status=body.fishing_status
    spot.fishing_status_source = source.title + (" · " + source.url if source.url else "") if latest else None
    spot.last_verified_at = (latest.verified_at.astimezone(timezone.utc).replace(tzinfo=None) if latest.verified_at.tzinfo else latest.verified_at) if latest else None
    await session.execute(delete(db.PublicPosition).where(db.PublicPosition.spot_id==key))
    session.add(SpotReview(spot_id=key,user_id=admin.id,status='accepted',reason=body.reason,before_snapshot=before,proposal={'fishing_status':body.fishing_status}))
    await session.commit()
    return {'message':'准入状态已更新，请重新核对地图授权'}


@router.get('/media')
async def media_queue(kind: str = Query('spots',pattern='^(spots|logs|fleet)$'), offset: int = Query(0,ge=0),session=Depends(get_db)):
    rows=(await session.scalars(select(db.SpotMedia).where(db.SpotMedia.kind==kind,db.SpotMedia.consent.is_(True))
          .order_by(db.SpotMedia.approved,db.SpotMedia.key).offset(offset).limit(25))).all()
    return dict(items=[dict(key=r.key,url='/media/'+kind+'/'+r.key,approved=r.approved) for r in rows[:24]],has_more=len(rows)>24)


@router.get('/weather')
async def weather_health():
    from app.services.weather_forecast import METRICS,LATENCIES,INFLIGHT
    values=sorted(LATENCIES)
    return dict(counters=dict(METRICS),sample_count=len(values),active_requests=len(INFLIGHT),
                p50_seconds=values[len(values)//2] if values else None,
                p95_seconds=values[min(len(values)-1,int(len(values)*.95))] if values else None)
