from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://nyc_apt_radar:changeme@localhost:5432/nyc_apt_radar"
    redis_url: str = "redis://localhost:6379/0"

    rentcast_api_key: str = ""
    anthropic_api_key: str = ""

    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen3:14b"
    ollama_timeout_seconds: float = 30.0
    claude_fallback_model: str = "claude-haiku-4-5"

    discord_webhook_url: str = ""

    pushgateway_url: str = "http://localhost:9091"


settings = Settings()
