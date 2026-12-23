import asyncio
import unittest
from datetime import datetime, timezone, timedelta
from uuid import uuid4
from unittest.mock import patch, AsyncMock
import httpx
from sqlalchemy import select, func
from app.core.config import get_db, settings
from app.core.deps import get_current_user, is_root_admin_user
from app.core.nickname_validator import validate_public_nickname, NicknameValidationError
from app.main import app
from app.models import CatchLog, FishingSpot, Post, PostLike, Comment, CommentLike, User
from app.models.sea import CatchPublication, SeaCatchSubmission
from app.services import ExperienceService, BadgeService
from app.services.record_service import record_weather
from app.api import auth
import test_sea_foundation as base


class FunctionalTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await base.SeaFoundationTest.asyncSetUp(self)
        self.addAsyncCleanup(base.SeaFoundationTest.asyncTearDown,self)
        for dep in (get_db,get_current_user):
            app.dependency_overrides[dep]=self.app.dependency_overrides[dep]
            self.addCleanup(app.dependency_overrides.pop,dep)
        await self.client.aclose()
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test')
        self.actor=self.owner

    async def request(self,method,path,data=None,code=200):
        response=await self.client.request(method,path,json=data)
        self.assertEqual(response.status_code,code,(path,response.text[:350]))
        return response.json()

    async def test_personal_trip_lifecycle(self):
        self.spot.publish_status='pending_review';self.db.commit()
        self.assertEqual(await self.request('GET','/api/spots'),[])
        options=await self.request('GET','/api/spots/record-options')
        self.assertEqual(options[0]['id'],10)
        body=dict(spot_id=10,duration=60,fishing_at='2026-01-03T07:30:00+08:00',quantity=0,
                  weight=2,note='remove me',request_key=str(uuid4()),consent_to_publish=True)
        saved=await self.request('POST','/api/logs',body)
        key=saved['id'];self.assertTrue(saved['fishing_at'].endswith('Z'))
        self.assertIsNone(saved['temperature'])
        self.assertEqual((await self.request('POST','/api/records',body))['id'],key)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(SeaCatchSubmission)),1)
        rows=await self.request('GET','/api/logs?date_from=2026-01-03T00:00:00&date_to=2026-01-03T23:59:59')
        self.assertEqual([row['id'] for row in rows],[key]);self.assertEqual(rows[0]['spot_name'],'湖泊样本')
        edited=await self.request('PUT',f'/api/logs/{key}',dict(weight=None,note=None,quantity=0,photo_urls=[]))
        self.assertIsNone(edited['weight']);self.assertIsNone(edited['note']);self.assertEqual(edited['quantity'],0)
        await self.request('DELETE','/api/spots/10')
        self.assertEqual((await self.request('GET','/api/logs'))[0]['spot_name'],'湖泊样本')
        self.assertEqual((await self.request('GET','/api/spots/mine?archived=true'))[0]['id'],10)
        await self.request('POST','/api/spots/10/restore')
        self.assertEqual(self.db.get(FishingSpot,10).publish_status,'pending_review')
        self.actor=self.admin
        self.assertEqual(await self.request('GET','/api/logs'),[])
        queue=await self.request('GET','/api/admin/review/catches')
        self.assertIn(key,[row['id'] for row in queue['items']])
        doc=await self.request('GET',f'/api/admin/review/catches/{key}')
        await self.request('PUT',f'/api/logs/{key}/publication/review?approved=true&version='+doc['version'])
        self.actor=self.owner
        await self.request('PUT',f'/api/logs/{key}/publication?consent=false')
        self.assertEqual(await self.request('GET','/api/logs/public'),[])

    async def test_freshwater_failure_is_atomic_and_retries_safe(self):
        body=dict(spot_id=10,duration=60,fishing_at='2026-01-02T10:00:00Z',request_key=str(uuid4()))
        before=self.db.scalar(select(func.count()).select_from(CatchLog))
        with patch.object(BadgeService,'unlock_eligible_badges',new=AsyncMock(side_effect=RuntimeError('reward unavailable'))):
            with self.assertRaises(Exception): await self.client.post('/api/logs',json=body)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(CatchLog)),before)
        saved=await self.request('POST','/api/logs',body)
        self.assertEqual((await self.request('POST','/api/logs',body))['id'],saved['id'])

    async def test_likes_persist_without_experience_and_are_idempotent(self):
        self.db.add(Post(id=1,user_id=1,title='test',content='text',tag='野钓',section='community'))
        self.db.add(Comment(id=1,post_id=1,user_id=1,content='comment'));self.db.commit()
        with patch.object(ExperienceService,'_remaining_daily_score',new=AsyncMock(return_value=0)):
            for path in ('/api/forum/posts/1/likes','/api/forum/comments/1/likes'):
                await self.request('POST',path);await self.request('POST',path)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(PostLike)),1)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(CommentLike)),1)

    async def test_password_change_and_reserved_identity(self):
        from app.core.security import SecurityService
        import secrets
        current = "Aa9" + secrets.token_hex(16)
        replacement = "Bb8" + secrets.token_hex(16)
        stored=self.db.get(User,self.owner.id);stored.password_hash=SecurityService.get_password_hash(current);self.db.commit()
        previous=auth.create_user_token(stored)
        data=await self.request('PUT','/api/auth/password',dict(current_password=current,new_password=replacement))
        old=SecurityService.decode_token(previous);new=SecurityService.decode_token(data['access_token'])
        self.assertNotEqual(old['cv'],new['cv'])
        override=app.dependency_overrides.pop(get_current_user)
        try:
            for token,code in ((previous,401),(data['access_token'],200)):
                response=await self.client.get('/api/auth/me',headers={'Authorization':'Bearer '+token})
                self.assertEqual(response.status_code,code,response.text)
        finally:
            app.dependency_overrides[get_current_user]=override
        for name in ('Demo',' Demo用户 ','demo'):
            with self.assertRaises(NicknameValidationError): validate_public_nickname(name)
        with patch.object(settings,'ROOT_ADMIN_IDS',[1]):
            self.owner.nickname='Demo';self.assertFalse(is_root_admin_user(self.owner));self.assertTrue(is_root_admin_user(self.admin))

    async def test_authorized_position_and_moderation_permissions(self):
        await self.request('GET','/api/admin/review/spots',code=403)
        self.actor=self.admin
        source=await self.request('POST','/api/admin/review/spots/10/sources',dict(kind='official',title='source',url='https://example.org/source'))
        for subject in ('position','access'):
            await self.request('POST','/api/admin/review/spots/10/verifications',dict(source_id=source['id'],subject=subject,result='verified',notes='reviewed'))
        await self.request('PUT','/api/admin/review/spots/10/access',dict(fishing_status='confirmed_fishing',reason='reviewed access'))
        await self.request('PUT','/api/admin/review/spots/10/private-position',dict(source_id=source['id'],latitude=38,longitude=121,coordinate_crs='WGS84'))
        await self.request('PUT','/api/admin/review/spots/10/public-position',dict(source_id=source['id'],latitude=38,longitude=121,accuracy='point',expires_at=(datetime.now(timezone.utc)+timedelta(days=5)).isoformat()))
        public=await self.request('GET','/api/spots/10');self.assertTrue(public['direct_navigation'])
        await self.request('DELETE','/api/admin/review/spots/10/public-position')
        public=await self.request('GET','/api/spots/10');self.assertIsNone(public['latitude'])

    async def test_single_spot_review_and_optional_map(self):
        self.spot.publish_status='pending_review'; self.db.commit()
        path='/api/admin/review/spots/10'
        await self.request('GET',path,code=403)
        self.actor=self.admin
        queue=await self.request('GET','/api/admin/review/spots?status=pending')
        self.assertEqual(queue['pending_count'],1)
        detail=await self.request('GET',path)
        await self.request('PUT',path+'/decision',dict(version=detail['version'],action='publish'))
        public=await self.request('GET','/api/spots/10')
        self.assertIsNone(public['latitude'])
        self.assertFalse(public['direct_navigation'])
        await self.request('PUT',path+'/decision',dict(version=detail['version'],action='return',reason='资料需补充'),code=409)
        detail=await self.request('GET',path)
        payload=dict(version=detail['version'],action='publish',map_mode='grant',
                     source=dict(kind='official',title='公开资料',url='https://example.org/source'),
                     position=dict(accuracy='point',latitude=38,longitude=121,
                                   expires_at=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()),
                     fishing_status='confirmed_fishing')
        await self.request('PUT',path+'/decision',payload,code=422)
        unchanged=await self.request('GET',path)
        self.assertEqual(unchanged['version'],detail['version'])
        self.assertEqual(unchanged['sources'],[])
        payload['position']['expires_at']=(datetime.now(timezone.utc)+timedelta(days=90)).isoformat()
        await self.request('PUT',path+'/decision',payload)
        public=await self.request('GET','/api/spots/10')
        self.assertTrue(public['direct_navigation'])
        detail=await self.request('GET',path)
        await self.request('PUT',path+'/decision',dict(version=detail['version'],action='return',reason='补充资料'))
        self.assertEqual(await self.request('GET','/api/spots'),[])
        self.actor=self.owner
        mine=await self.request('GET','/api/spots/mine')
        self.assertEqual(mine[0]['review_return_reason'],'补充资料')
        edited=await self.request('PUT','/api/spots/10',dict(name='湖泊修订',latitude=38,longitude=121,
            coordinate_crs='WGS84',coordinate_source='manual_wgs84',water_type='lake'))
        self.assertEqual(edited['publish_status'],'pending_review')

    async def test_sea_review_requires_identity_and_rights_in_same_submission(self):
        from app.models.sea import SeaSpotProfile
        self.spot.publish_status='pending_review'
        self.db.add(SeaSpotProfile(spot_id=10,role='fishing_spot'))
        self.db.commit()
        self.actor=self.admin
        path='/api/admin/review/spots/10'
        detail=await self.request('GET',path)
        source=dict(kind='official',title='公开资料',url='https://example.org/source')
        payload=dict(version=detail['version'],action='publish',source=source)
        await self.request('PUT',path+'/decision',payload,code=422)
        payload['rights_reviewed']=True
        await self.request('PUT',path+'/decision',payload)
        detail=await self.request('GET',path)
        self.assertEqual(detail['publish_status'],'published')
        self.assertEqual(len(detail['sources']),1)
        self.assertEqual([(v['subject'],v['result']) for v in detail['verifications']],[('identity','verified')])

    async def test_comment_pages_preserve_counts_and_like_state(self):
        self.db.add(Post(id=1,user_id=1,title='test',content='text',tag='野钓',section='community'));self.db.flush()
        self.db.add_all([Comment(id=i,post_id=1,user_id=1,content='comment') for i in range(1,36)])
        self.db.add(PostLike(post_id=1,user_id=2));self.db.add(CommentLike(comment_id=1,user_id=2));self.db.commit()
        from app.core.deps import get_optional_user
        app.dependency_overrides[get_optional_user]=lambda:self.owner
        try:
            first=await self.request('GET','/api/forum/posts/1')
            self.assertEqual(first['comment_count'],35);self.assertEqual(len(first['comments']),30)
            self.assertTrue(first['liked']);self.assertTrue(first['comments'][0]['liked']);self.assertTrue(first['comments_more'])
            last=await self.request('GET','/api/forum/posts/1?comment_offset=30')
            self.assertEqual(len(last['comments']),5);self.assertFalse(last['comments_more'])
        finally:app.dependency_overrides.pop(get_optional_user)

    async def test_admin_user_pagination_and_server_search(self):
        await self.request('GET','/api/admin/users',code=403)
        self.actor=self.admin
        first=await self.request('GET','/api/admin/users?limit=1')
        second=await self.request('GET','/api/admin/users?limit=1&offset=1')
        self.assertEqual(first['total'],2);self.assertEqual(len(first['users']),1)
        self.assertNotEqual(first['users'][0]['id'],second['users'][0]['id'])
        self.assertIn('privilege',first['users'][0])
        selected=await self.request('GET','/api/admin/users?q=作者')
        self.assertEqual(selected['total'],1);self.assertEqual(selected['users'][0]['id'],2)
        await self.request('GET','/api/admin/users?limit=10000',code=422)
