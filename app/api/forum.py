from functools import lru_cache
from io import BytesIO
from fastapi import APIRouter, Query, Depends, File, Header, HTTPException, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, select, func, update, text
from datetime import datetime, timedelta
from typing import List, Optional, Literal
from pathlib import Path
from uuid import uuid4, UUID
from app.services import post_images, fishing_taxonomy as taxonomy
from app.services.spot_media import image_processing, process_image
from app.core.config import get_db
from app.core.deps import can_manage_user_content, get_current_user, get_optional_user, is_root_admin_user, is_super_admin_user, require_admin_user, require_can_post_user
from app.schemas import PostResponse, PostCreate, PostUpdate, CommentResponse, CommentCreate, CommentUpdate, PostDetailResponse, PostTag
from app.repositories import LikeRepository, PostRepository, CommentRepository
from app.services import BadgeService, ExperienceService
from app.schemas import CommentPage, CommentResult
from app.services.forum_comments import PUBLISHER_DISPLAY_NAME, public_user_nickname, comment_page, records, totals
from app.models import CommentLike, Post, PostLike, Comment, User

router = APIRouter(prefix="/api/forum", tags=["forum"])
ALLOWED_POST_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_POST_IMAGE_SIZE = 5 * 1024 * 1024
POST_READING = text((Path(__file__).resolve().parents[1] / 'services/post_reading.sql').read_text(encoding='utf-8'))


def build_post_response(post: Post, user: User, comment_count: int, like_count: int = 0, classification=None) -> dict:
    return {
        "id": post.id,
        "user_id": post.user_id,
        "title": post.title,
        "tag": post.tag or "钓友交流",
        "section": post.section,
        "classification": classification or [],
        "content": post.content,
        "image_urls": post.image_urls,
        "view_count": post.view_count or 0,
        "created_at": post.created_at,
        "updated_at": post.updated_at,
        "user_nickname": public_user_nickname(user),
        "user_level": user.level,
        "user_title": user.title,
        "comment_count": comment_count,
        "like_count": like_count,
        "is_pinned": post.pinned_at is not None,
        "is_featured": post.is_featured,
    }

PostSort = Literal['latest', 'active', 'hot']


@router.get('/posts', response_model=List[PostResponse])
async def get_posts(
    skip: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=100),
    tag: Optional[PostTag] = None, sort: PostSort = 'latest',
    section: Literal['community', 'guide'] = 'community', term: list[str] = Query(default=[]),
    session: AsyncSession = Depends(get_db),
):
    return await _post_feed(session, section, tag, term, skip, limit, sort)


@router.get('/posts/search', response_model=List[PostResponse])
async def search_posts(
    keyword: str = Query(max_length=100), skip: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=100),
    tag: Optional[PostTag] = None, sort: PostSort = 'latest',
    section: Literal['community', 'guide'] = 'community', term: list[str] = Query(default=[]),
    session: AsyncSession = Depends(get_db),
):
    return await _post_feed(session, section, tag, term, skip, limit, sort, keyword)


async def _feed_people(session, ids):
    if not ids:
        return {}
    # Rank distinct repliers only after limiting to the current page. The author
    # is already present in the main query and never consumes a reply slot.
    latest = func.max(Comment.created_at)
    ranked = (select(Comment.post_id, Comment.user_id, latest.label('replied'),
                     func.row_number().over(partition_by=Comment.post_id,
                         order_by=(latest.desc(), Comment.user_id)).label('position'))
              .join(Post, Post.id == Comment.post_id)
              .where(Comment.post_id.in_(ids), Comment.user_id != Post.user_id)
              .group_by(Comment.post_id, Comment.user_id).subquery())
    rows = await session.execute(select(ranked.c.post_id, User)
        .join(User, User.id == ranked.c.user_id).where(ranked.c.position <= 4)
        .order_by(ranked.c.post_id, ranked.c.position))
    result = {}
    for post_id, user in rows:
        result.setdefault(post_id, []).append(dict(user_id=user.id, nickname=public_user_nickname(user),
            avatar=None if is_root_admin_user(user) else user.avatar))
    return result


