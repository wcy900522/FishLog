"""Authenticated post reports and a moderator review queue."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_db
from app.core.deps import get_current_user, require_admin_user
from app.models import Post, PostReport

router = APIRouter(tags=['post-reports'])
ReportReason = Literal['illegal', 'spam', 'harassment', 'privacy', 'misinformation', 'other']


class ReportCreate(BaseModel):
    reason: ReportReason
    detail: str = Field(default='', max_length=1000)


class ReportReview(BaseModel):
    action: Literal['hide', 'dismiss']
    resolution: str = Field(min_length=1, max_length=1000)


@router.post('/api/forum/posts/{post_id}/reports', status_code=201)
async def report_post(post_id: int, body: ReportCreate, user=Depends(get_current_user), session=Depends(get_db)):
    post = await session.get(Post, post_id, with_for_update=True)
    if not post or post.is_hidden:
        raise HTTPException(404, '帖子不存在或已下架')
    if post.user_id == user.id:
        raise HTTPException(400, '不能举报自己的帖子')
    existing = await session.scalar(select(PostReport).where(PostReport.post_id == post_id, PostReport.reporter_id == user.id))
    if existing:
        raise HTTPException(409, '你已举报过该帖子，可在审核后联系站点反馈')
    row = PostReport(post_id=post_id, reporter_id=user.id, reason=body.reason, detail=body.detail.strip())
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, '你已举报过该帖子') from None
    return {'message': '举报已提交，管理员将审核处理', 'id': row.id}


@router.get('/api/admin/post-reports')
async def report_queue(status: Literal['pending', 'hidden', 'dismissed', 'all'] = 'pending',
                       offset: int = Query(0, ge=0), admin=Depends(require_admin_user), session=Depends(get_db)):
    query = select(PostReport, Post).join(Post, Post.id == PostReport.post_id)
    if status != 'all':
        query = query.where(PostReport.status == status)
    rows = (await session.execute(query.order_by(PostReport.created_at.desc(), PostReport.id.desc()).offset(offset).limit(31))).all()
    return {'items': [dict(id=r.id, post_id=p.id, title=p.title, content=p.content[:4000], image_urls=p.image_urls,
                           reporter_id=r.reporter_id, reason=r.reason, detail=r.detail, status=r.status,
                           created_at=r.created_at, resolution=r.resolution, reviewer_id=r.reviewer_id,
                           reviewed_at=r.reviewed_at, post_hidden=p.is_hidden) for r, p in rows[:30]],
            'has_more': len(rows) > 30}


@router.patch('/api/admin/post-reports/{report_id}')
async def review_report(report_id: int, body: ReportReview, admin=Depends(require_admin_user), session=Depends(get_db)):
    row = await session.get(PostReport, report_id)
    if not row:
        raise HTTPException(404, '举报不存在')
    post = await session.get(Post, row.post_id, with_for_update=True)
    await session.refresh(row, with_for_update=True)
    if not post or row.status != 'pending':
        raise HTTPException(409, '举报已经处理或帖子已不存在')
    resolution = body.resolution.strip()
    if not resolution:
        raise HTTPException(422, '请填写处理依据')
    decision = dict(status='hidden' if body.action == 'hide' else 'dismissed', reviewer_id=admin.id,
                    reviewed_at=datetime.utcnow(), resolution=resolution)
    if body.action == 'hide':
        post.is_hidden = True
        await session.execute(update(PostReport).where(PostReport.post_id == post.id, PostReport.status == 'pending').values(**decision))
    else:
        for key, value in decision.items():
            setattr(row, key, value)
    await session.commit()
    return {'message': '帖子已下架，相关待处理举报已归档' if body.action == 'hide' else '举报已审核关闭'}
