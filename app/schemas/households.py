from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HouseholdCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=100)
    city_region: str = Field(min_length=1, max_length=200)
    adults: int = Field(ge=1, default=1)
    children: int = Field(ge=0, default=0)
    pets: int = Field(ge=0, default=0)


class HouseholdUpdate(HouseholdCreate):
    pass


class HouseholdSchema(HouseholdCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
