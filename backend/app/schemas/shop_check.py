"""Shop check of a drawing's newest part model (GET / POST /drawings/{id}/shop-check)."""

from pydantic import BaseModel, Field

from app.core.timeutils import ISTDatetime


class ShopCheckRequest(BaseModel):
    part_model_version: int = Field(ge=1, description="The part model version shown on the screen")


class ShopCheckOut(BaseModel):
    checked: bool = Field(description="The shop was checked for the newest part model version")
    part_model_version: int | None = Field(description="The newest part model version (null: none yet)")
    checked_at: ISTDatetime | None = None
    checked_by: str | None = None
