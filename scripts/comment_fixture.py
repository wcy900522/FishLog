"""Synthetic browser fixtures. Run only inside the dedicated empty local Compose project."""
import asyncio
import os
from datetime import datetime, timedelta

from sqlalchemy import select
from app.core.config import async_session, engine
from app.core.security import SecurityService
from app.models import User, Post, Comment


async def main():
    if (engine.url.host, engine.url.database, engine.url.username) != ('db', 'fishlog_local', 'fishlog_local'):
        raise RuntimeError('Requires local Compose DB')
    async with async_session() as db:
        if await db.scalar(select(User.id).limit(1)):
            raise RuntimeError('Requires empty fixture database')
        password = SecurityService.get_password_hash(os.environ['LOCAL_USER_PASSWORD'])
        users = [User(nickname=name, password_hash=password, email=f'reader{i}@example.com',
                      level=i+3, title='探海钓手', can_post=i != 4)
                 for i, name in enumerate(['拾浪', '海边的钓鱼人', '清晨出海', '阿舟', '只读访客'])]
        db.add_all(users)
        await db.flush()
        for index, size in enumerate([0, 1, 3, 10, 50, 100, 500, 10]):
            post = Post(user_id=users[1].id, section='guide' if index in (2, 5) else 'community',
                        title=['潮水转向时怎么找鱼', '清晨的第一口', '岸边选位的三个细节', '海边试竿日记',
                               '小潮天的收获', '近海慢摇铁板入门', '东戴河近海，聊聊铁板的选重', '秋日船钓随记'][index],
                        tag='海钓', content='这周和几位老朋友一起出海，天刚亮就到了钓点。海面看着平静，水下的流速却变化很快。\n'
                        + '试了几种不同克重的铁板，顺流和逆流的手感差别很大。想听听大家平时是怎么判断的。\n' * (18 if size == 500 else 1))
            db.add(post)
            await db.flush()
            for i in range(size):
                db.add(Comment(post_id=post.id, user_id=users[1+i%3].id,
                               content=['东戴河这个季节用什么克重的铁板比较合适？', '我习惯先看水深，再根据走水的速度调整。',
                                        '上次去的时候刚好赶上小潮，40 克也能顺利触底。', '多谢分享，下周准备去试一试！'][i%4],
                               created_at=datetime(2026, 11, 10, 7, 0) + timedelta(minutes=i*7)))
        await db.flush()
        if 'root_id' in Comment.__table__.c:
            root = await db.scalar(select(Comment).where(Comment.post_id == post.id).order_by(Comment.id))
            parent = root
            for i in range(24):
                parent = Comment(post_id=post.id, user_id=users[1+(i+1)%3].id, parent_id=parent.id,
                                 root_id=root.id, content=[
                                     '8～13 米水深，可以根据水流选择 40 克或者 60 克。',
                                     '如果水流比较急，是不是需要增加到 80 克？',
                                     '可以，先试试能不能稳定触底。'][i%3])
                db.add(parent)
                await db.flush()
        await db.commit()
    await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
