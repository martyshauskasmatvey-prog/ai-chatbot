from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # LLM
    model_name: str = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"
    llm_mode: str = "auto"  # auto | transformers | demo
    device: str = "cpu"
    max_new_tokens: int = 256
    temperature: float = 0.7
    top_p: float = 0.9
    default_language: str = "ru"

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    rate_limit_per_minute: int = 60

    # Storage
    data_dir: Path = Path("data")

    # Integrations
    telegram_bot_token: str = ""
    discord_bot_token: str = ""

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", protected_namespaces=()
    )

    @property
    def allowed_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chatbot.db"


settings = Settings()
