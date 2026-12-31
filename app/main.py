from fastapi import FastAPI, Request
from app.api import classification, post_reports
from app.core.fishing_taxonomy import CHANNELS
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse
from app.api import review, sea_catches, sea_fleet, sea_pages, sea_intake, sea, spot_media, spot_catalog, admin, auth, baits, dashboard, equipment, species, spots, logs, records, forum, users, weather
from app.core.config import Base, async_session, engine, settings
from app.core.post_sections import GUIDE_TAGS, COMMUNITY_TAGS
from app.core.spot_water import WATER_TYPE_LABELS
from app.core.security import SecurityService
from app.core.request_limits import RequestLimitsMiddleware
from app.models import Post, User
from app.core.nickname_validator import (
    NICKNAME_INVALID_MESSAGE,
    NicknameValidationError,
    NicknameValidator,
)
from app.services import BadgeService, LevelService, post_images
from pathlib import Path
from sqlalchemy import inspect, select, text, update
import json

app = FastAPI(
    title="渔迹录 - 钓鱼记录工具",
    description="专业的钓鱼数据记录和管理平台",
    version="1.0.0",
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLimitsMiddleware)

app.include_router(review.router)
app.include_router(post_reports.router)
app.include_router(auth.router)
app.include_router(species.router)
app.include_router(baits.router)
app.include_router(equipment.router)
app.include_router(dashboard.router)
app.include_router(spot_media.router)
app.include_router(sea_intake.router)
app.include_router(sea.router)
app.include_router(sea.public_router)
app.include_router(sea_fleet.admin)
app.include_router(sea_fleet.public)
app.include_router(sea_catches.public)
app.include_router(sea_catches.admin)
app.include_router(spots.router)
app.include_router(spot_catalog.router)
app.include_router(logs.router)
app.include_router(records.router)
app.include_router(forum.router)
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(weather.router)


@app.exception_handler(NicknameValidationError)
async def nickname_validation_exception_handler(request: Request, exc: NicknameValidationError):
    return JSONResponse(
        status_code=400,
        content={"code": 400, "message": NICKNAME_INVALID_MESSAGE},
    )

@app.middleware("http")
async def resource_cache_policy(request, call_next):
    response = await call_next(request)
    if request.headers.get("authorization") or request.scope["path"].startswith(("/sea", "/media/", "/api/spots", "/api/spot-catalog", "/api/sea", "/api/logs", "/api/records", "/api/admin/", "/api/forum", "/api/classifications", "/api/auth/", "/api/users/", "/api/dashboard/", "/api/equipment")):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers.add_vary_header("Authorization")
    return response


templates_dir = Path(__file__).parent / "templates"
class SiteStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        if Path(path).parts[:1] == ("uploads",) and any(part.startswith(".") for part in Path(path).parts):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        if Path(path).parts[:2] in {("uploads", "logs"), ("uploads", "spots")}:
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        if Path(path).parts[:2] == ('uploads', 'forum'):
            async with async_session() as session:
                if await post_images.hidden_post_image(session, '/static/' + path):
                    return JSONResponse(status_code=404, content={'detail': 'Not found'})
            response = await super().get_response(path, scope)
            response.headers['Cache-Control'] = 'private, no-cache'
            return response
        return await super().get_response(path, scope)


app.mount("/static", SiteStaticFiles(directory=Path(__file__).parent / "static"), name="static")
templates = Jinja2Templates(directory=str(templates_dir))
app.include_router(classification.router)
templates.env.globals["spot_quick_publish_enabled"] = lambda: settings.SPOT_QUICK_PUBLISH_ENABLED
templates.env.globals["contact_email"] = settings.CONTACT_EMAIL
templates.env.globals["fishing_channels"] = CHANNELS
app.include_router(sea_pages.pages(templates))
app.include_router(sea_fleet.pages(templates))
app.include_router(sea_catches.pages(templates))
templates.env.globals.update(catch_methods=sea_catches.sea_discovery.METHODS,catch_tides=sea_catches.catches.TIDES)
templates.env.filters["fishing_date"]=sea_catches.catches.local_date
templates.env.globals.update(sea_public_enabled=lambda: sea.settings.SEA_PUBLIC_ENABLED, guide_tags=sorted(GUIDE_TAGS), community_tags=sorted(COMMUNITY_TAGS))
templates.env.globals["spot_water_types"] = WATER_TYPE_LABELS


