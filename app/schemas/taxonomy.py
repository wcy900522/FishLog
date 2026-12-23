from pydantic import BaseModel, Field


class TaxonomySelection(BaseModel):
    primary_channel: str | None = Field(default=None, max_length=96)
    terms: list[str] = Field(default_factory=list, max_length=40)
