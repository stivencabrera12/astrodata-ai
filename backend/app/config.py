from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    secret_key: str = "development-only"
    upload_dir: Path = Path("uploads")
    max_upload_size_mb: int = 25
    openai_api_key: str = ""
    openai_model: str = "gpt-5.6"
    openai_reasoning_effort: str = "medium"
    openai_max_output_tokens: int = 1200
    openai_timeout_seconds: int = 60
    openai_max_retries: int = 2
    frontend_url: str = "http://localhost:5173"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()

