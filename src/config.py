"""Project configuration — read from the .env file."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    bot_token: str

    # MySQL
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_user: str = "lavello"
    db_password: str = ""
    db_name: str = "lavello"

    # Web panel
    web_host: str = "0.0.0.0"
    web_port: int = 8000
    web_base_url: str = "http://localhost:8000"  # for links in notifications

    # chat_id of the channel/group where notifications are sent (e.g. -1001234567890)
    notify_chat_id: str = ""

    # Directory where uploaded documents are stored
    upload_dir: str = "uploads"

    # === Login (auth) ===
    secret_key: str = "dev-secret-change-me-in-production"  # session signature — change in production
    login_code_ttl_seconds: int = 300      # validity period of the verify code (5 min)
    session_max_age_seconds: int = 604800  # session cookie lifetime (7 days)
    cookie_secure: bool = False            # set to True on production HTTPS
    bot_username: str = ""                 # for the "open @bot" hint on the login page

    # === Login security (brute-force protection) ===
    # If a single IP makes this many failed login attempts within the given window, it is blocked.
    login_max_failures: int = 10           # max allowed failed attempts
    login_failure_window_seconds: int = 60 # window over which attempts are counted (1 min)
    login_block_seconds: int = 3600        # block duration (1 hour)
    # If you are behind a trusted reverse proxy (nginx, etc.) trust the X-Forwarded-For header.
    # Keep it False if directly exposed to the internet (otherwise the IP can be spoofed).
    trust_forwarded_for: bool = True

    admin_telegram_ids: str = ""

    # Leave empty for production → MySQL is used.
    # For local testing, fill this in .env, e.g.: sqlite+aiosqlite:///./lavello_local.db
    database_url_override: str = ""

    @property
    def database_url(self) -> str:
        """SQLAlchemy async connection string.

        If DATABASE_URL_OVERRIDE is provided (SQLite for local testing) it returns that;
        otherwise it builds the MySQL (aiomysql) connection.
        """
        if self.database_url_override:
            return self.database_url_override
        return (
            f"mysql+aiomysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    @property
    def admin_ids(self) -> set[int]:
        return {int(x) for x in self.admin_telegram_ids.split(",") if x.strip()}


settings = Settings()