async def _post_feed(session, section, tag, term, skip, limit, sort, keyword=None):
    query = select(Post, User).join(User, User.id == Post.user_id).where(
        Post.section == section, Post.is_hidden.is_(False)
    ).order_by(Post.pinned_at.desc().nulls_last())
    if keyword:
        matches = await taxonomy.keyword_keys(session, keyword)
        text_matches = Post.title.icontains(keyword, autoescape=True) | Post.content.icontains(keyword, autoescape=True)
        if matches:
            text_matches = text_matches | taxonomy.match_any('posts', Post.id, matches)
        query = query.where(text_matches)
    if tag:
        query = query.where(Post.tag == tag)
    query = await taxonomy.apply_filters(session, query, "posts", Post.id, term)
    # Never use posts.updated_at for activity: even a page view can change it.
    activity = Post.created_at
    if sort != 'latest':
        replies = select(
            Comment.post_id, func.max(Comment.created_at).label('last_reply'),
            func.count().label('reply_count'),
        )
        if sort == 'hot':
            replies = replies.where(Comment.created_at >= datetime.utcnow() - timedelta(days=7))
        stats = replies.group_by(Comment.post_id).subquery()
        query = query.outerjoin(stats, stats.c.post_id == Post.id)
        activity = case((stats.c.last_reply > Post.created_at, stats.c.last_reply), else_=Post.created_at)
        if sort == 'hot':
            query = query.order_by(stats.c.reply_count.desc().nulls_last())
        query = query.order_by(activity.desc())
        if sort == 'active':
            query = query.order_by(stats.c.reply_count.desc().nulls_last())

    # Count separately so comments and likes don't multiply one another on busy posts.
    query = query.add_columns(
        select(func.max(Comment.created_at)).where(Comment.post_id == Post.id).scalar_subquery(),
        select(func.count()).where(Comment.post_id == Post.id).scalar_subquery(),
        select(func.count()).where(PostLike.post_id == Post.id).scalar_subquery(),
    )
    result = await session.execute(
        query
        .order_by(Post.created_at.desc(), Post.id.desc())
        .offset(skip)
        .limit(limit)
    )
    rows = result.all()
    ids = [post.id for post, *_ in rows]
    classifications = await taxonomy.for_owners(session, "posts", ids)
    people = await _feed_people(session, ids)
    return [
        dict(build_post_response(post, user, comment_count, like_count, classifications.get(post.id)),
             activity_at=last_reply or post.created_at, participants=people.get(post.id, []),
             user_avatar=None if is_root_admin_user(user) else user.avatar)
        for post, user, last_reply, comment_count, like_count in rows
    ]

@lru_cache(maxsize=32)
def _post_thumbnail(path: Path, mtime_ns: int) -> bytes:
    # Only cache small derivatives, never decoded originals. JPEG can downsample during decode.
    from PIL import Image, ImageOps
    try:
        opened = Image.open(path, formats=['JPEG', 'PNG', 'WEBP'])
    except Image.DecompressionBombError as exc:
        raise ValueError('Unsupported image dimensions') from exc
    with opened as image:
        # Use only the default image; a second frame may be a phone's HDR gain map.
        if image.width * image.height > 16_000_000:
            raise ValueError('Unsupported image dimensions')
        image.thumbnail((320, 320), reducing_gap=None)
        thumb = ImageOps.exif_transpose(image)
        thumb.info.clear()
        stream = BytesIO()
        thumb.save(stream, format='WEBP', quality=82, method=2)
        return stream.getvalue()


@router.get('/thumbnails/{filename}', response_class=Response)
async def get_post_thumbnail(filename: str, session: AsyncSession = Depends(get_db)):
    if not post_images.LOCAL_IMAGE.fullmatch('/static/uploads/forum/' + filename):
        raise HTTPException(404)
    if await post_images.hidden_post_image(session, '/static/uploads/forum/' + filename):
        raise HTTPException(404)
    path = post_images.UPLOAD_DIR / filename
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404)
    async with image_processing():
        try:
            data = await run_in_threadpool(_post_thumbnail, path, path.stat().st_mtime_ns)
        except (OSError, ValueError, SyntaxError, ImportError, KeyError):
            raise HTTPException(422, '无法生成缩略图') from None
    return Response(data, media_type='image/webp', headers={'Cache-Control': 'private, no-cache'})


