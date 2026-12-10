from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openrouter_api_key: str = ""
    tavily_api_key: str = ""
    openrouter_model: str = "anthropic/claude-sonnet-4-5"
    session_secret_key: str = "dev-secret-change-me"
    database_url: str = "sqlite+aiosqlite:///./data/great_storm.db"
    debug: bool = False
    # Show a sample freezing rain warning for every household (for demos when the sky is clear).
    demo_weather_alert: bool = False

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    @field_validator("debug", "demo_weather_alert", mode="before")
    @classmethod
    def coerce_debug(cls, v: object) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "on")
        return bool(v)


settings = Settings()
