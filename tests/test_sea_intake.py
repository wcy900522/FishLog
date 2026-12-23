import csv
import io
import json
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from openpyxl import Workbook
from app.api import sea_intake, sea, spot_catalog
from app.core.config import get_db, settings, Base
from app.core.deps import get_current_user
from app.models import FishingSpot, User, SpotImportBatch, CatchLog
from app.models import sea as db
from app.services import sea_sheet
from app.services.spot_catalog import parse_file, validate_rows
from test_sea_foundation import Adapter

DATA = Path("docs/product/fishing-spots/data")
BASE = "/api/admin/sea/"
COLUMNS = ["名称", "省份", "城市", "地点角色", "数据来源", "来源链接", "来源类别"]
ROW = ["测试海岛", "辽宁省", "大连市", "海岛", "测试依据", "https://example.org/test", "official"]


def csv_bytes(rows):
    out = io.StringIO(newline="")
    csv.writer(out).writerows(rows)
    return out.getvalue().encode()


class IntakeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite://")
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            Base.metadata.create_all(conn)
        self.db = Session(self.engine, expire_on_commit=False)
        self.db.add_all([User(id=1, nickname="审核", password_hash="x", is_admin=True),
                        User(id=2, nickname="普通", password_hash="x")])
        self.db.commit()
        self.actor = 1
        self.app = FastAPI()
        for router in (sea_intake.router, sea.router, sea.public_router, spot_catalog.router):
            self.app.include_router(router)

        async def database():
            adapter = Adapter(self.db)
            adapter.get_bind = self.db.get_bind
            adapter.bind = self.engine
            try:
                yield adapter
            finally:
                self.db.rollback()
                self.db.expunge_all()

        async def actor(): return self.db.get(User, self.actor)
        self.app.dependency_overrides = {get_db: database, get_current_user: actor}
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")
        for name in ("SEA_ADMIN_ENABLED", "SEA_PUBLIC_ENABLED"):
            ctx = patch.object(settings, name, True)
            ctx.start()
            self.addCleanup(ctx.stop)

    async def asyncTearDown(self):
        await self.client.aclose()
        self.db.close()
        self.engine.dispose()

    async def check(self, method, path, data=None, code=200):
        response = await self.client.request(method, path, json=data)
        self.assertEqual(response.status_code, code, response.text[:1000])
        return response.json()

    async def upload(self, rows=None, mapping=None, name="候选.csv", raw=None, code=200):
        content = raw if raw is not None else csv_bytes(rows or [COLUMNS, ROW])
        response = await self.client.post(BASE+"imports/preview", files={"file": (name, content)},
                                          data={"mapping": json.dumps(mapping)} if mapping else {})
        self.assertEqual(response.status_code, code, response.text[:1000])
        return response.json()

    async def apply(self, b, code=200):
        return await self.check("POST", BASE+"imports/"+b["id"]+"/apply", {"preview_hash": b["preview_hash"]}, code)

    async def test_first_batches_and_legacy_formats(self):
        path = DATA/"bohai-fishing-spots-candidates.csv"
        source = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
        all_rows = await self.upload(raw=path.read_bytes())
        self.assertEqual((all_rows["ready"], all_rows["invalid"]), (118, 0))
        self.assertEqual(sum(r["accuracy"] == "area_reference" for r in all_rows["rows"]), 3)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(FishingSpot)), 0)
        group_names = {"天津市", "唐山市", "沧州市", "秦皇岛市", "葫芦岛市"}
        for entries in ([r for r in source if r["district"] == "长海县"],
                        [r for r in source if r["sea_area"] == "bohai" and r["city"] in group_names]):
            content = csv_bytes([list(source[0]), *[list(row.values()) for row in entries]])
            b = await self.upload(raw=content)
            self.assertEqual((await self.apply(b))["applied"], len(entries))
            self.assertEqual((await self.apply(b))["status"], "applied")
            self.assertEqual(await self.check("GET", "/api/sea/spots"), [])
            rolled = await self.check("POST", BASE+"imports/"+b["id"]+"/rollback?dry_run=false")
            self.assertEqual(rolled["count"], len(entries))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(db.PublicPosition)), 0)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(
            FishingSpot).where(FishingSpot.latitude.is_not(None))), 0)
        for filename in ["bohai-fishing-spots.json", "bohai-fishing-spots.geojson", path.name]:
            rows = parse_file((DATA/filename).read_bytes(), filename)
            valid, errors = validate_rows(rows)
            self.assertEqual((len(valid), errors), (118, []))

    async def test_mapping_xlsx_invalid_export_and_guard(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["地名", *COLUMNS[1:]])
        ws.append(ROW)
        out = io.BytesIO()
        wb.save(out)
        mapping = sea_sheet.suggested(["地名", *COLUMNS[1:]])
        mapping["地名"] = "name"
        b = await self.upload(raw=out.getvalue(), mapping=mapping, name="样本.xlsx")
        self.assertEqual(b["ready"], 1)
        ws["A205"] = "超限"
        out = io.BytesIO()
        wb.save(out)
        await self.upload(raw=out.getvalue(), mapping=mapping, name="超限.xlsx", code=422)
        rejected = await self.upload([COLUMNS+["纬度"], ROW+["39"], ["@错误", *ROW[1:], "38"]])
        self.assertEqual(rejected["invalid"], 2)
        await self.apply(rejected, 409)
        result = await self.client.get(BASE+"imports/"+rejected["id"]+"/errors.csv")
        self.assertIn("'@错误", result.content.decode("utf-8-sig"))
        self.actor = 2
        self.assertEqual((await self.client.get(BASE+"imports/"+b["id"])).status_code, 403)
        self.assertEqual((await self.client.get(BASE+"imports/"+rejected["id"]+"/errors.csv")).status_code, 403)
        self.app.dependency_overrides.pop(get_current_user)
        self.assertEqual((await self.client.get(BASE+"imports")).status_code, 401)

    async def test_conflict_duplicate_expiry_and_rollback(self):
        b = await self.upload()
        saved = self.db.get(SpotImportBatch, b["id"])
        saved.summary = {**saved.summary, "expires": (datetime.utcnow()-timedelta(seconds=1)).isoformat()}
        self.db.commit()
        await self.apply(b, 409)
        b = await self.upload()
        self.db.add(FishingSpot(name=ROW[0], province=ROW[1], city=ROW[2], water_type="lake"))
        self.db.commit()
        await self.apply(b, 409)
        duplicate = await self.upload([COLUMNS, ROW, ROW])
        self.assertEqual(duplicate["invalid"], 2)
        good = await self.upload([COLUMNS, ["另一岛", *ROW[1:]]])
        await self.apply(good)
        spot = self.db.scalar(select(FishingSpot).where(FishingSpot.name == "另一岛"))
        self.db.add(CatchLog(user_id=2, spot_id=spot.id, fishing_at=datetime.utcnow(), duration=30))
        self.db.commit()
        original_id = spot.id
        path = BASE+"imports/"+good["id"]+"/rollback"
        self.assertEqual((await self.check("POST", path))["conflicts"], [original_id])
        await self.check("POST", path+"?dry_run=false", code=409)
        await self.check("POST", "/api/spot-catalog/batches/"+good["id"]+"/rollback?dry_run=false", code=409)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(CatchLog)), 1)

    async def test_review_edit_and_close(self):
        b = await self.upload()
        await self.apply(b)
        item = (await self.check("GET", BASE+"spots"))[0]
        path = BASE+"spots/"+str(item["id"])
        d = await self.check("GET", path+"/dossier")

        def decision(d, status): return {"status": status,
                                         "version": d["version"], "reason": "资料复核", "rights_reviewed": True}
        await self.check("POST", path+"/decision", decision(d, "verified"), 422)
        await self.check("POST", path+"/verifications", {"source_id": d["sources"][0]["id"], "subject": "identity", "result": "verified", "notes": "已核对资料"})
        await self.check("POST", path+"/decision", decision(d, "verified"), 409)
        d = await self.check("GET", path+"/dossier")
        d = await self.check("POST", path+"/decision", decision(d, "verified"))
        d = await self.check("POST", path+"/decision", decision(d, "published"))
        self.assertEqual(len(await self.check("GET", "/api/sea/spots")), 1)
        await self.check("POST", path+"/decision", decision(d, "archived"))
        self.assertEqual(await self.check("GET", "/api/sea/spots"), [])
