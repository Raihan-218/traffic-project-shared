"""Server configuration, read from environment variables or .env.

Module owner: Sheikh Raihan (API, Security, Backend)
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./traffic.db"
    # No defaults on purpose: the server must not start with a known secret.
    jwt_secret: str = Field(min_length=32)
    device_key: str = Field(min_length=32)
    token_minutes: int = 480
    demand_scale: float = Field(0.5, gt=0, le=2)
    start_hour: float = Field(9, ge=0, lt=24)
    stale_after_s: float = 10.0
    count_interval_s: float = 15.0
    run_loop: bool = True
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
