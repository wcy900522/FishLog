"""Exercise section boundaries against an isolated SQL database and real API routes."""
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.api.forum import router
from app.core.config import Base, get_db, settings
from app.core.deps import get_current_user, get_optional_user
from app.models import Comment, Post, PostLike, User


class AsyncSessionAdapter:
    """Run the async endpoints' SQL synchronously in an in-memory SQLite fixture."""
    def __init__(self, session):
        self.session = session

    def add(self, obj):
        self.session.add(obj)

    async def execute(self, query):
        return self.session.execute(query)

    async def scalar(self, query):
        return self.session.scalar(query)

    async def scalars(self, query):
        return self.session.scalars(query)

    async def flush(self):
        self.session.flush()

    async def get(self, model, key):
        return self.session.get(model, key)

    async def commit(self):
        self.session.commit()

    async def refresh(self, obj):
        self.session.refresh(obj)


class PostSectionsApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine, expire_on_commit=False)
        self.owner = User(id=101, nickname='原作者', password_hash='test')
        self.stranger = User(id=102, nickname='其他钓友', password_hash='test')
        self.admin = User(id=103, nickname='管理员', password_hash='test', is_admin=True)
        self.session.add_all([self.owner, self.stranger, self.admin])
        self.session.add_all([
            Post(id=201, user_id=101, title='海钓日常', content='今天聊海钓', tag='海钓', section='community'),
            Post(id=202, user_id=101, title='海钓教程', content='海钓线组步骤', tag='海钓', section='guide'),
            Post(id=203, user_id=101, title='海钓鱼获', content='今天的鱼获', tag='秀出鱼获', section='community'),
            Post(id=204, user_id=101, title='海钓评测', content='鱼竿使用体验', tag='装备评测', section='guide'),
            Comment(id=301, post_id=202, user_id=102, content='原有评论'),
            PostLike(id=401, post_id=202, user_id=102),
        ])
        self.session.commit()
        self.actor = self.owner
        adapter = AsyncSessionAdapter(self.session)

        async def database():
            yield adapter

        async def actor():
            return self.actor

        self.app = FastAPI()
        self.app.include_router(router)
        self.app.dependency_overrides[get_db] = database
        self.app.dependency_overrides[get_current_user] = actor
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url='http://test')
        award = patch('app.api.forum.ExperienceService.award_post', AsyncMock())
        award.start()
        self.addCleanup(award.stop)

    async def asyncTearDown(self):
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    async def ids(self, path, **params):
        response = await self.client.get(path, params=params)
        self.assertEqual(response.status_code, 200, response.text)
        return {p['id'] for p in response.json()}

    async def test_list_search_and_hot_do_not_mix_sections(self):
        self.assertEqual(await self.ids('/api/forum/posts'), {201, 203})
        for path, params in [('/api/forum/posts', {}), ('/api/forum/posts', {'sort': 'hot'}),
                             ('/api/forum/posts/search', {'keyword': '海钓'})]:
            with self.subTest(path=path, params=params):
                self.assertEqual(await self.ids(path, section='community', **params), {201, 203})
                self.assertEqual(await self.ids(path, section='guide', **params), {202, 204})
                self.assertEqual(await self.ids(path, section='guide', tag='海钓', **params), {202})
                self.assertEqual(await self.ids(path, section='community', tag='海钓', **params), {201})

    async def test_pagination_stays_in_selected_section(self):
        first = await self.ids('/api/forum/posts', section='guide', limit=1)
        second = await self.ids('/api/forum/posts', section='guide', limit=1, skip=1)
        self.assertFalse(first & second)
        self.assertEqual(first | second, {202, 204})
        self.assertEqual(await self.ids('/api/forum/posts', section='guide', skip=2), set())

    async def test_feed_people_and_activity_are_independent_of_sort(self):
        now = datetime.utcnow()
        self.owner.avatar = '/static/uploads/avatars/owner.jpg'
        self.session.add_all(User(id=i, nickname=f'钓友{i}', password_hash='fixture') for i in range(104, 109))
        for i, uid in enumerate([102, 104, 105, 106, 107, 108, 102, 101]):
            self.session.add(Comment(post_id=201, user_id=uid, content='回复',
                created_at=now - timedelta(days=15-i)))
        self.session.get(Post, 201).created_at = now - timedelta(days=20)
        self.session.commit()
        for sort in ('latest', 'hot', 'active'):
            response = await self.client.get('/api/forum/posts', params={'sort':sort})
            data = {post['id']:post for post in response.json()}
            self.assertEqual(data[201]['user_avatar'], self.owner.avatar)
            self.assertEqual([p['user_id'] for p in data[201]['participants']], [102,108,107,106])
            self.assertEqual(data[201]['comment_count'], 8)
            self.assertEqual(data[201]['activity_at'], (now-timedelta(days=8)).isoformat())
            self.assertEqual(data[203]['participants'], [])
            self.assertEqual(data[203]['activity_at'], data[203]['created_at'])

    async def test_attachment_order_visibility_and_empty_body(self):
        from app.services import post_images
        from tempfile import TemporaryDirectory
        from PIL import Image
        urls = [f'/static/uploads/forum/101_{i:032x}.png' for i in range(5)]
        with TemporaryDirectory() as folder, patch.object(post_images, 'UPLOAD_DIR', Path(folder)):
            for url in urls:
                Image.new('RGB', (420, 100)).save(Path(folder) / Path(url).name)
            post = self.session.get(Post, 201)
            post.image_urls = urls
            post.content = ''
            self.session.commit()
            path = '/api/forum/posts/201'
            thumb = '/api/forum/thumbnails/' + Path(urls[2]).name
            self.assertEqual((await self.client.get(thumb)).status_code, 200)
            post.is_hidden = True
            self.session.commit()
            self.assertNotIn(urls[0], (await self.client.get('/api/forum/posts')).text)
            self.assertEqual((await self.client.get(thumb)).status_code, 404)
            self.assertEqual((await self.client.get(path)).status_code, 404)
            post.is_hidden = False
            self.session.commit()
            self.assertEqual((await self.client.post('/api/forum/posts', json={
                'title':'图片分享', 'content':'', 'image_urls':urls})).status_code, 422)
            previous = urls
            for ordered in ([urls[2], *urls[:2], *urls[3:]], urls[2:3], []):
                changes = dict(existing=previous, added=[], order=ordered,
                               removed=[url for url in previous if url not in ordered])
                result = await self.client.put(path, json={'image_changes':changes})
                self.assertEqual(result.status_code, 200, result.text)
                feed = (await self.client.get('/api/forum/posts')).json()
                self.assertEqual(next(p for p in feed if p['id']==201)['image_urls'] or [], ordered)
                self.assertEqual((await self.client.get(path)).json()['image_urls'] or [], ordered)
                previous = ordered
            self.assertEqual((await self.client.get(thumb)).status_code, 404)

    async def test_only_super_admin_can_pin_and_unpin(self):
        path = '/api/forum/posts/201'
        self.app.dependency_overrides[get_optional_user] = self.app.dependency_overrides[get_current_user]
        with patch.object(settings, 'SUPER_ADMIN_IDS', []), patch.object(settings, 'ROOT_ADMIN_IDS', []):
            for self.actor in (self.owner, self.admin):
                self.assertFalse((await self.client.get(path)).json()['can_pin'])
                for value in ('true', 'false'):
                    self.assertEqual((await self.client.put(path + '/pin?pinned=' + value)).status_code, 403)
            with patch.object(settings, 'SUPER_ADMIN_IDS', [self.admin.id]):
                self.assertTrue((await self.client.get(path)).json()['can_pin'])
                self.assertEqual((await self.client.put(path + '/pin?pinned=true')).json(), {'is_pinned': True})
                post = self.session.get(Post, 201)
                first_pin = post.pinned_at
                self.assertIsNotNone(first_pin)
                await self.client.put(path + '/pin?pinned=true')
                self.assertEqual(post.pinned_at, first_pin)
                self.assertFalse(post.is_featured)
                self.assertTrue((await self.client.get(path)).json()['is_pinned'])
                self.session.get(Post, 203).is_hidden = True
                self.assertEqual((await self.client.put('/api/forum/posts/203/pin?pinned=true')).status_code, 404)
            with patch.object(settings, 'ROOT_ADMIN_IDS', [self.admin.id]):
                self.assertEqual((await self.client.put(path + '/pin?pinned=false')).status_code, 200)
                self.assertIsNone(post.pinned_at)
        del self.app.dependency_overrides[get_current_user]
        self.assertEqual((await self.client.put(path + '/pin?pinned=true')).status_code, 401)

    async def test_feed_order_and_pins_across_search_and_pages(self):
        now = datetime.utcnow()
        self.session.get(Post, 201).created_at = now - timedelta(days=25)
        self.session.get(Post, 203).created_at = now - timedelta(hours=1)
        self.session.add(Post(id=205, user_id=101, title='海钓讨论', content='讨论', section='community',
                              created_at=now - timedelta(days=12)))
        for post_id, hours in [(201, [0, 210, 230, 240]), (205, [2, 3])]:
            for h in hours:
                self.session.add(Comment(user_id=102, post_id=post_id, content='回复', created_at=now - timedelta(hours=h)))
        self.session.commit()
        for path in ('/api/forum/posts', '/api/forum/posts/search?keyword=海钓'):
            for sort, expected in [('latest', [203, 205, 201]), ('active', [201, 203, 205]), ('hot', [205, 201, 203])]:
                posts = (await self.client.get(path + ('&' if '?' in path else '?') + 'sort=' + sort)).json()
                self.assertEqual([p['id'] for p in posts], expected)
                self.assertEqual(next(p for p in posts if p['id'] == 201)['comment_count'], 4)
        self.session.get(Post, 201).pinned_at = now
        self.session.get(Post, 203).pinned_at = now - timedelta(minutes=1)
        self.session.commit()
        for sort in ('latest', 'active', 'hot'):
            for path in ('/api/forum/posts', '/api/forum/posts/search'):
                query = dict(sort=sort, keyword='海钓', limit=1)
                for offset, expected in enumerate([201, 203, 205]):
                    posts = (await self.client.get(path, params=dict(query, skip=offset))).json()
                    self.assertEqual(posts[0]['id'], expected)
                    self.assertEqual(posts[0]['is_pinned'], offset < 2)
        self.assertEqual(await self.ids('/api/forum/posts/search', keyword='鱼获'), {203})
        self.assertEqual(await self.ids('/api/forum/posts', section='guide'), {202, 204})
        self.session.get(Post, 201).is_hidden = True
        self.session.commit()
        self.assertEqual(await self.ids('/api/forum/posts'), {203, 205})

    async def test_create_routes_explicit_topics_and_keeps_shared_topic_choice(self):
        cases = [('community', tag, 'guide') for tag in ['技术分享', '装备评测', '钓点攻略', '鱼种知识', '海况解读']]
        cases += [('guide', tag, 'community') for tag in ['秀出鱼获', '出钓日记', '求助问答', '约钓交流']]
        cases += [('guide', '海钓', 'guide'), ('community', '海钓', 'community')]
        for chosen, tag, expected in cases:
            with self.subTest(chosen=chosen, tag=tag):
                response = await self.client.post('/api/forum/posts', json={
                    'title': '聊聊钓鱼技术', 'content': '路亚海钓相关交流', 'tag': tag, 'section': chosen,
                })
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['section'], expected)

    async def test_old_clients_default_to_community_and_keep_guide_when_editing(self):
        response = await self.client.post('/api/forum/posts', json={'title': '普通交流', 'content': '有关海钓的闲聊'})
        self.assertEqual(response.json()['section'], 'community')
        response = await self.client.post('/api/forum/posts', json={'title': '技术总结', 'content': '分享步骤', 'tag': '技术分享'})
        self.assertEqual(response.json()['section'], 'guide')
        response = await self.client.put('/api/forum/posts/202', json={'title': '修改海钓教程'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['section'], 'guide')

    async def test_admin_move_preserves_author_comments_likes_and_detail_url(self):
        self.actor = self.admin
        response = await self.client.put('/api/forum/posts/202', json={'section': 'community'})
        self.assertEqual(response.status_code, 200, response.text)
        post = response.json()
        self.assertEqual((post['id'], post['user_id'], post['user_nickname']), (202, 101, '原作者'))
        self.assertEqual((post['comment_count'], post['like_count']), (1, 1))
        self.assertEqual(post['content'], '海钓线组步骤')
        self.assertIn(202, await self.ids('/api/forum/posts', section='community'))
        self.assertNotIn(202, await self.ids('/api/forum/posts', section='guide'))
        detail = await self.client.get('/api/forum/posts/202')
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()['comments'][0]['id'], 301)
        self.assertEqual(detail.json()['like_count'], 1)

    async def test_owner_can_reclassify_with_topic_and_section(self):
        response = await self.client.put('/api/forum/posts/201', json={'tag': '技术分享'})
        self.assertEqual(response.json()['section'], 'guide')
        response = await self.client.put('/api/forum/posts/201', json={'section': 'community', 'tag': '求助问答'})
        self.assertEqual(response.json()['section'], 'community')

    async def test_other_users_cannot_reclassify_and_invalid_sections_are_rejected(self):
        self.actor = self.stranger
        response = await self.client.put('/api/forum/posts/202', json={'section': 'community'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.session.get(Post, 202).section, 'guide')
        self.actor = self.owner
        for path in ['/api/forum/posts', '/api/forum/posts/search?keyword=海钓']:
            response = await self.client.get(path, params={'section': 'invalid', 'keyword': '海钓'})
            self.assertEqual(response.status_code, 422)
        response = await self.client.put('/api/forum/posts/202', json={'section': 'invalid'})
        self.assertEqual(response.status_code, 422)
        del self.app.dependency_overrides[get_current_user]
        response = await self.client.put('/api/forum/posts/202', json={'section': 'community'})
        self.assertEqual(response.status_code, 401)


class PostSectionsMigrationTest(unittest.TestCase):
    def test_pin_migration_preserves_posts(self):
        path = Path(__file__).resolve().parents[1] / 'alembic/versions/20261228_0019_post_pins.py'
        spec = importlib.util.spec_from_file_location('pin_migration', path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = create_engine('sqlite://')
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            conn.execute(text('CREATE TABLE posts (id INTEGER PRIMARY KEY, section TEXT, is_hidden BOOLEAN, created_at DATETIME)'))
            conn.execute(text('CREATE TABLE comments (id INTEGER PRIMARY KEY, post_id INTEGER)'))
            conn.execute(text('INSERT INTO posts (id) VALUES (1)'))
            migration.upgrade()
            self.assertEqual(conn.execute(text('SELECT id, pinned_at FROM posts')).one(), (1, None))
            migration.downgrade()
            self.assertNotIn('pinned_at', {c['name'] for c in inspect(conn).get_columns('posts')})
            self.assertEqual(conn.execute(text('SELECT id FROM posts')).scalar(), 1)
        engine.dispose()

    def test_upgrade_backfills_only_explicit_guides_without_replacing_posts(self):
        path = Path(__file__).resolve().parents[1] / 'alembic/versions/20261109_0009_post_sections.py'
        spec = importlib.util.spec_from_file_location('section_migration', path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        engine = create_engine('sqlite://')
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE posts (id INTEGER PRIMARY KEY, tag VARCHAR(20), content TEXT)'))
            conn.execute(text('CREATE TABLE comments (id INTEGER PRIMARY KEY, post_id INTEGER REFERENCES posts(id))'))
            tags = ['技术分享', '装备评测', '钓点攻略', '海钓', '路亚', '秀出鱼获', '野钓']
            conn.execute(text('INSERT INTO posts (id, tag, content) VALUES (:id, :tag, :content)'),
                         [{'id': i, 'tag': tag, 'content': '原文'} for i, tag in enumerate(tags, 1)])
            conn.execute(text('INSERT INTO comments (id, post_id) VALUES (10, 1)'))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                rows = conn.execute(text('SELECT id, section, content FROM posts ORDER BY id')).all()
                self.assertEqual(rows, [(i, 'guide' if i <= 3 else 'community', '原文') for i in range(1, 8)])
                self.assertEqual(conn.execute(text('SELECT post_id FROM comments')).scalar(), 1)
                self.assertIn('ix_posts_section', {i['name'] for i in inspect(conn).get_indexes('posts')})
                conn.execute(text("UPDATE posts SET section='guide' WHERE id=4"))
                migration.upgrade()
                self.assertEqual(conn.execute(text('SELECT section FROM posts WHERE id=4')).scalar(), 'guide')
                migration.downgrade()
                self.assertEqual(conn.execute(text('SELECT count(*) FROM posts')).scalar(), 7)
                self.assertNotIn('section', {c['name'] for c in inspect(conn).get_columns('posts')})
        engine.dispose()
