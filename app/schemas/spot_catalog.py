from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LocationType = Literal['shore', 'port', 'island', 'marine_ranch', 'boat_area', 'fishing_service']
FishingStatus = Literal['confirmed_fishing', 'conditional_fishing', 'location_only', 'restricted', 'prohibited', 'unknown']
PublishStatus = Literal['draft', 'pending_review', 'verified', 'published', 'outdated', 'archived']


class Source(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(max_length=2000)
    organization: str = Field(min_length=1, max_length=200)
    source_type: Literal['official', 'operator', 'open_data', 'community']
    license: str = Field(min_length=1, max_length=500)
    verified_at: date

    @field_validator('url')
    @classmethod
    def safe_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('来源须为不含凭证的 http(s) URL')
        return value

    @field_validator('verified_at')
    @classmethod
    def actual_date(cls, value):
        if value > date.today():
            raise ValueError('核实时间不能在未来')
        return value


class CatalogData(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    coordinate_accuracy: Literal['point', 'area_reference', 'unverified'] = 'unverified'
    geometry_type: Literal['Point', 'area_reference', 'unknown'] = 'unknown'
    coordinate_evidence: str | None = Field(default=None, max_length=1000)
    coordinate_source_id: str | None = Field(default=None, max_length=100)
    sources: list[Source] = Field(default_factory=list, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    location_description: str | None = Field(default=None, max_length=2000)
    fishing_methods: list[str] = Field(default_factory=list, max_length=20)
    fishing_mode: Literal['shore', 'boat', 'mixed'] | None = None
    best_time: str | None = Field(default=None, max_length=500)
    shore_type: str | None = Field(default=None, max_length=100)
    fishing_restrictions: str | None = Field(default=None, max_length=2000)
    fishing_season: str | None = Field(default=None, max_length=500)
    access_method: str | None = Field(default=None, max_length=500)
    access_description: str | None = Field(default=None, max_length=2000)
    departure_port: str | None = Field(default=None, max_length=200)
    operator_name: str | None = Field(default=None, max_length=200)
    operating_status: Literal['unverified', 'operating', 'seasonal', 'closed'] = 'unverified'
    booking_required: bool | None = None
    public_contact: str | None = Field(default=None, max_length=200)
    price_range: str | None = Field(default=None, max_length=200)
    vessel_information: str | None = Field(default=None, max_length=1000)
    offshore_area: str | None = Field(default=None, max_length=1000)
    verification_notes: str | None = Field(default=None, max_length=2000)
    fishing_evidence: str | None = Field(default=None, max_length=2000)
    access_evidence: str | None = Field(default=None, max_length=2000)
    contact_source_id: str | None = Field(default=None, max_length=100)
    rights_cleared: bool = False
    rights_notes: str | None = Field(default=None, max_length=2000)
    sensitive: bool = False
    next_review_at: date | None = None


class Candidate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    catalog_key: str = Field(pattern=r'^[a-z0-9][a-z0-9._-]{2,99}$')
    name: str = Field(min_length=1, max_length=100)
    province: str = Field(min_length=1, max_length=50)
    city: str = Field(min_length=1, max_length=50)
    district: str | None = Field(default=None, max_length=50)
    coastal_area: str | None = Field(default=None, max_length=100)
    sea_area: Literal['bohai', 'northern_yellow_sea'] | None = None
    parent_id: int | None = Field(default=None, gt=0)
    location_type: LocationType
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    coordinate_crs: Literal['WGS84', 'UNKNOWN'] = 'UNKNOWN'
    coordinate_source: str = Field(default='unverified', max_length=80)
    water_type: Literal['sea'] = 'sea'
    description: str | None = Field(default=None, max_length=2000)
    target_species: str | None = Field(default=None, max_length=255)
    best_season: str | None = Field(default=None, max_length=100)
    fishing_status: FishingStatus = 'location_only'
    publish_status: PublishStatus = 'pending_review'
    verification_level: Literal['A', 'B', 'C', 'D'] = 'C'
    last_verified_at: datetime
    catalog_data: CatalogData

    @field_validator('latitude', 'longitude')
    @classmethod
    def stored_precision(cls, value):
        return round(value, 6) if value is not None else None

    @model_validator(mode='after')
    def evidence(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError('经纬度必须成对填写或留空')
        data = self.catalog_data
        if not data.sources:
            raise ValueError('候选地点必须有来源')
        ids = {s.id for s in data.sources}
        if len(ids) != len(data.sources):
            raise ValueError('来源标识重复')
        if self.latitude is not None:
            if self.coordinate_crs != 'WGS84' or data.coordinate_accuracy == 'unverified' or not data.coordinate_evidence or data.coordinate_source_id not in ids:
                raise ValueError('坐标须为有来源及精度说明的 WGS84')
            if not (37 <= self.latitude <= 42 and 117 <= self.longitude <= 125):
                raise ValueError('坐标超出本期环渤海及黄海北部候选范围，请单独复核')
            if data.geometry_type != ('area_reference' if data.coordinate_accuracy == 'area_reference' else 'Point'):
                raise ValueError('坐标精度与几何类型不一致')
        elif self.coordinate_crs != 'UNKNOWN' or data.coordinate_accuracy != 'unverified':
            raise ValueError('缺少坐标时不得标记已核实坐标')
        if self.last_verified_at.date() > date.today():
            raise ValueError('核实时间不能在未来')
        if self.fishing_status in {'confirmed_fishing', 'conditional_fishing'} and not data.fishing_evidence:
            raise ValueError('允许垂钓必须有明确证据')
        if data.public_contact and not any(s.id == data.contact_source_id and s.source_type in {'official', 'operator'} for s in data.sources):
            raise ValueError('联系方式必须有官方公开来源')
        return self


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    publish_status: PublishStatus
    reason: str = Field(min_length=3, max_length=2000)
    expected_hash: str = Field(min_length=64, max_length=64)
    candidate: Candidate | None = None


class Correction(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reason: str = Field(min_length=5, max_length=2000)
