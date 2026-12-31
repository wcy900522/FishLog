from app.schemas.taxonomy import TaxonomySelection
from pydantic import BaseModel, Field, field_validator, field_serializer, computed_field, model_validator
from datetime import datetime
from typing import Literal, Optional, List
from app.core.spot_water import WaterType

COMMON_WEAK_PASSWORDS = {
    "123456",
    "12345678",
    "123456789",
    "11111111",
    "00000000",
    "password",
    "password123",
    "admin123",
    "qwerty123",
}


def is_sequential_password(password: str) -> bool:
    lowered = password.lower()
    sequences = ("0123456789", "9876543210", "abcdefghijklmnopqrstuvwxyz", "zyxwvutsrqponmlkjihgfedcba")
    return any(lowered in sequence for sequence in sequences)

PostTag = Literal["钓友交流", "传统钓", "海钓", "路亚", "台钓", "黑坑", "野钓", "技术分享", "装备评测", "钓点攻略", "秀出鱼获", "鱼种知识", "海况解读", "出钓日记", "求助问答", "约钓交流"]
BaitType = Literal["植物饵", "商品饵", "软饵", "硬饵", "活饵"]
EquipmentType = Literal["鱼竿", "鱼轮", "鱼线", "鱼钩", "路亚饵", "其他"]

# User Schemas
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserRegister(BaseModel):
    nickname: str = Field(min_length=1, max_length=50)
    email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    verification_code: str = Field(pattern=r"^\d{6}$")
    agreement_accepted: Literal[True]
    password: str = Field(min_length=8, max_length=128)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        return value.strip().casefold()

    @field_validator("password")
    @classmethod
    def validate_password_complexity(cls, password: str) -> str:
        if len(password.encode('utf-8')) > 72:
            raise ValueError('密码的 UTF-8 编码不能超过 72 字节')
        lowered = password.lower()
        if lowered in COMMON_WEAK_PASSWORDS:
            raise ValueError("密码过于简单，请使用至少8位且包含字母和数字的密码")
        if password.isdigit() or password.isalpha():
            raise ValueError("密码必须同时包含字母和数字")
        if not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
            raise ValueError("密码必须同时包含字母和数字")
        if len(set(password)) == 1 or is_sequential_password(password):
            raise ValueError("密码不能使用连续或重复字符")
        return password

class UserLogin(BaseModel):
    phone: Optional[str] = Field(default=None, pattern=r"^1[3-9]\d{9}$")
    email: Optional[str] = Field(default=None, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode='after')
    def one_identifier(self):
        if bool(self.phone) == bool(self.email):
            raise ValueError('请输入邮箱或原有手机号')
        if self.email:
            self.email = self.email.strip().casefold()
        return self


class UserProfileUpdate(BaseModel):
    nickname: str = Field(min_length=1, max_length=50)

    @field_validator("nickname")
    @classmethod
    def trim_nickname(cls, nickname: str) -> str:
        return nickname.strip()


class UserResponse(BaseModel):
    id: int
    nickname: str
    avatar: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    wechat_openid: Optional[str] = None
    wechat_unionid: Optional[str] = None
    is_admin: bool = False
    is_disabled: bool = False
    can_post: bool = True
    xp: int = 0
    level: int = 1
    title: str = "初学钓手"
    created_at: datetime

    class Config:
        from_attributes = True

    @computed_field
    @property
    def privilege(self) -> str:
        from app.core.config import settings
        return 'root' if self.is_admin and self.id in settings.ROOT_ADMIN_IDS else 'super' if self.is_admin and self.id in settings.SUPER_ADMIN_IDS else 'admin' if self.is_admin else 'user'


class AdminUserResponse(UserResponse):
    post_count: int = 0
    comment_count: int = 0
    spot_count: int = 0
    log_count: int = 0


class AdminUserListResponse(BaseModel):
    total: int
    users: List[AdminUserResponse]


class AdminUserUpdate(BaseModel):
    is_admin: Optional[bool] = None
    is_disabled: Optional[bool] = None
    can_post: Optional[bool] = None


class AdminPasswordReset(BaseModel):
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password_complexity(cls, password: str) -> str:
        return UserRegister.validate_password_complexity(password)


class BadgeResponse(BaseModel):
    code: str
    name: str
    icon: str
    description: str


class UserLevelResponse(BaseModel):
    level: int
    title: str
    xp: int
    current_level_xp: int
    next_level_xp: Optional[int] = None
    xp_to_next: int
    progress_percent: int
    badges: List[BadgeResponse] = []
    benefits: List[str] = []


