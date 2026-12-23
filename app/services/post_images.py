"""Image associations use the existing ordered JSON URLs; never delete on edit."""
import asyncio
from contextlib import asynccontextmanager
import fcntl
import hashlib
import json
import logging
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from fastapi import HTTPException

UPLOAD_DIR = Path(__file__).resolve().parents[1] / 'static/uploads/forum'
MAX_IMAGES = 9
MAX_BYTES = 5 * 1024 * 1024
LOCAL_IMAGE = re.compile(r'^/static/uploads/forum/(\d+)_([a-f0-9]{32})\.(jpg|png|webp)$')

@asynccontextmanager
async def association_lock():
    # Shared with the optional delayed collector, across workers on this host.
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with (UPLOAD_DIR / '.associations.lock').open('a') as lock:
        deadline = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise HTTPException(503, '图片正在保存，请稍后重试')
                await asyncio.sleep(.05)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def owned_image(url, user_id):
    match = LOCAL_IMAGE.fullmatch(url)
    if not match or int(match[1]) != user_id:
        raise HTTPException(403, '只能关联本人上传的图片')
    path = UPLOAD_DIR / Path(url).name
    if not path.is_file() or path.is_symlink():
        raise HTTPException(422, '上传图片不存在，请重新上传')


def merged_images(current, change, legacy, user_id):
    current = list(dict.fromkeys(current or []))
    if change is not None:
        base, removed, added, order = change.existing, change.removed, change.added, change.order
        if len(set(base)) != len(base) or len(set(removed)) != len(removed) or len(set(added)) != len(added):
            raise HTTPException(422, '图片列表包含重复项')
        if not set(removed) <= set(base):
            raise HTTPException(422, '删除的图片不在原帖中')
        for url in added:
            if url not in base:
                owned_image(url, user_id)
        expected = set(base).difference(removed).union(added)
        if len(set(order)) != len(order) or set(order) != expected:
            raise HTTPException(422, '图片排序必须包含所有保留及新增图片')
        # Same payload is safe to retry after a lost successful response.
        if current != base and current != order:
            raise HTTPException(409, '帖子图片已被其他操作更新，请重新打开编辑')
        result = list(order)
    elif legacy is not None:
        # Backward compatibility: explicit legacy list; omissions remain unchanged.
        result = list(dict.fromkeys(legacy))
        for url in result:
            if url not in current:
                owned_image(url, user_id)
    else:
        return current
    if len(result) > MAX_IMAGES and len(result) > len(current):
        raise HTTPException(422, '最多添加 9 张图片')
    return result


def mark_linked(urls):
    for url in urls or []:
        if LOCAL_IMAGE.fullmatch(url):
            # File remains; only the temporary marker is removed after DB commit.
            try:
                (UPLOAD_DIR / '.pending' / (Path(url).name + '.json')).unlink(missing_ok=True)
            except OSError:
                # Commit already succeeded. The collector checks DB references again.
                logging.getLogger(__name__).warning('Post image marker cleanup deferred')


def store_image(content, cleaned, mime, user_id, upload_id):
    suffix = {'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}.get(mime)
    valid = (suffix == 'jpg' and content.startswith(b'\xff\xd8\xff') and content.endswith(b'\xff\xd9') or
             suffix == 'png' and content.startswith(b'\x89PNG\r\n\x1a\n') and b'IEND' in content[-16:] or
             suffix == 'webp' and content[:4] == b'RIFF' and content[8:12] == b'WEBP')
    if not suffix or not valid:
        raise HTTPException(400, '图片内容与格式不符，仅支持 JPG、PNG、WebP')
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(400, '每张图片不能超过 5MB')
    filename = f'{user_id}_{upload_id}.{suffix}'
    path = UPLOAD_DIR / filename
    digest = hashlib.sha256(cleaned).hexdigest()
    if path.exists():
        if path.is_symlink():
            raise HTTPException(409, '图片存储标识冲突')
        previous = path.read_bytes()
        if previous != cleaned and previous != content:
            raise HTTPException(409, '上传标识已用于其他图片')
    else:
        pending = UPLOAD_DIR / '.pending'
        pending.mkdir(parents=True, exist_ok=True)
        marker = pending / (filename + '.json')
        temp_path = None
        try:
            with NamedTemporaryFile(dir=UPLOAD_DIR, prefix='.upload-', delete=False) as temporary:
                temp_path = Path(temporary.name)
                temporary.write(cleaned)
            marker.write_text(json.dumps({'created':time.time(), 'sha256':digest}))
            temp_path.replace(path)
        except BaseException:
            marker.unlink(missing_ok=True)
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise
    return {'url': '/static/uploads/forum/' + filename, 'id':filename, 'status':'success'}


async def hidden_post_image(session, url):
    """Keep pending uploads accessible while blocking images used only by hidden posts."""
    from sqlalchemy import String, cast, select
    from app.models import Post
    query = select(Post.is_hidden, Post.image_urls).where(cast(Post.image_urls, String).contains(url, autoescape=True))
    hidden = False
    for is_hidden, image_urls in (await session.execute(query)).all():
        if url not in (image_urls or []):
            continue
        if not is_hidden:
            return False
        hidden = True
    if hidden:
        return True
    # Unlinked previously published files lose direct access. A newly uploaded
    # draft keeps its existing preview until the association marker is cleared.
    if not LOCAL_IMAGE.fullmatch(url):
        return True
    marker = UPLOAD_DIR / '.pending' / (Path(url).name + '.json')
    return not marker.is_file()
