from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import delete, func, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_db, settings
from app.core.deps import (
    can_view_root_admin_user,
    is_root_admin_user,
    is_super_admin_user,
    require_admin_user,
)
from app.core.security import SecurityService
from app.models import CatchLog, Comment, CommentLike, FishingSpot, Post, PostLike, User, UserBadge, XPLog
from app.schemas import (
    AdminPasswordReset,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserUpdate,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _assert_can_manage_target(admin: User, target: User) -> None:
    if is_root_admin_user(target) and not is_root_admin_user(admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="最大管理账号不允许被其他管理员管理")
    if is_super_admin_user(target) and target.id != admin.id and not is_root_admin_user(admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="超级管理员账号不允许被其他管理员管理")


def _assert_super_admin(admin: User) -> None:
    if not is_super_admin_user(admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="只有超级管理员可以授权或取消管理员权限")


def _visible_user_condition(admin: User):
    if can_view_root_admin_user(admin):
        return None
    return ~User.id.in_(settings.ROOT_ADMIN_IDS)


def _user_response(row) -> AdminUserResponse:
    user, post_count, comment_count, spot_count, log_count = row
    return AdminUserResponse(
        id=user.id,
        nickname=user.nickname,
        avatar=user.avatar,
        phone=user.phone,
        email=user.email,
        wechat_openid=user.wechat_openid,
        wechat_unionid=user.wechat_unionid,
        is_admin=user.is_admin,
        is_disabled=user.is_disabled,
        can_post=user.can_post,
        xp=user.xp,
        level=user.level,
        title=user.title,
        created_at=user.created_at,
        post_count=post_count or 0,
        comment_count=comment_count or 0,
        spot_count=spot_count or 0,
        log_count=log_count or 0,
    )


async def _get_user_or_404(session: AsyncSession, user_id: int) -> User:
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.get("/users", response_model=AdminUserListResponse)
async def list_users(
    q: str = Query('', max_length=100), filter: str = Query('', pattern='^(|admin|disabled|muted)$'),
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    admin: User = Depends(require_admin_user),
    session: AsyncSession = Depends(get_db),
):
    post_counts = (
        select(Post.user_id, func.count(Post.id).label("post_count"))
        .group_by(Post.user_id)
        .subquery()
    )
    comment_counts = (
        select(Comment.user_id, func.count(Comment.id).label("comment_count"))
        .group_by(Comment.user_id)
        .subquery()
    )
    spot_counts = (
        select(FishingSpot.user_id, func.count(FishingSpot.id).label("spot_count"))
        .where(FishingSpot.user_id.is_not(None))
        .group_by(FishingSpot.user_id)
        .subquery()
    )
    log_counts = (
        select(CatchLog.user_id, func.count(CatchLog.id).label("log_count"))
        .group_by(CatchLog.user_id)
        .subquery()
    )

    visible_condition = _visible_user_condition(admin)
    total_query = select(func.count(User.id))
    users_query = (
        select(
            User,
            func.coalesce(post_counts.c.post_count, 0),
            func.coalesce(comment_counts.c.comment_count, 0),
            func.coalesce(spot_counts.c.spot_count, 0),
            func.coalesce(log_counts.c.log_count, 0),
        )
        .outerjoin(post_counts, post_counts.c.user_id == User.id)
        .outerjoin(comment_counts, comment_counts.c.user_id == User.id)
        .outerjoin(spot_counts, spot_counts.c.user_id == User.id)
        .outerjoin(log_counts, log_counts.c.user_id == User.id)
        .order_by(User.created_at.desc(), User.id.desc())
    )
    if visible_condition is not None:
        total_query = total_query.where(visible_condition)
        users_query = users_query.where(visible_condition)

    conditions=[]
    if q:
        conditions.append(or_(User.nickname.contains(q, autoescape=True), User.phone.contains(q, autoescape=True), User.email.contains(q, autoescape=True), User.id==int(q) if q.isdigit() and len(q)<10 else False))
    if filter=='admin':conditions.append(User.is_admin.is_(True))
    if filter=='disabled':conditions.append(User.is_disabled.is_(True))
    if filter=='muted':conditions.append(User.can_post.is_(False))
    total_query=total_query.where(*conditions)
    users_query=users_query.where(*conditions).offset(offset).limit(limit)

    total_result = await session.execute(total_query)
    result = await session.execute(users_query)

    return AdminUserListResponse(
        total=total_result.scalar_one(),
        users=[_user_response(row) for row in result.all()],
    )


@router.patch("/users/{user_id}", response_model=AdminUserResponse)
async def update_user_status(
    user_id: int,
    update: AdminUserUpdate,
    admin: User = Depends(require_admin_user),
    session: AsyncSession = Depends(get_db),
):
    user = await _get_user_or_404(session, user_id)
    _assert_can_manage_target(admin, user)

    if user.id == admin.id:
        if update.is_disabled is True:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot disable your own account")
        if update.is_admin is False:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove your own admin role")

    if update.is_admin is not None:
        _assert_super_admin(admin)
        user.is_admin = update.is_admin
    if update.is_disabled is not None:
        user.is_disabled = update.is_disabled
    if update.can_post is not None:
        user.can_post = update.can_post

    await session.commit()
    await session.refresh(user)
    return AdminUserResponse(
        id=user.id,
        nickname=user.nickname,
        avatar=user.avatar,
        phone=user.phone,
        email=user.email,
        wechat_openid=user.wechat_openid,
        wechat_unionid=user.wechat_unionid,
        is_admin=user.is_admin,
        is_disabled=user.is_disabled,
        can_post=user.can_post,
        xp=user.xp,
        level=user.level,
        title=user.title,
        created_at=user.created_at,
    )


@router.post("/users/{user_id}/reset-password", response_model=AdminUserResponse)
async def reset_user_password(
    user_id: int,
    payload: AdminPasswordReset,
    admin: User = Depends(require_admin_user),
    session: AsyncSession = Depends(get_db),
):
    user = await _get_user_or_404(session, user_id)
    _assert_can_manage_target(admin, user)
    user.password_hash = SecurityService.get_password_hash(payload.password)
    await session.commit()
    await session.refresh(user)
    return AdminUserResponse(
        id=user.id,
        nickname=user.nickname,
        avatar=user.avatar,
        phone=user.phone,
        email=user.email,
        wechat_openid=user.wechat_openid,
        wechat_unionid=user.wechat_unionid,
        is_admin=user.is_admin,
        is_disabled=user.is_disabled,
        can_post=user.can_post,
        xp=user.xp,
        level=user.level,
        title=user.title,
        created_at=user.created_at,
    )


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin_user),
    session: AsyncSession = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own account")

    user = await _get_user_or_404(session, user_id)
    _assert_can_manage_target(admin, user)
    user_spot_ids = select(FishingSpot.id).where(FishingSpot.user_id == user.id)
    if await session.scalar(user_spot_ids.limit(1)) or await session.scalar(select(CatchLog.id).where(CatchLog.user_id == user.id).limit(1)):
        raise HTTPException(409, "账号关联钓点或历史鱼获，请使用停用账号")
    user_post_ids = select(Post.id).where(Post.user_id == user.id)
    user_comment_ids = select(Comment.id).where(Comment.user_id == user.id)
    comments_on_user_posts = select(Comment.id).where(Comment.post_id.in_(user_post_ids))

    await session.execute(delete(XPLog).where(XPLog.user_id == user.id))
    await session.execute(delete(UserBadge).where(UserBadge.user_id == user.id))
    await session.execute(delete(PostLike).where(PostLike.post_id.in_(user_post_ids)))
    await session.execute(delete(PostLike).where(PostLike.user_id == user.id))
    await session.execute(delete(CommentLike).where(CommentLike.comment_id.in_(comments_on_user_posts)))
    await session.execute(delete(CommentLike).where(CommentLike.comment_id.in_(user_comment_ids)))
    await session.execute(delete(CommentLike).where(CommentLike.user_id == user.id))
    await session.execute(delete(Comment).where(Comment.post_id.in_(user_post_ids)))
    await session.execute(delete(Comment).where(Comment.user_id == user.id))
    await session.execute(delete(Post).where(Post.user_id == user.id))
    await session.delete(user)
    await session.commit()

    return {"message": "User deleted successfully"}
