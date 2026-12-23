from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]
Code = Annotated[str, Field(pattern=r"^[a-z0-9_][a-z0-9_-]{0,59}$")]
PositiveId = Annotated[int, Field(gt=0)]
Notes = Annotated[str, Field(max_length=2000)]
Environment = Literal["freshwater", "saltwater", "brackish"]
Method = Literal["boat", "shore", "rock", "raft", "lure", "jigging", "bottom"]
PlaceType = Literal["nearshore_reef", "deep_reef", "wreck", "artificial_reef", "aquaculture",
                    "trench", "breakwater", "estuary", "island_coast", "sand"]
Depth = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=2)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Area(Input):
    name: Name
    code: Code
    parent_id: PositiveId | None = None


class Region(Area):
    kind: Literal["administrative", "coastal", "island"]
    province: Name | None = Field(None, max_length=50)
    city: Name | None = Field(None, max_length=50)
    district: Name | None = Field(None, max_length=50)
    area_ids: list[PositiveId] = Field(default_factory=list, max_length=20)


class Profile(Input):
    area_id: PositiveId | None = None
    region_id: PositiveId | None = None
    island_id: PositiveId | None = None
    role: Literal["region", "island", "port", "marine_ranch", "aquaculture", "fishing_spot", "boarding_site"]
    water_environment: Environment | None = None
    depth_min_m: Depth | None = None
    depth_max_m: Depth | None = None
    terrain: Notes | None = None
    seabed: Notes | None = None
    current_notes: Notes | None = None
    tide_conditions: Notes | None = None
    techniques: Notes | None = None
    equipment: Notes | None = None
    history_notes: Notes | None = None
    precautions: Notes | None = None
    methods: list[Method] = Field(default_factory=list, max_length=7)
    types: list[PlaceType] = Field(default_factory=list, max_length=10)
    months: list[Annotated[int, Field(ge=1, le=12)]] = Field(default_factory=list, max_length=12)
    species_ids: list[PositiveId] = Field(default_factory=list, max_length=80)

    @model_validator(mode="after")
    def depth_order(self):
        if self.depth_min_m is not None and self.depth_max_m is not None and self.depth_min_m > self.depth_max_m:
            raise ValueError("最小水深超过最大水深")
        return self


class Candidate(Input):
    name: Name
    province: str | None = Field(None, max_length=50)
    city: str | None = Field(None, max_length=50)
    district: str | None = Field(None, max_length=50)
    profile: Profile


class Operator(Input):
    name: Name
    region_id: PositiveId | None = None
    introduction: Notes | None = None
    operating_status: Literal["unknown", "active", "closed"] = "unknown"
    verification_status: Literal["pending", "unverified", "historical"] = "pending"


class Boat(Input):
    operator_id: PositiveId
    name: Name
    boat_type: str | None = Field(None, max_length=60)
    length_m: Annotated[Decimal, Field(gt=0, max_digits=7, decimal_places=2)] | None = None
    width_m: Annotated[Decimal, Field(gt=0, max_digits=7, decimal_places=2)] | None = None
    horsepower: Annotated[Decimal, Field(gt=0, max_digits=9, decimal_places=2)] | None = None
    passenger_capacity: int | None = Field(None, ge=0, le=10000)
    registration_notes: Notes | None = None
    safety_equipment: Notes | None = None
    communications: Notes | None = None
    fish_finder: Notes | None = None
    other_equipment: Notes | None = None
    active: bool = False


class Service(Input):
    boat_id: PositiveId
    name: Name
    region_id: PositiveId | None = None
    duration_minutes: int | None = Field(None, gt=0, le=525600)
    passengers: int | None = Field(None, gt=0, le=10000)
    included: Notes | None = None
    excluded: Notes | None = None
    booking_notes: Notes | None = None
    active: bool = False
    spot_ids: list[PositiveId] = Field(default_factory=list, max_length=200)


class Source(Input):
    kind: Literal["official", "operator", "open_data", "community", "unverified"]
    title: Name
    url: HttpUrl
    published_on: date | None = None
    notes: Notes | None = None

    @field_validator("url")
    @classmethod
    def public_url(cls, value):
        if value.username or value.password or len(str(value)) > 2000:
            raise ValueError("来源须为不含凭据的公开链接")
        return value


class Verification(Input):
    source_id: PositiveId
    subject: Literal["identity", "environment", "position", "access", "boarding"]
    result: Literal["pending", "verified", "unverified", "historical", "restricted", "closed"]
    notes: Annotated[str, Field(min_length=1, max_length=2000)]


class Observation(Input):
    source_id: PositiveId
    salinity_value: Decimal = Field(ge=0, max_digits=10, decimal_places=4)
    salinity_unit: Literal["g/kg", "ppt", "PSU"]
    salinity_observed_at: AwareDatetime


class Alias(Input):
    species_id: PositiveId
    name: Annotated[str, Field(min_length=1, max_length=80)]
    region_scope: Code = "global"
    source: Annotated[str, Field(min_length=1, max_length=500)]


class Position(Input):
    source_id: PositiveId
    accuracy: Literal["point", "area_reference"]
    latitude: Decimal = Field(ge=-90, le=90, decimal_places=6)
    longitude: Decimal = Field(ge=-180, le=180, decimal_places=6)
    expires_at: AwareDatetime


class Rate(Input):
    kind: Literal["shared", "whole_boat"]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    unit: Literal["person", "boat", "person_day", "boat_day"]
    amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    starts_on: date
    ends_on: date
    source: Annotated[str, Field(min_length=1, max_length=500)]

    @model_validator(mode="after")
    def valid_dates(self):
        if self.ends_on < self.starts_on:
            raise ValueError("报价截止日期早于生效日期")
        return self


class PrivatePosition(Input):
    source_id: PositiveId
    latitude: Decimal = Field(ge=-90, le=90, decimal_places=6)
    longitude: Decimal = Field(ge=-180, le=180, decimal_places=6)
    coordinate_crs: Literal["WGS84"]


class CatchObservation(Input):
    method: Method | None = None
    depth_m: Depth | None = None
    lure: str | None = Field(None, max_length=100)
    rig: str | None = Field(None, max_length=100)
    tide_source: Literal["observed","forecast","reference"] | None = None
    species_ids: list[PositiveId] = Field(default_factory=list, max_length=30)
