"""Exercise section boundaries against an isolated SQL database and real API routes."""
import importlib.util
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
from app.core.config import Base, get_db
from app.core.deps import get_current_user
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
