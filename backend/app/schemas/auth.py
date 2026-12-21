from pydantic import BaseModel, field_validator
from typing import Optional
from datetime import date
import re
import string

EMAIL_REGEX = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"


def _validate_email(v: str) -> str:
    v = v.strip()
    if not re.match(EMAIL_REGEX, v):
        raise ValueError("Invalid email format")
    return v.lower()


class RegisterRequest(BaseModel):
    full_name: str
    username: str
    email: str
    password: str
    confirm_password: str
    date_of_birth: date

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, v):
        return _validate_email(v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v):
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[0-9]", v):
            raise ValueError("Password must contain at least one number")
        if not any(char in string.punctuation for char in v):
            raise ValueError("Password must include a special character such as !, @ or #")
        return v

    @field_validator("confirm_password")
    @classmethod
    def passwords_match(cls, v, info):
        if "password" in info.data and v != info.data["password"]:
            raise ValueError("Passwords do not match")
        return v

    @field_validator("username")
    @classmethod
    def validate_username(cls, v):
        if not re.fullmatch(r"[a-zA-Z0-9_]{3,30}", v):
            raise ValueError("Username must be 3-30 chars, alphanumeric and underscores only")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, v):
        return _validate_email(v)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str


class CompleteProfileRequest(BaseModel):
    username: str
    full_name: str
    date_of_birth: date


class ResetPasswordRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, v):
        return _validate_email(v)


class UserResponse(BaseModel):
    id: str
    email: str
    username: Optional[str] = None
    full_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    created_at: Optional[str] = None
