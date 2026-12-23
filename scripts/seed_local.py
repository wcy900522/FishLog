"""Create synthetic fixtures in the isolated Windows Compose database only."""
import asyncio
from datetime import datetime
import os
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine import make_url

from app.core.config import async_session, engine, settings
from app.core.security import SecurityService
from app.models import Bait, FishSpecies, FishingSpot, Post, User
from app.services.badge_service import BadgeService


async def seed():
    url = make_url(settings.DATABASE_URL)
    if (url.host, url.database, url.username) != ('db', 'fishlog_local', 'fishlog_local'):
        raise RuntimeError('Local seed requires the isolated fishlog_local database.')

    async with async_session() as session:
        for email, nickname, variable, admin in (
            ('admin@fishlog.test', '本地管理员', 'LOCAL_ADMIN_PASSWORD', True),
            ('angler@fishlog.test', '本地钓友', 'LOCAL_USER_PASSWORD', False),
        ):
            user = await session.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, nickname=nickname, is_admin=admin,
                            agreement_accepted_at=datetime.utcnow(),
                            password_hash=SecurityService.get_password_hash(os.environ[variable]))
                session.add(user)
            if not admin:
                author = user
        await session.flush()
        await BadgeService.seed_badges(session)

        if not await session.scalar(select(FishSpecies).where(FishSpecies.name == '鲫鱼')):
            session.add(FishSpecies(name='鲫鱼', category='淡水鱼', description='本地演示数据'))
        bait = await session.scalar(select(Bait).where(Bait.name == '本地测试蚯蚓'))
        if bait is None:
            session.add(Bait(name='本地测试蚯蚓', bait_type='活饵', note='本地演示数据'))
        elif bait.bait_type == '天然饵' and bait.note == '本地演示数据':
            bait.bait_type = '活饵'
        if not await session.scalar(select(FishingSpot).where(FishingSpot.catalog_key == 'local-demo-spot')):
            session.add(FishingSpot(catalog_key='local-demo-spot', name='本地演示钓点',
                                    province='北京', city='北京', water_type='lake',
                                    latitude=39.9, longitude=116.4, description='合成测试数据'))
        for title, tag, section in (
            ('本地演示钓法攻略', '技术分享', 'guide'),
            ('本地演示出钓日记', '出钓日记', 'community'),
        ):
            if not await session.scalar(select(Post).where(Post.title == title, Post.user_id == author.id)):
                session.add(Post(user_id=author.id, title=title, tag=tag, section=section,
                                 content='仅用于本地开发环境的合成测试内容。'))
        sql = Path(__file__).with_name('seed_sea_directory.sql').read_text(encoding='utf-8')
        for statement in sql.split(';'):
            if statement.strip():
                await session.execute(text(statement))
        await session.commit()
    await engine.dispose()
    print('Local fixtures ready.')


if __name__ == '__main__':
    asyncio.run(seed())
