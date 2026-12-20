from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Alliance Analytics"
    app_version: str = "1.0.0"
    log_level: str = "INFO"

    firebase_database_url: str | None = None
    firebase_credentials_path: str = "firebase-credentials.json"

    sheet_csv_url: str | None = None
    alliance_roster_csv_url: str = (
        "https://docs.google.com/spreadsheets/d/19F-fN-Tz42zVq4KJeAk3kb8uZjk0g9PKHK7xs-4tcJM/"
        "export?format=csv&gid=1797228183"
    )
    time_series_csv_url: str | None = None
    epic_csv_url: str | None = None
    cp_sheet_tab1_url: str | None = None
    cp_sheet_tab2_url: str | None = None
    vryo_table_url: str | None = None
    ig_epic_share: str | None = None
    gvg_setup_sheet_url: str | None = None

    discord_client_id: str | None = None
    discord_client_secret: str | None = None
    discord_redirect_uri: str = "http://localhost:5173/auth/callback"

    admin_secret_key: str | None = None
    ocr_space_api_key: str = "helloworld"

    vapid_private_key: str | None = None
    vapid_mailto: str = "mailto:tohaomelchuk@gmail.com"

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "https://iron-gates.vercel.app",
            "http://localhost:5173",
            "http://localhost:3000",
        ]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