@router.get("/posts/{post_id}/reading")
async def get_post_reading(post_id: int, session: AsyncSession = Depends(get_db)):
    """Independent of the view-counting detail request, including on failure."""
    rows = (await session.execute(POST_READING, {
        'post_id': post_id, 'recent_since': datetime.utcnow() - timedelta(days=30),
    })).mappings().all()
    if not rows:
        raise HTTPException(status_code=404, detail="Post not found")
    result = {'related': [], 'latest': [], 'previous': None, 'next': None}
    for row in rows:
        item = dict(row)
        kind = item.pop('kind')
        if kind in ('previous', 'next'):
            result[kind] = {'id': item['id'], 'title': item['title']}
        elif kind:
            result[kind].append(item)
    return result


@router.get("/posts/{post_id}/comments", response_model=CommentPage)
async def list_comments(post_id: int, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
                        sort: Literal["oldest", "latest"] = "oldest", root_id: int | None = Query(None, gt=0),
                        after: int | None = Query(None, gt=0), focus: int | None = Query(None, gt=0),
                        user=Depends(get_optional_user), session: AsyncSession = Depends(get_db)):
    if not await session.scalar(select(Post.id).where(Post.id == post_id, Post.is_hidden.is_(False))):
        raise HTTPException(404, "帖子不可见")
    return await comment_page(session, post_id, user, offset, limit, sort, root_id=root_id, after=after, focus=focus)


@router.get("/posts/{post_id}", response_model=PostDetailResponse)
async def get_post_detail(post_id: int, comment_offset: int = Query(0, ge=0),
                          comment_limit: int = Query(30, ge=1, le=100),
                          comment_sort: Literal["oldest", "latest"] = "oldest",
                          user=Depends(get_optional_user), session: AsyncSession = Depends(get_db)):
    from sqlalchemy.orm import selectinload
    result = await session.execute(
        select(Post)
        .where(Post.id == post_id, Post.is_hidden.is_(False))
        .options(
            selectinload(Post.user),
        )
    )
    post = result.scalar_one_or_none()
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    await session.execute(update(Post).where(Post.id == post_id).values(view_count=Post.view_count + 1))
    await session.commit()
    await session.refresh(post)

    like_count = await session.scalar(select(func.count(PostLike.id)).where(PostLike.post_id == post_id))
    liked = bool(user and await session.scalar(select(PostLike.id).where(PostLike.post_id == post_id, PostLike.user_id == user.id).limit(1)))
    discussion = await comment_page(session, post_id, user, comment_offset, comment_limit, comment_sort)

    return {
        "id": post.id,
        "user_id": post.user_id,
        "title": post.title,
        "tag": post.tag or "钓友交流",
        "section": post.section,
        "classification": (await taxonomy.for_owners(session, "posts", [post.id])).get(post.id, []),
        "content": post.content,
        "image_urls": post.image_urls,
        "view_count": post.view_count or 0,
        "created_at": post.created_at,
        "updated_at": post.updated_at,
        "user_nickname": public_user_nickname(post.user),
        "user_level": post.user.level if post.user else 1,
        "user_title": post.user.title if post.user else "初学钓手",
        "like_count": like_count or 0, "liked": liked,
        "is_pinned": post.pinned_at is not None,
        "can_pin": bool(user and is_super_admin_user(user)),
        "is_featured": post.is_featured,
        "related_spot_id": await taxonomy.public_post_spot(session, post_id),
        **discussion
    }

@router.post("/posts", response_model=PostResponse)
async def create_post(post_data: PostCreate, user = Depends(require_can_post_user), session: AsyncSession = Depends(get_db)):
    async with post_images.association_lock():
        post_data.image_urls = post_images.merged_images([], None, post_data.image_urls, user.id)
        post = await PostRepository.create_post(session, user.id, post_data)
        post_images.mark_linked(post.image_urls)
    user = (await session.execute(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))).scalar_one()
    await ExperienceService.award_post(session, user, post)
    await BadgeService.unlock_eligible_badges(session, user.id)
    return PostResponse(
        id=post.id,
        user_id=post.user_id,
        title=post.title,
        tag=post.tag or "钓友交流",
        classification=(await taxonomy.for_owners(session, "posts", [post.id])).get(post.id, []),
        section=post.section,
        content=post.content,
        image_urls=post.image_urls,
        view_count=post.view_count or 0,
        created_at=post.created_at,
        updated_at=post.updated_at,
        user_nickname=public_user_nickname(user),
        user_level=user.level,
        user_title=user.title,
        comment_count=0,
        like_count=0,
        is_featured=post.is_featured,
        is_pinned=post.pinned_at is not None,
    )


