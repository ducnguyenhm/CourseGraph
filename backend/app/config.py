import json

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "coursegraph-local-dev-secret"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "production" on a public host: the app then refuses to start without a
    # real SECRET_KEY, since the default is printed in this public repo.
    environment: str = "development"
    database_url: str = "postgresql+psycopg://coursegraph:coursegraph@localhost:5432/coursegraph"
    default_catalog_year: str = "2025-2026"
    # Comma-separated, or a JSON list. A plain string, so pydantic-settings
    # does not try to JSON-decode "https://a,https://b" from the environment.
    cors_origins: str = "http://localhost:3000"
    # Signs login tokens. The default is for local Docker Compose only; set
    # SECRET_KEY anywhere the app is reachable by anyone else.
    secret_key: str = DEV_SECRET
    # The student a demonstration session plans for.
    demo_student: str = "demo"

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """Render (like Heroku) hands out postgres:// or postgresql:// URLs;
        SQLAlchemy needs the driver named to use psycopg 3."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @model_validator(mode="after")
    def _real_secret_in_production(self) -> "Settings":
        if self.environment == "production" and (self.secret_key == DEV_SECRET or len(self.secret_key) < 32):
            raise ValueError("SECRET_KEY must be set to a random value of 32+ characters in production")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if raw.startswith("["):
            return [str(o).rstrip("/") for o in json.loads(raw)]
        # A trailing slash never matches the browser's Origin header.
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


settings = Settings()
