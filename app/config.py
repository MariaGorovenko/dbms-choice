from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://dbms_user:change_me_local_only@localhost:5432/dbms_choice"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret_key: str = Field(min_length=32)
    inventory_root: str = "/inventory"
    catalog_cache_ttl_seconds: int = Field(default=300, ge=1, le=3600)
    access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