@router.post("/images")
async def upload_forum_image(
    image: UploadFile = File(...),
    upload_id: Optional[str] = Header(default=None, alias="Upload-Id"),
    user = Depends(require_can_post_user),
):
    try:
        identity = UUID(upload_id).hex if upload_id else uuid4().hex
    except ValueError:
        raise HTTPException(422, "Invalid upload identifier")
    try:
        content = await image.read(post_images.MAX_BYTES + 1)
        cleaned = await process_image(content, image.content_type, post_images.MAX_BYTES)
        async with post_images.association_lock():
            return post_images.store_image(content, cleaned, image.content_type, user.id, identity)
    finally:
        await image.close()

@router.put("/posts/{post_id}", response_model=PostResponse)
async def update_post(post_id: int, post_data: PostUpdate, user = Depends(require_can_post_user), session: AsyncSession = Depends(get_db)):
    async with post_images.association_lock():
        result = await session.execute(select(Post).where(Post.id == post_id).with_for_update())
        post = result.scalar_one_or_none()
        if not post or post.is_hidden:
            raise HTTPException(status_code=404, detail="Post not found")
        if not can_manage_user_content(user, post.user_id):
            raise HTTPException(status_code=403, detail="Not authorized to update this post")
        if post_data.image_changes is not None and post_data.image_urls is not None:
            raise HTTPException(422, "Choose image_changes or image_urls")
        post_data.image_urls = post_images.merged_images(post.image_urls, post_data.image_changes, post_data.image_urls, user.id)
        updated_post = await PostRepository.update_post(session, post, post_data)
        post_images.mark_linked(updated_post.image_urls)
    comment_result = await session.execute(
        select(func.count(Comment.id)).where(Comment.post_id == updated_post.id)
    )
    comment_count = comment_result.scalar() or 0
    like_count = await session.scalar(select(func.count(PostLike.id)).where(PostLike.post_id == updated_post.id))
    author = user if user.id == updated_post.user_id else await session.get(User, updated_post.user_id)
    classifications = await taxonomy.for_owners(session, "posts", [updated_post.id])
    return build_post_response(updated_post, author, comment_count, like_count or 0, classifications.get(updated_post.id))

