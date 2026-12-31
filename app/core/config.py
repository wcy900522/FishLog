from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings
from typing import Optional
import os

class Settings(BaseSettings):
    ROOT_ADMIN_IDS: list[int] = []
    SUPER_ADMIN_IDS: list[int] = []
    SEA_PUBLIC_ENABLED: bool = False
    SEA_CONTACTS_PUBLIC_ENABLED: bool = False
    SEA_ADMIN_ENABLED: bool = False
    SPOT_QUICK_PUBLISH_ENABLED: bool = False
    RUN_STARTUP_MAINTENANCE: bool = True
    DATABASE_URL: str = Field(..., min_length=1, repr=False)
    JWT_SECRET_KEY: str = Field(..., min_length=32, repr=False)
    CONTACT_EMAIL: str = ""
    RESERVED_NICKNAMES: list[str] = []
    ENABLE_API_DOCS: bool = False

    @field_validator("JWT_SECRET_KEY", "DATABASE_URL")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A nonblank environment value is required")
        return value

    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    OPEN_METEO_API_URL: str = "https://api.open-meteo.com/v1"
    WEATHER_HTTP_PROXY: Optional[str] = None
    MARINE_API_URL: str = "https://marine-api.open-meteo.com/v1/marine"
    WORLDTIDES_API_KEY: Optional[str] = os.getenv("WORLDTIDES_API_KEY")
    WORLDTIDES_API_URL: str = "https://www.worldtides.info/api/v3"
    TIANDITU_BROWSER_KEY: str = ""
    TIANDITU_SERVER_KEY: str = ""
    TIANDITU_MAP_REVIEW_NUMBER: str = ""
    TIANDITU_GEO_URL: str = "https://api.tianditu.gov.cn"

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_SECURITY: str = "starttls"

    WECHAT_APP_ID: Optional[str] = os.getenv("WECHAT_APP_ID")
    WECHAT_APP_SECRET: Optional[str] = os.getenv("WECHAT_APP_SECRET")
    WECHAT_REDIRECT_URI: Optional[str] = os.getenv("WECHAT_REDIRECT_URI")

    class Config:
        hide_input_in_errors = True
        env_file = ".env"
        extra = "ignore"

settings = Settings()

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {}
)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)

Base = declarative_base()

async def get_db():
    async with async_session() as session:
        yield session
