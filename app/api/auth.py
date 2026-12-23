from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta
from urllib.parse import urlencode
import json
import logging
import secrets
import httpx
from app.core.config import get_db, settings
from app.core.deps import get_current_user
from app.core.security import SecurityService
from app.core.request_limits import login_limit, registration_request_limit
from app.schemas import UserRegister, UserLogin, UserResponse, Token, EMAIL_PATTERN
from app.repositories import UserRepository
from app.models import User
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from app.services import email_codes
from app.core.nickname_validator import NicknameValidationError, NicknameValidator, validate_public_nickname

router = APIRouter(prefix="/api/auth", tags=["auth"])

WECHAT_AUTH_URL = "https://open.weixin.qq.com/connect/qrconnect"
WECHAT_TOKEN_URL = "https://api.weixin.qq.com/sns/oauth2/access_token"
WECHAT_USERINFO_URL = "https://api.weixin.qq.com/sns/userinfo"
# Perform comparable password work for unknown accounts without using an account credential.
_DUMMY_LOGIN_HASH = SecurityService.get_password_hash(secrets.token_urlsafe(24))
_CODE_MESSAGE = {'message': '如邮箱可用于注册，验证码将发送至邮箱，10 分钟内有效。'}


class OAuthAccessLogFilter(logging.Filter):
    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
            path = args[2].split('?', 1)[0]
            if path.rstrip('/') == '/api/auth/wechat/callback':
                record.args = (*args[:2], path, *args[3:])
        return True


logging.getLogger('uvicorn.access').addFilter(OAuthAccessLogFilter())


def create_user_token(user: User) -> str:
    subject = user.email or user.phone or f"wechat:{user.wechat_openid}"
    return SecurityService.create_access_token(
        data={"sub": subject, "uid": user.id, "cv": SecurityService.credential_version(user.password_hash)},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )


def is_wechat_enabled() -> bool:
    return bool(settings.WECHAT_APP_ID and settings.WECHAT_APP_SECRET)


def get_valid_wechat_nickname(raw_nickname: str | None, fallback: str = "微信用户") -> str | None:
    nickname = raw_nickname or fallback
    try:
        validate_public_nickname(nickname)
        return nickname
    except NicknameValidationError:
        return None


class CodeRequest(BaseModel):
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)


@router.post('/register/code')
async def send_registration_code(body: CodeRequest, session: AsyncSession = Depends(get_db)):
    email = body.email.strip().casefold()
    if not email_codes.configured():
        raise HTTPException(503, '邮箱验证码服务尚未配置，请联系站点管理员。')
    registration_request_limit(email)
    if await UserRepository.get_user_by_email(session, email):
        return _CODE_MESSAGE
    try:
        await email_codes.send_code(session, email)
    except HTTPException as exc:
        # A prior delivery in another worker or before restart must not reveal membership.
        if exc.status_code != 429:
            raise
    return _CODE_MESSAGE


@router.post("/register", response_model=UserResponse)
async def register(user_data: UserRegister, session: AsyncSession = Depends(get_db)):
    validate_public_nickname(user_data.nickname)
    await email_codes.consume_code(session, user_data.email, user_data.verification_code)
    if await UserRepository.get_user_by_email(session, user_data.email):
        await session.rollback()
        raise HTTPException(409, '无法完成注册，请重新获取验证码或登录')
    try:
        return await UserRepository.create_user(session, user_data)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, '无法完成注册，请重新获取验证码或登录') from None


@router.post("/login", response_model=Token)
async def login(user_data: UserLogin, session: AsyncSession = Depends(get_db), request: Request = None):
    login_limit(request, user_data.email or user_data.phone)
    user = (await UserRepository.get_user_by_email(session, user_data.email) if user_data.email
            else await UserRepository.get_user_by_phone(session, user_data.phone))
    verified = SecurityService.verify_password(user_data.password, user.password_hash if user else _DUMMY_LOGIN_HASH)
    if not user or not verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if user.is_disabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="该账号已被禁用，请等待管理员审核")
    access_token = create_user_token(user)
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/me", response_model=UserResponse)
async def get_me(user = Depends(get_current_user)):
    return user


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator('new_password')
    @classmethod
    def strong_password(cls, value):
        return UserRegister.validate_password_complexity(value)


