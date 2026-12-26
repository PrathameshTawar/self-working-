"""Application configuration loaded from environment and .env file."""

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_path: Path = Field(default=Path("data/career_os.db"), alias="CAREER_OS_DB_PATH")
    database_url: str = Field(
        default="sqlite:///data/career_os_v1.db", alias="DATABASE_URL"
    )
    api_token: str = Field(default="", alias="CAREER_OS_API_TOKEN")
    profile_path: Path = Field(default=Path("data/profile.yaml"), alias="CAREER_OS_PROFILE_PATH")
    do_not_send_path: Path = Field(
        default=Path("data/do_not_send.txt"), alias="CAREER_OS_DO_NOT_SEND_PATH"
    )

    daily_send_cap: int = Field(default=15, alias="CAREER_OS_DAILY_SEND_CAP")
    initial_daily_cap: int = Field(default=10, alias="CAREER_OS_INITIAL_DAILY_CAP")
    dry_run: bool = Field(default=True, alias="CAREER_OS_DRY_RUN")

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    model: str = Field(default="gpt-4o-mini", alias="CAREER_OS_MODEL")
    monthly_budget_usd: float = Field(default=15.0, alias="CAREER_OS_MONTHLY_BUDGET_USD")

    gmail_credentials_path: Path = Field(
        default=Path("secrets/credentials.json"), alias="GMAIL_CREDENTIALS_PATH"
    )
    gmail_token_path: Path = Field(default=Path("secrets/token.json"), alias="GMAIL_TOKEN_PATH")
    gmail_sender_email: str = Field(default="", alias="GMAIL_SENDER_EMAIL")

    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_chat_id: str = Field(default="", alias="TELEGRAM_ALLOWED_CHAT_ID")
    heartbeat_max_age_minutes: int = Field(default=90, alias="CAREER_OS_HEARTBEAT_MAX_AGE_MINUTES")


def get_settings() -> Settings:
    return Settings()