def _users_table_columns(sync_connection) -> set[str]:
    inspector = inspect(sync_connection)
    if "users" not in inspector.get_table_names():
        return set()

    return {column["name"] for column in inspector.get_columns("users")}


def _table_columns(sync_connection, table_name: str) -> set[str]:
    inspector = inspect(sync_connection)
    if table_name not in inspector.get_table_names():
        return set()

    return {column["name"] for column in inspector.get_columns(table_name)}


async def _sanitize_existing_user_nicknames() -> None:
    async with async_session() as session:
        result = await session.execute(select(User))
        updated_count = 0
        for user in result.scalars():
            if NicknameValidator.is_valid(user.nickname):
                continue
            user.nickname = NicknameValidator.fallback_nickname(user.id)
            updated_count += 1

        if updated_count:
            await session.commit()


async def _sync_existing_user_levels() -> None:
    async with async_session() as session:
        result = await session.execute(select(User))
        changed = False
        for user in result.scalars():
            before = (user.level, user.title)
            LevelService.apply_level_to_user(user)
            if (user.level, user.title) != before:
                changed = True

        if changed:
            await session.commit()


async def _sync_protected_admin_accounts() -> None:
    # Roles are configured by stable existing IDs. Startup never creates or promotes accounts.
    return


@app.on_event("startup")
async def startup():
    NicknameValidator.load()
    # Production releases must not rewrite users/posts or run implicit DDL.
    if not settings.RUN_STARTUP_MAINTENANCE:
        return

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        user_columns = await connection.run_sync(_users_table_columns)
        if "is_admin" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE")
            )
        if "is_disabled" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN is_disabled BOOLEAN NOT NULL DEFAULT FALSE")
            )
        if "can_post" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN can_post BOOLEAN NOT NULL DEFAULT TRUE")
            )
        if "xp" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN xp INTEGER NOT NULL DEFAULT 0")
            )
        if "level" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN level INTEGER NOT NULL DEFAULT 1")
            )
        if "title" not in user_columns:
            await connection.execute(
                text("ALTER TABLE users ADD COLUMN title VARCHAR(50) NOT NULL DEFAULT '初学钓手'")
            )
        post_columns = await connection.run_sync(_table_columns, "posts")
        if "pinned_at" not in post_columns:
            await connection.execute(text("ALTER TABLE posts ADD COLUMN pinned_at TIMESTAMP"))
        if "is_featured" not in post_columns:
            await connection.execute(
                text("ALTER TABLE posts ADD COLUMN is_featured BOOLEAN NOT NULL DEFAULT FALSE")
            )

    await _sanitize_existing_user_nicknames()
    await _sync_existing_user_levels()
    await _sync_protected_admin_accounts()

    async with async_session() as session:
        await BadgeService.seed_badges(session)

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/logs", response_class=HTMLResponse)
async def logs_page(request: Request):
    return templates.TemplateResponse("logs.html", {"request": request})

@app.get("/records", response_class=HTMLResponse)
async def records_page(request: Request):
    return templates.TemplateResponse(
        "logs.html",
        {
            "request": request,
            "api_url": "/api/records",
            "create_url": "/logs/create",
            "edit_base_url": "/logs",
        },
    )

@app.get("/logs/create", response_class=HTMLResponse)
async def create_log_page(request: Request):
    return templates.TemplateResponse("create_log.html", {"request": request})

@app.get("/spots/{spot_id}", response_class=HTMLResponse)
async def spot_detail_page(request: Request, spot_id: int):
    return templates.TemplateResponse("spot_detail.html", {"request": request, "spot_id": spot_id})

@app.get("/logs/{log_id}/edit", response_class=HTMLResponse)
async def edit_log_page(request: Request, log_id: int):
    return templates.TemplateResponse("edit_log.html", {"request": request, "log_id": log_id})

@app.get("/about", response_class=HTMLResponse)
async def about_page(request: Request):
    return templates.TemplateResponse("about.html", {"request": request})

@app.get("/forum", response_class=HTMLResponse)
async def forum_page(request: Request):
    if request.query_params.get("tag") in GUIDE_TAGS:
        return RedirectResponse("/guides?" + request.url.query, status_code=307)
    return templates.TemplateResponse("forum.html", {"request": request, "is_guide": False})

@app.get("/level", response_class=HTMLResponse)
async def level_page(request: Request):
    return templates.TemplateResponse("level.html", {"request": request})

