"""Dry-run by default. Apply only during an approved maintenance window."""
import argparse
import asyncio
import json
import time
from pathlib import Path
from sqlalchemy import select, String, cast
from app.core.config import async_session
from app.models import Post
from app.services import post_images

async def collect(apply=False, limit=50):
    counts = {'candidates': 0, 'deleted': 0, 'linked': 0}
    async with post_images.association_lock():
        async with async_session() as session:
            for marker in (post_images.UPLOAD_DIR / '.pending').glob('*.json'):
                if counts['candidates'] >= limit:
                    break
                try:
                    metadata = json.loads(marker.read_text())
                    if time.time() - float(metadata['created']) < 7 * 86400:
                        continue
                except (ValueError, KeyError, OSError):
                    continue
                name = marker.name[:-5]
                url = '/static/uploads/forum/' + name
                if not post_images.LOCAL_IMAGE.fullmatch(url):
                    continue
                counts['candidates'] += 1
                linked = await session.scalar(select(Post.id).where(cast(Post.image_urls, String).contains(url, autoescape=True)).limit(1))
                if linked:
                    counts['linked'] += 1
                    if apply:
                        marker.unlink()
                    continue
                path = post_images.UPLOAD_DIR / name
                if apply and not path.is_symlink():
                    path.unlink(missing_ok=True)
                    marker.unlink()
                    counts['deleted'] += 1
    return counts

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(asyncio.run(collect(args.apply))))
