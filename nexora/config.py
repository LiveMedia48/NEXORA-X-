"""Environment-based configuration; never store credentials in source code."""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "NEXORA-X"
    app_env: str = "development"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_access_token: str | None = Field(default=None, min_length=32)
    database_path: str = "data/nexora.db"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
