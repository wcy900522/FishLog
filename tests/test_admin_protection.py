import unittest
from unittest.mock import patch
from app.core.config import settings
from types import SimpleNamespace

try:
    from fastapi import HTTPException
    from app.api.admin import _assert_can_manage_target, _visible_user_condition
    from app.core.deps import can_view_root_admin_user, is_root_admin_user, is_super_admin_user
except ModuleNotFoundError:
    HTTPException = None
    _assert_can_manage_target = None
    _visible_user_condition = None
    can_view_root_admin_user = None
    is_root_admin_user = None
    is_super_admin_user = None



class AdminProtectionTest(unittest.TestCase):
    def setUp(self):
        for name,value in (("ROOT_ADMIN_IDS",[1]),("SUPER_ADMIN_IDS",[1,2])):
            p=patch.object(settings,name,value);p.start();self.addCleanup(p.stop)
        if is_super_admin_user is None:
            self.skipTest("FastAPI dependencies are not installed in this environment")

    def test_super_admin_by_id(self):
        user = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)

        self.assertTrue(is_super_admin_user(user))
        self.assertFalse(is_root_admin_user(user))
        self.assertTrue(can_view_root_admin_user(user))

    def test_root_admin_by_id(self):
        user = SimpleNamespace(is_admin=True, id=1, nickname="Demo用户", phone=None)

        self.assertTrue(is_root_admin_user(user))
        self.assertTrue(is_super_admin_user(user))

    def test_other_admin_cannot_manage_super_admin(self):
        admin = SimpleNamespace(is_admin=True, id=3, nickname="普通管理员", phone=None)
        target = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)

        with self.assertRaises(HTTPException) as context:
            _assert_can_manage_target(admin, target)

        self.assertEqual(context.exception.status_code, 403)

    def test_super_admin_can_manage_self(self):
        admin = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)

        _assert_can_manage_target(admin, admin)

    def test_super_admin_cannot_manage_root(self):
        admin = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)
        target = SimpleNamespace(is_admin=True, id=1, nickname="Demo用户", phone=None)

        with self.assertRaises(HTTPException) as context:
            _assert_can_manage_target(admin, target)

        self.assertEqual(context.exception.status_code, 403)

    def test_root_can_manage_super_admin(self):
        admin = SimpleNamespace(is_admin=True, id=1, nickname="Demo用户", phone=None)
        target = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)

        _assert_can_manage_target(admin, target)

    def test_only_super_admin_can_view_root_in_user_list(self):
        super_admin = SimpleNamespace(is_admin=True, id=2, nickname="demo", phone=None)
        regular_admin = SimpleNamespace(is_admin=True, id=3, nickname="普通管理员", phone=None)

        self.assertIsNone(_visible_user_condition(super_admin))
        self.assertIsNotNone(_visible_user_condition(regular_admin))


if __name__ == "__main__":
    unittest.main()
