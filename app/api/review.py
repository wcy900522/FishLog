"""Unified operations desk. Accessible independently of the sea feature switch."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, or_, delete, func
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy.orm import selectinload
from app.core.config import get_db, settings
from app.core.deps import require_admin_user
from app.models import CatchLog, FishingSpot, FishSpecies, SpotReview, sea as db
from pydantic import BaseModel, Field, AwareDatetime, model_validator
from typing import Literal
from app.api import sea, sea_catches, spot_media
from app.schemas import sea as schema
from app.services import sea_catches as catches
from app.services.spot_catalog import snapshot, digest, publication_errors
from app.services.public_spots import published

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
async def spot_queue(q: str = Query('',max_length=100), offset: int = Query(0,ge=0),
                     status: Literal['pending','published','unpublished','all']='all', session=Depends(get_db)):
    feedback = select(func.count(SpotReview.id)).where(
        SpotReview.spot_id==FishingSpot.id, SpotReview.status=='pending_review').correlate(FishingSpot).scalar_subquery()
    pending = or_(FishingSpot.publish_status.in_(['pending_review','verified','outdated']), feedback > 0)
    query=select(FishingSpot, feedback.label('feedback')).order_by(FishingSpot.id.desc())
    if status == 'pending':
        query=query.where(pending)
    elif status == 'published':
        query=query.where(FishingSpot.publish_status=='published')
    elif status == 'unpublished':
        query=query.where(FishingSpot.publish_status.in_(['draft','archived']))
    if q:
        query=query.where(FishingSpot.name.contains(q,autoescape=True))
    rows=(await session.execute(query.offset(offset).limit(25))).all()
    return dict(items=[dict(id=s.id,name=s.name,status=s.publish_status,feedback=count,
                            region=' '.join(filter(None,[s.province,s.city,s.district]))) for s,count in rows[:24]],has_more=len(rows)>24,
                pending_count=await session.scalar(select(func.count()).select_from(FishingSpot).where(pending)))


@router.get('/spots/{key}')
async def spot_detail(key: int,session=Depends(get_db)):
    spot=await session.get(FishingSpot,key)
    if not spot: raise HTTPException(404,'地点不存在')
    return await spot_review_detail(session, spot)


async def spot_review_detail(session, spot):
    key=spot.id
    result=snapshot(spot)
    result['id']=key
    for label,model in (('sources',db.SpotSource),('verifications',db.SpotVerification)):
        result[label]=[sea.fields(v) for v in (await session.scalars(select(model).where(model.spot_id==key).order_by(model.id))).all()]
    for label,model in (('public_position',db.PublicPosition),('private_position',db.PrivatePosition)):
        row=await session.get(model,key)
        result[label]=sea.fields(row) if row else None
    result['is_sea']=bool(await session.get(db.SeaSpotProfile,key))
    if result['is_sea']:
        result['sea_profile']=await sea.profile(key,session)
    result['publication_errors']=[] if result['is_sea'] else publication_errors(spot)
    feedback = (await session.scalars(select(SpotReview).where(
        SpotReview.spot_id==key,SpotReview.status=='pending_review').order_by(SpotReview.id))).all()
    result['feedback']=[dict(id=row.id,reason=row.reason,proposal=row.proposal) for row in feedback]
    result['version']=digest(result)
    return result


class MapGrant(schema.Input):
    accuracy: Literal['point','area_reference']
    latitude: Decimal = Field(ge=-90,le=90,decimal_places=6)
    longitude: Decimal = Field(ge=-180,le=180,decimal_places=6)
    expires_at: AwareDatetime | None = None


class SpotDecision(schema.Input):
    version: str = Field(min_length=64,max_length=64)
    action: Literal['publish','return','archive']
    reason: str = Field(default='',max_length=500)
    rights_reviewed: bool = False
    rights_notes: str | None = Field(default=None,max_length=2000)
    access_evidence: str | None = Field(default=None,max_length=2000)
    source_id: schema.PositiveId | None = None
    source: schema.Source | None = None
    map_mode: Literal['hidden','keep','grant'] = 'hidden'
    position: MapGrant | None = None
    fishing_status: Literal['confirmed_fishing','conditional_fishing'] | None = None

    @model_validator(mode='after')
    def consistent(self):
        if self.source_id and self.source:
            raise ValueError('请选择已有来源或添加新来源')
        if (self.map_mode=='grant') != (self.position is not None):
            raise ValueError('请填写完整的地图授权')
        if self.fishing_status and (not self.position or self.position.accuracy!='point'):
            raise ValueError('仅实际作钓点需要确认作钓准入')
        if self.action in {'return','archive'} and not self.reason:
            raise ValueError('请填写处理原因')
        return self


@router.put('/spots/{key}/decision')
async def decide_spot(key:int, body:SpotDecision, admin=Depends(require_admin_user), session=Depends(get_db)):
    spot=await session.get(FishingSpot,key,with_for_update=True)
    if not spot or spot.publish_status=='archived':
        raise HTTPException(409,'地点不存在或已归档')
    detail=await spot_review_detail(session,spot)
    if detail['version']!=body.version:
        raise HTTPException(409,'资料已变化，请重新打开该钓点')
    before=snapshot(spot)
    now=datetime.now(timezone.utc)
    reason=body.reason or '管理员已核对地点资料，同意公开展示'
    if not body.reason and body.position:
        reason='管理员已核对来源、坐标及作钓准入' if body.position.accuracy=='point' else '管理员已核对地点资料及区域参考位置'
    if body.action in {'return','archive'}:
        spot.publish_status='draft' if body.action=='return' else 'archived'
        await session.execute(delete(db.PublicPosition).where(db.PublicPosition.spot_id==key))
    else:
        if detail['feedback']:
            raise HTTPException(409,'请先处理此地点的用户反馈或待审核修改')
        if spot.catalog_key and not detail['is_sea'] and (body.rights_notes is not None or body.access_evidence is not None):
            data=dict(spot.catalog_data or {})
            if body.rights_notes is not None:
                data.update(rights_cleared=body.rights_reviewed,rights_notes=body.rights_notes)
            if body.access_evidence is not None:
                data['access_evidence']=body.access_evidence
            spot.catalog_data=data
        errors=[] if detail['is_sea'] else publication_errors(spot)
        if errors:
            raise HTTPException(422,'；'.join(errors))
        source=None
        if body.source_id:
            source=await sea.matching_source(session,key,body.source_id)
        elif body.source:
            source=await sea.add(session,db.SpotSource,{**body.source.model_dump(),'url':str(body.source.url),'spot_id':key})
        if source and source.kind in {'community','unverified'}:
            raise HTTPException(422,'请选择官方、经营者或可核实的公开数据来源')
        async def operator_source():
            if not settings.SPOT_QUICK_PUBLISH_ENABLED:
                raise HTTPException(422,'请提供可靠的地点核验来源')
            return await sea.add(session,db.SpotSource,dict(
                spot_id=key,kind='operator',title='管理员审核确认',
                url=f'https://www.anglrlog.com/spots/{key}',notes=reason))

        async def record_verification(subject):
            await sea.add(session,db.SpotVerification,dict(spot_id=key,source_id=source.id,
                reviewer_id=admin.id,subject=subject,result='verified',notes=reason,verified_at=now))
        if detail['is_sea']:
            if not body.rights_reviewed:
                raise HTTPException(422,'请确认资料公开授权')
            identity=next((v for v in reversed(detail['verifications']) if v['subject']=='identity'),None)
            if not identity or identity['result']!='verified':
                if not source:
                    source=await operator_source()
                await record_verification('identity')
        spot.publish_status='published'
        if body.map_mode=='hidden':
            await session.execute(delete(db.PublicPosition).where(db.PublicPosition.spot_id==key))
        elif body.map_mode=='grant':
            grant=body.position
            if not settings.SPOT_QUICK_PUBLISH_ENABLED:
                if not grant.expires_at:
                    raise HTTPException(422,'请填写授权截止时间')
                if grant.accuracy=='point' and not body.fishing_status:
                    raise HTTPException(422,'实际钓位需要确认可作钓或有条件开放')
            expires_at=grant.expires_at or (now + timedelta(days=3650))
            if not source:
                source=await operator_source()
            if grant.accuracy=='point':
                fishing_status=body.fishing_status or 'confirmed_fishing'
                spot.fishing_status=fishing_status
                spot.fishing_status_source=source.title+' · '+source.url
                spot.last_verified_at=now.replace(tzinfo=None)
                await record_verification('access')
                await record_verification('position')
                await session.merge(db.PrivatePosition(spot_id=key,source_id=source.id,
                    latitude=grant.latitude,longitude=grant.longitude,coordinate_crs='WGS84'))
                await session.flush()
            await sea.save_public_position(session,spot,schema.Position(
                source_id=source.id,accuracy=grant.accuracy,latitude=grant.latitude,
                longitude=grant.longitude,expires_at=expires_at),admin.id)
        if not published(spot):
            raise HTTPException(422,'该地点存在准入限制、敏感信息、关闭或资料过期，暂不能公开')
    session.add(SpotReview(spot_id=key,user_id=admin.id,reviewer_id=admin.id,status='accepted',
                           reason=reason,before_snapshot=before,proposal=snapshot(spot),reviewed_at=now.replace(tzinfo=None)))
    await session.commit()
    messages={'publish':'已通过并公开','return':'已退回，保留原有记录','archive':'已归档，保留历史记录'}
    return {'status':spot.publish_status,'message':messages[body.action]}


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
