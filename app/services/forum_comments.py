"""Public discussion pages. Only the first three replies per thread travel with the roots."""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import aliased

from app.core.deps import is_root_admin_user
from app.models import Comment, CommentLike, User

PUBLISHER_DISPLAY_NAME = "管理员发布"
PREVIEW = 3


def public_user_nickname(user: User | None) -> str:
    if not user:
        return "未知用户"
    if is_root_admin_user(user):
        return PUBLISHER_DISPLAY_NAME
    return user.nickname


async def totals(session, post_id, root_id=None):
    result = await session.execute(select(
        func.count(), func.count(case((Comment.root_id == root_id, 1)))
    ).where(Comment.post_id == post_id))
    total, replies = result.one()
    return dict(comment_count=total, thread_count=replies if root_id else 0)


async def records(session, post_id, ids, user):
    if not ids:
        return {}
    parent = aliased(Comment)
    recipient = aliased(User)
    query = (select(Comment, User, recipient)
             .join(User, User.id == Comment.user_id)
             .outerjoin(parent, and_(parent.id == Comment.parent_id, parent.post_id == post_id))
             .outerjoin(recipient, recipient.id == parent.user_id)
             .where(Comment.post_id == post_id, Comment.id.in_(ids)))
    likes = (select(CommentLike.comment_id, func.count(), func.max(case(
        (CommentLike.user_id == (user.id if user else None), 1), else_=0)))
        .where(CommentLike.comment_id.in_(ids)).group_by(CommentLike.comment_id))
    stats = {key: (count, bool(mine)) for key, count, mine in await session.execute(likes)}
    data = {}
    for item, author, target in await session.execute(query):
        count, liked = stats.get(item.id, (0, False))
        data[item.id] = dict(
            id=item.id, post_id=post_id, user_id=author.id, created_at=item.created_at,
            content=item.content, user_nickname=public_user_nickname(author),
            user_level=author.level, user_title=author.title,
            user_avatar=None if is_root_admin_user(author) else author.avatar,
            like_count=count, liked=liked, root_id=item.root_id, parent_id=item.parent_id,
            reply_to_user_id=target.id if target else None,
            reply_to_nickname=public_user_nickname(target) if target else None)
    return data


async def comment_page(session, post_id, user, offset, limit, sort, *, root_id=None, after=None, focus=None):
    total = await session.scalar(select(func.count(Comment.id)).where(Comment.post_id == post_id))
    if root_id is not None:
        # Replies are always chronological, independently of root sort.
        query = select(Comment.id).where(Comment.post_id == post_id, Comment.root_id == root_id)
        if after:
            cursor = (await session.execute(query.add_columns(Comment.created_at)
                                            .where(Comment.id == after))).first()
            if cursor:
                query = query.where((Comment.created_at > cursor.created_at) |
                                    ((Comment.created_at == cursor.created_at) & (Comment.id > after)))
                offset = 0
        ids = (await session.scalars(query.order_by(Comment.created_at, Comment.id)
                                     .offset(offset).limit(limit + 1))).all()
        rows = await records(session, post_id, ids[:limit], user)
        return dict(comment_count=total, comments=[rows[i] for i in ids if i in rows],
                    comments_more=len(ids) > limit)

    # A hard-deleted root still has a group while at least one reply survives.
    key = func.coalesce(Comment.root_id, Comment.id)
    grouped = (select(key.label('id'), func.min(Comment.created_at).label('started'),
                      func.count(Comment.root_id).label('replies'))
               .where(Comment.post_id == post_id).group_by(key).subquery())
    keys = (grouped.c.started, grouped.c.id)
    order = tuple(k.desc() for k in keys) if sort == 'latest' else keys
    ranked = select(grouped, func.row_number().over(order_by=order).label('pos')).subquery()
    focus_root = None
    if focus:
        focus_root = await session.scalar(select(key).where(Comment.id == focus, Comment.post_id == post_id))
        if not focus_root:
            raise HTTPException(404, '目标评论已被删除或不可见')
    if after or focus_root:
        position = await session.scalar(select(ranked.c.pos).where(ranked.c.id == (focus_root or after)))
        if position:
            offset = (position - 1) // limit * limit if focus_root else position
    page = (await session.execute(select(ranked).order_by(ranked.c.pos).offset(offset).limit(limit + 1))).all()
    roots = page[:limit]
    active = [row.id for row in roots if row.replies]
    previews = defaultdict(list)
    if active:
        replies = (select(Comment.id, Comment.root_id, func.row_number().over(
            partition_by=Comment.root_id, order_by=(Comment.created_at, Comment.id)).label('pos'))
            .where(Comment.post_id == post_id, Comment.root_id.in_(active)).subquery())
        condition = replies.c.pos <= PREVIEW
        if focus:
            condition = condition | (replies.c.id == focus)
        for row in await session.execute(select(replies).where(condition).order_by(replies.c.pos)):
            previews[row.root_id].append(row.id)
    ids = [row.id for row in roots] + [item for items in previews.values() for item in items]
    rows = await records(session, post_id, ids, user)
    comments = []
    for row in roots:
        item = rows.get(row.id)
        if not item:
            if not row.replies:
                continue
            item = dict(id=row.id, post_id=post_id, user_id=0, deleted=True, content='', created_at=row.started)
        item.update(reply_count=row.replies, replies=[rows[i] for i in previews[row.id] if i in rows])
        comments.append(item)
    return dict(comments=comments, comments_more=len(page) > limit, comment_count=total, offset=offset)