class XPLogResponse(BaseModel):
    id: int
    xp_delta: int
    reason: str
    target_type: Optional[str] = None
    target_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True


class LeaderboardUserResponse(BaseModel):
    user_id: int
    nickname: str
    level: int
    title: str
    xp: int
    score: int


class DashboardTopItem(BaseModel):
    name: str
    count: int


class DashboardLatestLog(BaseModel):
    id: int
    spot_id: int
    fishing_at: datetime
    duration: int
    bait: Optional[str] = None
    species: Optional[str] = None
    quantity: Optional[int] = None
    note: Optional[str] = None
    temperature: Optional[float] = None
    wind_speed: Optional[float] = None
    pressure: Optional[float] = None

    class Config:
        from_attributes = True


class UserDashboardResponse(BaseModel):
    trip_count: int
    total_quantity: int
    common_spots: List[DashboardTopItem] = []
    common_species: List[DashboardTopItem] = []
    common_baits: List[DashboardTopItem] = []
    latest_log: Optional[DashboardLatestLog] = None
    recent_quantities: List[int] = []


class FishSpeciesCreate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: str = Field(min_length=1, max_length=80)
    category: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=1000)
    description: Optional[str] = None
    common_methods: Optional[str] = None
    common_baits: Optional[str] = None


class FishSpeciesUpdate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    category: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = None
    common_methods: Optional[str] = None
    common_baits: Optional[str] = None


class FishSpeciesResponse(FishSpeciesCreate):
    classification: list[dict] = Field(default_factory=list)
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


class BaitCreate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: str = Field(min_length=1, max_length=100)
    bait_type: BaitType
    brand: Optional[str] = Field(default=None, max_length=100)
    target_species: Optional[str] = None
    water_type: Optional[str] = Field(default=None, max_length=50)
    note: Optional[str] = None


class BaitUpdate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    bait_type: Optional[BaitType] = None
    brand: Optional[str] = Field(default=None, max_length=100)
    target_species: Optional[str] = None
    water_type: Optional[str] = Field(default=None, max_length=50)
    note: Optional[str] = None


class BaitResponse(BaitCreate):
    classification: list[dict] = Field(default_factory=list)
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


class EquipmentCreate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: str = Field(min_length=1, max_length=100)
    equipment_type: EquipmentType
    brand: Optional[str] = Field(default=None, max_length=100)
    model: Optional[str] = Field(default=None, max_length=100)
    parameters: Optional[str] = None
    purchased_at: Optional[datetime] = None
    note: Optional[str] = None


class EquipmentUpdate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    equipment_type: Optional[EquipmentType] = None
    brand: Optional[str] = Field(default=None, max_length=100)
    model: Optional[str] = Field(default=None, max_length=100)
    parameters: Optional[str] = None
    purchased_at: Optional[datetime] = None
    note: Optional[str] = None


class EquipmentResponse(EquipmentCreate):
    classification: list[dict] = Field(default_factory=list)
    id: int
    user_id: int
    created_at: datetime

    class Config:
        from_attributes = True

# FishingSpot Schemas
class SpotLocationRequest(BaseModel):
    name: str = Field(default="", max_length=100)
    province: Optional[str] = Field(default=None, max_length=50)
    city: Optional[str] = Field(default=None, max_length=50)
    location_text: Optional[str] = Field(default=None, max_length=300)

class FishingSpotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    province: Optional[str] = Field(default=None, max_length=50)
    city: Optional[str] = Field(default=None, max_length=50)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    coordinate_crs: Literal["WGS84", "UNKNOWN"] = "UNKNOWN"
    coordinate_source: Literal["browser_wgs84", "tianditu_map", "tianditu_search", "manual_wgs84", "legacy_unverified"] = "legacy_unverified"
    location_text: Optional[str] = Field(default=None, max_length=300)
    location_accuracy: Optional[Literal["point", "area_reference"]] = None
    water_type: Optional[WaterType] = None
    target_species: Optional[str] = Field(default=None, max_length=255)
    best_season: Optional[str] = Field(default=None, max_length=100)
    image_url: Optional[str] = Field(default=None, max_length=1000)
    tags: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=2000)
    publish_immediately: bool = False

    @field_validator("image_url")
    @classmethod
    def validate_spot_image_count(cls, image_url: Optional[str]) -> Optional[str]:
        if not image_url:
            return image_url
        urls = [url.strip() for url in image_url.split(",") if url.strip()]
        if len(urls) > 3:
            raise ValueError("钓点照片最多上传3张")
        return ",".join(urls)

    @field_validator("tags")
    @classmethod
    def validate_spot_tag_count(cls, tags: Optional[str]) -> Optional[str]:
        if not tags:
            return tags
        values = [tag.strip() for tag in tags.split(",") if tag.strip()]
        if len(values) > 2:
            raise ValueError("标签最多选择2个")
        return ",".join(values)

