from typing import Literal


WaterType = Literal["river", "lake", "reservoir", "pond", "pay_pond", "sea", "brackish", "other"]

WATER_TYPE_LABELS = {
    "river": "河流",
    "lake": "湖泊",
    "reservoir": "水库",
    "pond": "池塘",
    "pay_pond": "黑坑",
    "sea": "海水",
    "brackish": "河口咸淡水",
    "other": "其他",
}

COASTAL_WATER_TYPES = {"sea": "saltwater", "brackish": "brackish"}
WATER_TYPE_BY_COASTAL_ENVIRONMENT = {environment: water_type for water_type, environment in COASTAL_WATER_TYPES.items()}
WATER_ENVIRONMENTS = {
    **dict.fromkeys(("river", "lake", "reservoir", "pond", "pay_pond"), "freshwater"),
    **COASTAL_WATER_TYPES,
}


def spot_water_type(water_type: str | None, environment: str | None) -> str | None:
    return WATER_TYPE_BY_COASTAL_ENVIRONMENT.get(environment, water_type)
