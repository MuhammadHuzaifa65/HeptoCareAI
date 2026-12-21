from pydantic import BaseModel, Field
from typing import Optional
from datetime import date


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    username: Optional[str] = Field(None, pattern=r"^[a-zA-Z0-9_]{3,30}$")
    date_of_birth: Optional[date] = None


class ProfileResponse(BaseModel):
    id: str
    email: str
    username: Optional[str] = None
    full_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