class FishingSpotResponse(BaseModel):
    review_return_reason: str | None = None
    ice_fishing: dict | None = None
    classification: list[dict] = Field(default_factory=list)
    water_environment: Optional[str] = None
    area_reference: Optional[dict[str, float]] = None
    direct_navigation: bool = False
    id: int
    user_id: Optional[int] = None
    name: str
    province: Optional[str] = None
    city: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coordinate_crs: str = "UNKNOWN"
    coordinate_source: str = "legacy_unverified"
    coordinates_verified: bool = False
    location_text: Optional[str] = None
    location_accuracy: Optional[str] = None
    water_type: Optional[str] = None
    target_species: Optional[str] = None
    best_season: Optional[str] = None
    image_url: Optional[str] = None
    tags: Optional[str] = None
    description: Optional[str] = None
    created_at: datetime
    user_nickname: Optional[str] = None

    catalog_key: Optional[str] = None
    district: Optional[str] = None
    sea_area: Optional[str] = None
    coastal_area: Optional[str] = None
    parent_id: Optional[int] = None
    location_type: Optional[str] = None
    fishing_status: str = "unknown"
    publish_status: str = "published"
    verification_level: str = "D"
    last_verified_at: Optional[datetime] = None
    fishing_status_source: Optional[str] = None
    catalog_data: Optional[dict] = None
    review_pending: bool = False
    can_manage: bool = False

    class Config:
        from_attributes = True

from uuid import UUID
from app.schemas.sea import CatchObservation

# CatchLog Schemas
class CatchLogCreate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    sea_profile: Optional[CatchObservation] = None
    request_key: Optional[UUID] = None
    consent_to_publish: bool = False
    spot_id: int = Field(gt=0)
    fishing_at: datetime
    duration: int = Field(gt=0, le=1440)
    bait: Optional[str] = Field(default=None, max_length=100)
    species: Optional[str] = Field(default=None, max_length=100)
    quantity: Optional[int] = Field(default=None, ge=0, le=10000)
    weight: Optional[float] = Field(default=None, ge=0, le=100000)
    tide: Optional[str] = Field(default=None, max_length=100)
    equipment: Optional[str] = Field(default=None, max_length=255)
    rod: Optional[str] = Field(default=None, max_length=100)
    line_group: Optional[str] = Field(default=None, max_length=100)
    photo_urls: Optional[List[str]] = Field(default=None, max_length=3)
    note: Optional[str] = Field(default=None, max_length=5000)

class CatchLogUpdate(BaseModel):
    taxonomy: TaxonomySelection | None = None
    sea_profile: Optional[CatchObservation] = None
    consent_to_publish: Optional[bool] = None
    spot_id: Optional[int] = Field(default=None, gt=0)
    fishing_at: Optional[datetime] = None
    duration: Optional[int] = Field(default=None, gt=0, le=1440)
    bait: Optional[str] = Field(default=None, max_length=100)
    species: Optional[str] = Field(default=None, max_length=100)
    quantity: Optional[int] = Field(default=None, ge=0, le=10000)
    weight: Optional[float] = Field(default=None, ge=0, le=100000)
    tide: Optional[str] = Field(default=None, max_length=100)
    equipment: Optional[str] = Field(default=None, max_length=255)
    rod: Optional[str] = Field(default=None, max_length=100)
    line_group: Optional[str] = Field(default=None, max_length=100)
    photo_urls: Optional[List[str]] = Field(default=None, max_length=3)
    note: Optional[str] = Field(default=None, max_length=5000)

class CatchLogResponse(BaseModel):
    classification: list[dict] = Field(default_factory=list)
    spot_name: Optional[str] = None
    spot_status: Optional[str] = None
    id: int
    user_id: int
    spot_id: int
    fishing_at: datetime
    duration: int
    bait: Optional[str] = None
    species: Optional[str] = None
    quantity: Optional[int] = None
    weight: Optional[float] = None
    tide: Optional[str] = None
    equipment: Optional[str] = None
    rod: Optional[str] = None
    line_group: Optional[str] = None
    photo_urls: Optional[List[str]] = None
    note: Optional[str] = None
    temperature: Optional[float] = None
    pressure: Optional[float] = None
    wind_speed: Optional[float] = None
    weather_snapshot: Optional[dict] = None
    created_at: datetime
    user_nickname: Optional[str] = None

    @field_serializer('fishing_at', 'created_at')
    def utc_timestamp(self, value):
        from app.core.time import aware_utc
        return aware_utc(value).isoformat().replace('+00:00', 'Z')

    class Config:
        from_attributes = True

