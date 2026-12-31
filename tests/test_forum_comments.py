"""Thread paging, privacy, and bounded query counts with an isolated database."""
import unittest
from datetime import datetime
from uuid import uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.api.forum import router
from app.core.config import Base, get_db
from app.core.deps import get_current_user, get_optional_user
from app.models import User, Comment, Post
from test_sea_foundation import Adapter


class CommentTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.user = User(nickname='发帖钓友', password_hash='test')
        self.other = User(nickname='回帖钓友', password_hash='test')
        self.db.add_all([self.user, self.other])
        self.db.flush()
        self.db.add_all([Post(id=i, title='海钓', content='海边', user_id=1, is_hidden=i == 3)
                         for i in (1, 2, 3)])
        self.db.commit()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: Adapter(self.db)
        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_optional_user] = lambda: self.user
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')
        self.addAsyncCleanup(self.client.aclose)
        self.path = '/api/forum/posts/1/comments'
        self.sql = []
        event.listen(engine, 'before_cursor_execute', lambda *args: self.sql.append(args[2]))

    async def test_threads_are_batched_and_sorted_across_pages(self):
        when = datetime(2026, 12, 1)
        for i in range(1, 42):
            self.db.add(Comment(id=i, post_id=1, user_id=2, content='问题', created_at=when))
            for j in range(5):
                self.db.add(Comment(id=100*i+j, post_id=1, user_id=1, content='回复',
                                    created_at=when, root_id=i, parent_id=i))
        self.db.commit()
        self.sql.clear()
        page = (await self.client.get(self.path, params={'sort':'latest'})).json()
        self.assertLessEqual(len(self.sql), 6)
        self.assertEqual(page['comment_count'], 246)
        self.assertEqual([c['id'] for c in page['comments']], list(range(41, 11, -1)))
        self.assertTrue(all(c['reply_count'] == 5 and len(c['replies']) == 3 for c in page['comments']))
        second = (await self.client.get(self.path, params={'sort':'latest', 'after':12})).json()
        self.assertEqual([c['id'] for c in second['comments']], list(range(11, 0, -1)))
        self.assertFalse(second['comments_more'])
        focused = (await self.client.get(self.path, params={'focus':4104})).json()
        self.assertEqual(focused['offset'], 30)
        self.assertEqual(focused['comments'][-1]['replies'][-1]['id'], 4104)
        self.assertEqual(self.db.get(Post, 1).view_count, 0)

    async def test_write_retry_and_reply_identity(self):
        request = dict(content='第一条', request_key=str(uuid4()))
        root = (await self.client.post(self.path, json=request)).json()
        xp = self.user.xp
        again = (await self.client.post(self.path, json=request)).json()
        self.assertEqual((root['id'], self.user.xp, again['comment_count']), (again['id'], xp, 1))
        self.user, self.other = self.other, self.user
        reply = (await self.client.post(self.path, json=dict(
            content='回复', parent_id=root['id'], root_id=999, reply_to_user_id=999))).json()
        self.assertEqual(reply['reply_to_user_id'], self.other.id)
        child = (await self.client.post(self.path, json=dict(content='再回复', parent_id=reply['id']))).json()
        self.assertEqual((child['parent_id'], child['root_id'], child['reply_to_user_id']),
                         (reply['id'], root['id'], self.user.id))
        self.assertEqual(child['thread_count'], 2)

    async def test_reject_wrong_post_and_hidden_or_missing_targets(self):
        self.db.add(Comment(id=99, post_id=2, user_id=2, content='其他帖子'))
        self.db.commit()
        for key in (99, 100):
            result = await self.client.post(self.path, json={'content':'回复', 'parent_id':key})
            self.assertEqual(result.status_code, 409)
        self.assertEqual((await self.client.get('/api/forum/posts/3/comments')).status_code, 404)
        self.assertEqual((await self.client.post(self.path, json={'content':'  '})).status_code, 422)
        self.assertEqual((await self.client.get(self.path)).json()['comment_count'], 0)
