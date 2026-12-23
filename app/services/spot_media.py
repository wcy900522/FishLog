"""Produce metadata-free display images; originals do not enter the static tree."""
from io import BytesIO
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from app.models.sea import SpotMedia
from app.services.public_spots import MEDIA_PATH

ROOT = Path(__file__).resolve().parents[2] / ".private-media"
MAX_BYTES = 5 * 1024 * 1024
IMAGE_SLOT = asyncio.Semaphore(1)
PUBLIC_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


def render(raw, output_format="JPEG", input_format=None, max_bytes=MAX_BYTES):
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(BytesIO(raw), formats=[input_format] if input_format else ["JPEG", "PNG", "WEBP"]) as opened:
            if opened.width * opened.height > 16_000_000 or getattr(opened, "n_frames", 1) != 1:
                raise HTTPException(422, "请上传不超过 1600 万像素的静态图片")
            image = ImageOps.exif_transpose(opened)
            image.thumbnail((2400, 2400), reducing_gap=None)
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            clean = image.convert("RGBA" if output_format != "JPEG" and has_alpha else "RGB")
            clean.info.clear()
            stream = BytesIO()
            clean.save(stream, format=output_format, quality=85)
            result = stream.getvalue()
            if len(result) > max_bytes:
                raise HTTPException(413, "处理后的图片超过大小上限")
            return result
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "无法读取图片") from exc


@asynccontextmanager
async def image_processing():
    try:
        await asyncio.wait_for(IMAGE_SLOT.acquire(), timeout=5)
    except asyncio.TimeoutError:
        raise HTTPException(503, "图片处理繁忙，请稍后重试") from None
    try:
        yield
    finally:
        IMAGE_SLOT.release()


async def process_image(raw, mime=None, max_bytes=MAX_BYTES):
    if not raw or len(raw) > max_bytes:
        raise HTTPException(413, "图片超过大小上限或为空")
    if mime is not None and mime not in PUBLIC_FORMATS:
        raise HTTPException(400, "仅支持 JPG、PNG 和 WebP 图片")
    output_format = PUBLIC_FORMATS[mime] if mime else "JPEG"
    async with image_processing():
        return await run_in_threadpool(render, raw, output_format, PUBLIC_FORMATS.get(mime), max_bytes)


async def upload(session, image, kind, owner, consent):
    try:
        raw = await image.read(MAX_BYTES + 1)
    finally:
        await image.close()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "图片最多 5 MiB")
    content = await process_image(raw)
    key = uuid4().hex
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = ROOT / key
    try:
        path.write_bytes(content)
        session.add(SpotMedia(key=key, kind=kind, owner_id=owner, consent=consent, approved=False))
        await session.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return {"url": f"/media/{kind}/{key}"}


async def allowed_urls(session, values, kind):
    keys = set()
    for value in values:
        for path in (value.split(",") if isinstance(value, str) else value or []):
            if isinstance(path, str) and MEDIA_PATH.fullmatch(path) and path.startswith(f"/media/{kind}/"):
                keys.add(path.rsplit("/", 1)[1])
    if not keys:
        return set()
    result = await session.execute(select(SpotMedia.key).where(
        SpotMedia.key.in_(keys), SpotMedia.kind == kind, SpotMedia.consent.is_(True), SpotMedia.approved.is_(True)))
    return {f"/media/{kind}/{key}" for key in result.scalars()}


async def check_ownership(session, values, kind, owner_id):
    paths = values.split(",") if isinstance(values, str) else values or []
    keys = {path.rsplit("/", 1)[1] for path in paths if path.startswith("/media/")}
    if not keys:
        return
    result = await session.execute(select(SpotMedia.key).where(
        SpotMedia.key.in_(keys), SpotMedia.owner_id == owner_id, SpotMedia.kind == kind))
    if keys != set(result.scalars()):
        raise HTTPException(422, "照片不属于该记录的作者")
