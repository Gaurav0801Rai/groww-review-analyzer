from pydantic import BaseModel, Field
from typing import Optional

class RawReview(BaseModel):
    text: str
    rating: int = Field(..., ge=1, le=5)
    at: Optional[str] = None

class Review(BaseModel):
    text: str
    rating: int = Field(..., ge=1, le=5)
    at: Optional[str] = None