# Token Schemas
class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    phone: Optional[str] = None

# Post Schemas
class CommentResponse(BaseModel):
    root_id: int | None = None
    parent_id: int | None = None
    reply_to_user_id: int | None = None
    reply_to_nickname: str | None = None
    user_avatar: str | None = None
    deleted: bool = False
    reply_count: int = 0
    replies: list["CommentResponse"] = Field(default_factory=list)
    liked: bool = False
    id: int
    post_id: int
    user_id: int
    content: str
    created_at: datetime
    user_nickname: Optional[str] = None
    user_level: int = 1
    user_title: str = "初学钓手"
    like_count: int = 0

    class Config:
        from_attributes = True

class CommentResult(CommentResponse):
    comment_count: int
    thread_count: int


class CommentPage(BaseModel):
    comments: list[CommentResponse]
    comments_more: bool
    comment_count: int
    offset: int = 0


class PostImageChanges(BaseModel):
    # URL is the stable legacy image identity; no schema migration is required.
    existing: List[str] = Field(default_factory=list, max_length=100)
    added: List[str] = Field(default_factory=list, max_length=9)
    removed: List[str] = Field(default_factory=list, max_length=100)
    order: List[str] = Field(default_factory=list, max_length=100)

    @field_validator("existing", "added", "removed", "order")
    @classmethod
    def bounded_urls(cls, urls):
        if any(not isinstance(url, str) or not url or len(url) > 2000 for url in urls):
            raise ValueError("图片地址无效")
        return urls

class PostCreate(BaseModel):
    related_spot_id: int | None = Field(default=None, gt=0)
    taxonomy: TaxonomySelection | None = None
    section: Literal["community", "guide"] = "community"
    title: str = Field(min_length=2, max_length=255)
    tag: PostTag = "钓友交流"
    content: str = Field(min_length=2, max_length=20000)
    image_urls: Optional[List[str]] = Field(default=None, max_length=9)

class PostUpdate(BaseModel):
    related_spot_id: int | None = Field(default=None, gt=0)
    taxonomy: TaxonomySelection | None = None
    section: Optional[Literal["community", "guide"]] = None
    title: Optional[str] = Field(default=None, min_length=2, max_length=255)
    tag: Optional[PostTag] = None
    content: Optional[str] = Field(default=None, min_length=2, max_length=20000)
    image_urls: Optional[List[str]] = Field(default=None, max_length=100)
    image_changes: Optional[PostImageChanges] = None

class PostParticipant(BaseModel):
    user_id: int
    nickname: str
    avatar: str | None = None


class PostResponse(BaseModel):
    user_avatar: str | None = None
    participants: list[PostParticipant] = Field(default_factory=list)
    is_pinned: bool = False
    activity_at: datetime | None = None
    classification: list[dict] = Field(default_factory=list)
    section: Literal["community", "guide"] = "community"
    id: int
    user_id: int
    title: str
    tag: str = "野钓"
    content: str
    image_urls: Optional[List[str]] = None
    view_count: int = 0
    created_at: datetime
    updated_at: datetime
    user_nickname: Optional[str] = None
    user_level: int = 1
    user_title: str = "初学钓手"
    comment_count: int = 0
    like_count: int = 0
    is_featured: bool = False

    class Config:
        from_attributes = True

class PostDetailResponse(BaseModel):
    is_pinned: bool = False
    can_pin: bool = False
    related_spot_id: int | None = Field(default=None, gt=0)
    classification: list[dict] = Field(default_factory=list)
    liked: bool = False
    comment_count: int = 0
    comments_more: bool = False
    section: Literal["community", "guide"] = "community"
    id: int
    user_id: int
    title: str
    tag: str = "野钓"
    content: str
    image_urls: Optional[List[str]] = None
    view_count: int = 0
    created_at: datetime
    updated_at: datetime
    user_nickname: Optional[str] = None
    user_level: int = 1
    user_title: str = "初学钓手"
    like_count: int = 0
    is_featured: bool = False
    comments: List[CommentResponse] = []

    class Config:
        from_attributes = True

class CommentUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("评论内容不能为空")
        return value.strip()


class CommentCreate(CommentUpdate):
    parent_id: int | None = Field(default=None, gt=0, strict=True)
    request_key: UUID | None = None
