"""Request bodies (what the browser sends to the API)."""
from pydantic import BaseModel, Field


class OccasionSearchRequest(BaseModel):
    location: str = Field(min_length=2, max_length=150)
    occasion: str = Field(min_length=2, max_length=60)
    food: str | None = Field(default=None, max_length=100)
    budget: int | None = Field(default=None, ge=1, le=100000)     # INR per person
    people: int | None = Field(default=None, ge=1, le=500)