@router.put('/password', response_model=Token)
async def change_password(body: PasswordChange, user=Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    user = await session.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    if not SecurityService.verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, '当前密码不正确')
    if body.current_password == body.new_password:
        raise HTTPException(422, '新密码不能与当前密码相同')
    user.password_hash = SecurityService.get_password_hash(body.new_password)
    await session.commit()
    return {'access_token': create_user_token(user), 'token_type': 'bearer'}


@router.get("/wechat/status")
async def wechat_status():
    return {"enabled": is_wechat_enabled()}


@router.get("/wechat/login")
async def wechat_login(request: Request):
    if not is_wechat_enabled():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="WeChat login is not configured")

    state = secrets.token_urlsafe(24)
    redirect_uri = settings.WECHAT_REDIRECT_URI or str(request.url_for("wechat_callback"))
    params = {
        "appid": settings.WECHAT_APP_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "snsapi_login",
        "state": state,
    }
    response = RedirectResponse(f"{WECHAT_AUTH_URL}?{urlencode(params)}#wechat_redirect")
    response.set_cookie("wechat_oauth_state", state, max_age=600, httponly=True, secure=request.url.scheme == "https", samesite="lax")
    return response


@router.get("/wechat/callback", name="wechat_callback")
async def wechat_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_db),
):
    if error:
        return RedirectResponse("/login?wechat_error=authorization_failed")
    if not code or not state:
        return RedirectResponse("/login?wechat_error=missing_code")
    if state != request.cookies.get("wechat_oauth_state"):
        return RedirectResponse("/login?wechat_error=invalid_state")
    if not is_wechat_enabled():
        return RedirectResponse("/login?wechat_error=not_configured")

    async with httpx.AsyncClient(timeout=10.0) as client:
        token_response = await client.get(WECHAT_TOKEN_URL, params={
            "appid": settings.WECHAT_APP_ID,
            "secret": settings.WECHAT_APP_SECRET,
            "code": code,
            "grant_type": "authorization_code",
        })
        token_data = token_response.json()
        if token_data.get("errcode"):
            return RedirectResponse(f"/login?wechat_error={token_data.get('errcode')}")

        openid = token_data.get("openid")
        access_token = token_data.get("access_token")
        if not openid or not access_token:
            return RedirectResponse("/login?wechat_error=invalid_token")

        userinfo_response = await client.get(WECHAT_USERINFO_URL, params={
            "access_token": access_token,
            "openid": openid,
            "lang": "zh_CN",
        })
        userinfo = userinfo_response.json()
        if userinfo.get("errcode"):
            return RedirectResponse(f"/login?wechat_error={userinfo.get('errcode')}")

    user = await UserRepository.get_user_by_wechat_openid(session, openid)
    nickname = get_valid_wechat_nickname(userinfo.get("nickname"))
    if not user:
        user = User(
            nickname=nickname or "微信用户",
            avatar=userinfo.get("headimgurl"),
            phone=None,
            password_hash=SecurityService.get_password_hash(secrets.token_urlsafe(32)),
            wechat_openid=openid,
            wechat_unionid=userinfo.get("unionid") or token_data.get("unionid"),
        )
        session.add(user)
    else:
        from app.core.deps import is_super_admin_user
        if nickname and not is_super_admin_user(user):
            user.nickname = nickname
        user.avatar = userinfo.get("headimgurl") or user.avatar
        user.wechat_unionid = user.wechat_unionid or userinfo.get("unionid") or token_data.get("unionid")

    if user.is_disabled:
        return RedirectResponse("/login?wechat_error=account_disabled")
    await session.commit()
    await session.refresh(user)

    access_token = create_user_token(user)
    html = f"""
    <!doctype html>
    <html lang="zh-CN">
    <head><meta charset="utf-8"><title>微信登录成功</title></head>
    <body>
        <script>
            localStorage.setItem('token', {json.dumps(access_token)});
            const back=sessionStorage.getItem('anglr.return')||'/';
            sessionStorage.removeItem('anglr.return');
            const target=new URL(back,location.origin);
            window.location.replace(target.origin===location.origin?target.pathname+target.search+target.hash:'/');
        </script>
    </body>
    </html>
    """
    response = HTMLResponse(html, headers={"Cache-Control": "private, no-store"})
    response.delete_cookie("wechat_oauth_state")
    return response