@app.get("/leaderboards", response_class=HTMLResponse)
async def leaderboards_page(request: Request):
    return templates.TemplateResponse("leaderboards.html", {"request": request})

@app.get("/profile", response_class=HTMLResponse)
async def profile_page(request: Request):
    return templates.TemplateResponse("profile.html", {"request": request})

@app.get("/forum/create", response_class=HTMLResponse)
async def create_post_page(request: Request):
    if request.query_params.get("section") == "guide":
        return RedirectResponse("/guides/create?" + request.url.query, status_code=307)
    return templates.TemplateResponse("create_post.html", {"request": request, "is_guide": False})


@app.get("/guides/create", response_class=HTMLResponse)
async def create_guide_page(request: Request):
    return templates.TemplateResponse("create_post.html", {"request": request, "is_guide": True})


@app.get("/publish", response_class=HTMLResponse)
async def publish_page(request: Request):
    return templates.TemplateResponse("publish.html", {"request": request})

@app.get("/forum/posts/{post_id}", response_class=HTMLResponse)
async def post_detail_page(request: Request, post_id: int):
    return templates.TemplateResponse("post_detail.html", {"request": request, "post_id": post_id})

@app.get("/admin/classifications", response_class=HTMLResponse, include_in_schema=False)
async def classification_admin(request: Request):
    return templates.TemplateResponse("admin_classification.html", {"request": request},
                                      headers={"Cache-Control": "private, no-store"})


@app.get("/admin/users", response_class=HTMLResponse)
async def admin_users_page(request: Request):
    return templates.TemplateResponse("admin_users.html", {"request": request})

@app.get("/spots", response_class=HTMLResponse)
async def spots_page(request: Request):
    return templates.TemplateResponse("spots.html", {"request": request})

@app.get("/species", response_class=HTMLResponse)
async def species_page(request: Request):
    return templates.TemplateResponse("species.html", {"request": request})

@app.get("/baits", response_class=HTMLResponse)
async def baits_page(request: Request):
    return templates.TemplateResponse("baits.html", {"request": request})

@app.get("/equipment", response_class=HTMLResponse)
async def equipment_page(request: Request):
    return templates.TemplateResponse("equipment.html", {"request": request})

@app.get("/api/provinces")
async def get_provinces():
    """获取全国省份和城市列表"""
    try:
        with open(Path(__file__).parent / "data" / "provinces.json", 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/marine", response_class=HTMLResponse)
async def marine_page(request: Request):
    return templates.TemplateResponse("marine.html", {"request": request})


@app.get("/techniques", response_class=HTMLResponse)
async def techniques_page(request: Request):
    return RedirectResponse("/guides" + ("?" + request.url.query if request.url.query else ""), status_code=307)


@app.get("/guides", response_class=HTMLResponse)
async def guides_page(request: Request):
    return templates.TemplateResponse("forum.html", {"request": request, "is_guide": True})


@app.get("/admin/spot-catalog", response_class=HTMLResponse)
async def spot_catalog_page(request: Request):
    return templates.TemplateResponse("admin_spot_catalog.html", {"request": request, "sea_admin_enabled": sea.settings.SEA_ADMIN_ENABLED})

@app.get("/admin/sea", response_class=HTMLResponse)
async def sea_admin_page(request: Request):
    sea.enabled()
    return templates.TemplateResponse("admin_sea.html", {"request": request},headers={"Cache-Control":"private, no-store"})


@app.get('/admin/review', include_in_schema=False)
async def review_page(request: Request):
    return templates.TemplateResponse('admin_review.html', {'request': request})


@app.get('/admin/post-reports', response_class=HTMLResponse, include_in_schema=False)
async def post_reports_page(request: Request):
    return templates.TemplateResponse('admin_post_reports.html', {'request': request}, headers={'Cache-Control': 'private, no-store'})


@app.get('/privacy', response_class=HTMLResponse)
async def privacy_page(request: Request):
    return templates.TemplateResponse('compliance.html', {'request': request, 'page': 'privacy', 'title': '隐私政策'})


@app.get('/terms', response_class=HTMLResponse)
async def terms_page(request: Request):
    return templates.TemplateResponse('compliance.html', {'request': request, 'page': 'terms', 'title': '用户协议'})


@app.get('/contact', response_class=HTMLResponse)
async def contact_page(request: Request):
    return templates.TemplateResponse('compliance.html', {'request': request, 'page': 'contact', 'title': '联系与反馈'})