@router.delete("/posts/{post_id}")
async def delete_post(post_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    post = await PostRepository.get_post_by_id(session, post_id)
    if not post:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    if not can_manage_user_content(user, post.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this post")

    await PostRepository.delete_post(session, post)
    return {"message": "Post deleted successfully"}

@router.post("/posts/{post_id}/comments", response_model=CommentResult)
async def create_comment(post_id: int, comment_data: CommentCreate, user=Depends(require_can_post_user),
                         session: AsyncSession = Depends(get_db)):
    if not await session.scalar(select(Post.id).where(
            Post.id == post_id, Post.is_hidden.is_(False)).with_for_update(read=True)):
        raise HTTPException(404, "帖子不可见，无法发表评论")

    # Serialize per-author retries before testing the key and awarding XP.
    user = (await session.execute(select(User).where(User.id == user.id)
            .with_for_update().execution_options(populate_existing=True))).scalar_one()
    comment = None
    if comment_data.request_key:
        comment = await session.scalar(select(Comment).where(
            Comment.user_id == user.id, Comment.request_key == str(comment_data.request_key)))
        if comment and (comment.post_id != post_id or comment.content != comment_data.content
                        or comment.parent_id != comment_data.parent_id):
            raise HTTPException(409, "该请求已提交，请检查评论列表")
    if not comment:
        parent = None
        if comment_data.parent_id is not None:
            parent = await session.scalar(select(Comment).where(
                Comment.id == comment_data.parent_id, Comment.post_id == post_id).with_for_update(read=True))
            if not parent:
                raise HTTPException(409, "回复目标已删除或不可见，请重新选择")
        comment = await CommentRepository.create_comment(session, post_id, user.id, comment_data, parent)
        await ExperienceService.award_comment(session, user, comment)
        await session.commit()  # also persist when the daily XP cap was reached
    data = await records(session, post_id, [comment.id], user)
    if comment.id not in data:
        raise HTTPException(409, "评论已被删除")
    return dict(data[comment.id], **await totals(session, post_id, comment.root_id))


@router.put("/comments/{comment_id}", response_model=CommentResponse)
async def update_comment(comment_id: int, comment_data: CommentUpdate, user = Depends(require_can_post_user), session: AsyncSession = Depends(get_db)):
    comment = await CommentRepository.get_comment_by_id(session, comment_id)
    if not comment or not await session.scalar(select(Post.id).where(Post.id == comment.post_id, Post.is_hidden.is_(False))):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    if not can_manage_user_content(user, comment.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to update this comment")

    updated_comment = await CommentRepository.update_comment(session, comment, comment_data)
    return (await records(session, comment.post_id, [updated_comment.id], user))[updated_comment.id]


@router.delete("/comments/{comment_id}")
async def delete_comment(comment_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    comment = await CommentRepository.get_comment_by_id(session, comment_id)
    if not comment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    if not can_manage_user_content(user, comment.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this comment")

    post_id, thread = comment.post_id, comment.root_id or comment.id
    await CommentRepository.delete_comment(session, comment)
    return {"message": "Comment deleted successfully", **await totals(session, post_id, thread)}


@router.post("/posts/{post_id}/likes")
async def like_post(post_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    post = await PostRepository.get_post_by_id(session, post_id)
    if not post or post.is_hidden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    if post.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot like your own post")

    await session.scalar(select(User.id).where(User.id == post.user_id).with_for_update())
    like = await LikeRepository.create_post_like(session, post_id, user.id)
    if not like:
        return {"message": "已点赞", "liked": True}

    owner = await session.get(User, post.user_id)
    if owner:
        await ExperienceService.award_post_like(session, owner, post.id)
    await session.commit()
    return {"message": "Liked successfully", "liked": True}


@router.post("/comments/{comment_id}/likes")
async def like_comment(comment_id: int, user = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    comment = await CommentRepository.get_comment_by_id(session, comment_id)
    if not comment or not await session.scalar(select(Post.id).where(Post.id == comment.post_id, Post.is_hidden.is_(False))):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found")
    if comment.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot like your own comment")

    await session.scalar(select(User.id).where(User.id == comment.user_id).with_for_update())
    like = await LikeRepository.create_comment_like(session, comment_id, user.id)
    if not like:
        return {"message": "已点赞", "liked": True}

    owner = await session.get(User, comment.user_id)
    if owner:
        await ExperienceService.award_comment_like(session, owner, comment.id)
    await session.commit()
    return {"message": "Liked successfully", "liked": True}


@router.put('/posts/{post_id}/pin')
async def set_post_pin(post_id: int, pinned: bool, admin=Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    if not is_super_admin_user(admin):
        raise HTTPException(status_code=403, detail='仅超级管理员可设置置顶')
    post = (await session.execute(
        select(Post).where(Post.id == post_id, Post.is_hidden.is_(False)).with_for_update()
    )).scalar_one_or_none()
    if post is None:
        raise HTTPException(status_code=404, detail='帖子不存在')
    if pinned != (post.pinned_at is not None):
        post.pinned_at = datetime.utcnow() if pinned else None
    await session.commit()
    return {'is_pinned': pinned}


@router.post("/posts/{post_id}/feature", response_model=PostResponse)
async def feature_post(post_id: int, admin = Depends(require_admin_user), session: AsyncSession = Depends(get_db)):
    post = await PostRepository.get_post_by_id(session, post_id)
    if not post or post.is_hidden:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    owner = await session.get(User, post.user_id)
    was_featured = post.is_featured
    post.is_featured = True
    if owner and not was_featured:
        await ExperienceService.award_featured_post(session, owner, post.id)
    else:
        await session.commit()
    await session.refresh(post)

    comment_result = await session.execute(select(func.count(Comment.id)).where(Comment.post_id == post.id))
    like_result = await session.execute(select(func.count(PostLike.id)).where(PostLike.post_id == post.id))
    return PostResponse(
        id=post.id,
        user_id=post.user_id,
        title=post.title,
        tag=post.tag or "野钓",
        section=post.section,
        content=post.content,
        image_urls=post.image_urls,
        view_count=post.view_count or 0,
        created_at=post.created_at,
        updated_at=post.updated_at,
        user_nickname=public_user_nickname(owner) if owner else PUBLISHER_DISPLAY_NAME,
        user_level=owner.level if owner else 1,
        user_title=owner.title if owner else "初学钓手",
        comment_count=comment_result.scalar() or 0,
        like_count=like_result.scalar() or 0,
        is_featured=post.is_featured,
        is_pinned=post.pinned_at is not None,
    )
