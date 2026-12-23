from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sea import public_enabled
from app.core.config import get_db
from app.models import CatchLog
from app.services import sea_discovery as sea


def view_state(offset: int = Query(0, ge=0), lat: float | None = Query(None, ge=-90, le=90),
               lng: float | None = Query(None, ge=-180, le=180), z: int | None = Query(None, ge=1, le=18)):
    return dict(offset=offset or None, lat=lat, lng=lng, z=z)


def pages(templates):
    templates.env.filters.update(sea_type=sea.TYPES.get, sea_method=sea.METHODS.get)
    router = APIRouter(prefix="/sea", dependencies=[Depends(public_enabled)], include_in_schema=False)

    def render(request, page, f, state, **data):
        return templates.TemplateResponse("sea_" + page + ".html", dict(
            request=request, page=page, zip_months=[(i,f"{i} 月") for i in range(1,13)], f=f, state=state, methods=sea.METHODS, types=sea.TYPES,
            statuses=sea.STATUS, roles=sea.ROLES, **data))

    @router.get("")
    async def home(request: Request, session: AsyncSession = Depends(get_db)):
        data = await sea.directory(session)
        data.update(await sea.home_data(session))
        return render(request, "home", sea.Filters(), {}, **data)

    @router.get("/spots")
    async def listing(request: Request, f: sea.Filters = Depends(sea.filters), state: dict = Depends(view_state),
                      session: AsyncSession = Depends(get_db)):
        items, more = await sea.cards(session, f, offset=state["offset"] or 0)
        return render(request, "list", f, state, items=items, more=more, **await sea.directory(session))

    @router.get("/map")
    async def map_page(request: Request, f: sea.Filters = Depends(sea.filters), state: dict = Depends(view_state),
                       session: AsyncSession = Depends(get_db)):
        if f.term:
            await sea.classified_matches(session, f)
        return render(request, "map", f, state, needs_map=True, **await sea.directory(session))

    @router.get("/spots/{spot_id}")
    async def detail(spot_id: int, request: Request, f: sea.Filters = Depends(sea.filters),
                     origin: Literal["list","map","home"] = "list", state: dict = Depends(view_state),
                     session: AsyncSession = Depends(get_db)):
        items, _ = await sea.cards(session, sea.Filters(), limit=1, spot_id=spot_id)
        if not items:
            raise HTTPException(404,"地点未公开")
        catches = await sea.catch_summaries(session, sea.catch_query().where(CatchLog.spot_id == spot_id)
                                 .order_by(CatchLog.fishing_at.desc(),CatchLog.id.desc()).limit(10))
        back = {"map":"/sea/map", "list":"/sea/spots", "home":"/sea"}[origin]
        return render(request,"detail",f,state,spot=items[0],needs_map=bool(items[0]["location_accuracy"]),
                      catches=catches,back=f.url(back,**state),origin=origin)

    return router
