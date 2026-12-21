import secrets
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal, Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_MODE: Literal["sqlite", "auto"] = "auto"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    FRONTEND_URL: str = "http://localhost:5173"
    BACKEND_URL: str = "http://localhost:8000"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_IMAGE_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_IMAGE_TIMEOUT_SECONDS: float = Field(default=12, gt=0, le=60)
    MAX_UPLOAD_SIZE_MB: int = 50
    CT_GPU_ENDPOINT: str = ""
    CT_GPU_PROXY_TOKEN: SecretStr | None = None
    CT_GPU_TIMEOUT_SECONDS: float = Field(default=60, gt=0, le=120)
    ADMIN_USERNAME: Optional[str] = None
    ADMIN_PASSWORD: Optional[SecretStr] = None


settings = Settings()
