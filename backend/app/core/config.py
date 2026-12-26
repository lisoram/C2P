"""
Centralized settings via pydantic-settings.
All values are read from the .env file (or environment variables).
Never hardcode secrets here.
"""

import json
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.schemas.extraction import LIST_SECTIONS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Postgres ─────────────────────────────────────────
    POSTGRES_HOST: str
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str

    # ── MongoDB ──────────────────────────────────────────
    MONGODB_URI: str
    MONGODB_DB: str

    # ── Qdrant ───────────────────────────────────────────
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "drawings"
    QDRANT_VECTOR_SIZE: int = 768

    # ── Gemini ───────────────────────────────────────────
    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    # Module 1: optional second model, tried only after the main model still returns
    # 503 (overloaded) once all retries are used up. Empty/unset = no fallback.
    GEMINI_FALLBACK_MODEL: str | None = None
    # Module 1: resolution Gemini uses for images/PDFs (low|medium|high|ultra_high).
    # Unset = the model's default.
    GEMINI_MEDIA_RESOLUTION: Literal["low", "medium", "high", "ultra_high"] | None = None

    @field_validator("GEMINI_FALLBACK_MODEL", "GEMINI_MEDIA_RESOLUTION", mode="before")
    @classmethod
    def _empty_is_none(cls, v):
        return v or None

    # ── App ──────────────────────────────────────────────
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    # ── Logins ───────────────────────────────────────────
    # Who may sign up: full emails and "@domain" entries, comma-separated (or a JSON list).
    # Empty = anyone in development and tests, nobody anywhere else.
    SIGNUP_ALLOWED: Annotated[list[str], NoDecode] = []

    # ── Module 1: upload & extraction ────────────────────
    MAX_UPLOAD_MB: int = 25
    # Full path to the ODA File Converter executable (needed for .dwg/.dwt).
    # If unset or missing, those uploads fail with DWG_CONVERSION_FAILED.
    ODA_CONVERTER_PATH: str | None = None
    # GD&T symbol re-check (images/PDFs only): a second, focused Gemini read of each
    # feature control frame on a cropped, enlarged image. On by default since Module 2.5
    # Phase B: a frame the two reads disagree on blocks verification until it is checked.
    GDT_RECHECK_ENABLED: bool = True
    # Crops are upscaled to at least this height (pixels) before they are sent.
    GDT_RECHECK_MIN_HEIGHT_PX: int = 300

    # ── Module 2: verification ───────────────────────────
    # Sections that must be filled before a verification can be confirmed.
    # Comma-separated (or a JSON list) in .env. Rules per section: services/verification/gate.py
    REQUIRED_FIELDS: Annotated[list[str], NoDecode] = ["dimensions", "material"]
    # Embedding model for the knowledge base. Vector size = QDRANT_VECTOR_SIZE.
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    # Time budget for one verification-bot Gemini call (a user is waiting).
    BOT_TIMEOUT_S: int = 60
    # Browser origins allowed to call the API. Comma-separated (or a JSON list). Never "*".
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    # ── Module 2.5: part model ───────────────────────────
    # Machining allowance per side added to the part's bounding box when stock is suggested.
    STOCK_ALLOWANCE_PER_SIDE_MM: float = Field(3.0, ge=0, le=50)
    # Time budget (seconds) for the Gemini call that groups verified facts into features.
    PART_MODEL_TIMEOUT_S: int = Field(180, ge=10, le=600)
    # Gemini model for that call. Empty/unset = GEMINI_MODEL.
    PART_MODEL_GEMINI_MODEL: str | None = None

    @field_validator("PART_MODEL_GEMINI_MODEL", mode="before")
    @classmethod
    def _part_model_empty_is_none(cls, v):
        return v or None

    # ── Module 4: process plan ───────────────────────────
    # Gemini model that reads a chat message as one of the fixed questions (Phase F2).
    # Empty = GEMINI_MODEL.
    PLAN_CHAT_GEMINI_MODEL: str | None = "gemini-3.5-flash-lite"

    @field_validator("PLAN_CHAT_GEMINI_MODEL", mode="before")
    @classmethod
    def _plan_chat_empty_is_none(cls, v):
        return v or None

    @field_validator("REQUIRED_FIELDS", "CORS_ORIGINS", "SIGNUP_ALLOWED", mode="before")
    @classmethod
    def _split_list(cls, v):
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [part.strip() for part in v.split(",") if part.strip()]
        return v

    @field_validator("REQUIRED_FIELDS")
    @classmethod
    def _known_sections(cls, v):
        unknown = sorted(set(v) - set(LIST_SECTIONS))
        if unknown:
            raise ValueError(f"REQUIRED_FIELDS has unknown section(s): {', '.join(unknown)}")
        return v

    @field_validator("CORS_ORIGINS")
    @classmethod
    def _no_wildcard(cls, v):
        if any("*" in origin for origin in v):
            raise ValueError('CORS_ORIGINS must list exact origins; "*" is not allowed')
        return [origin.rstrip("/") for origin in v]

    @field_validator("SIGNUP_ALLOWED")
    @classmethod
    def _emails_or_domains(cls, v):
        wrong = [entry for entry in v if "@" not in entry]
        if wrong:  # "college.edu" would match nobody without saying so
            raise ValueError(
                f"SIGNUP_ALLOWED takes emails or '@domain' entries, not: {', '.join(wrong)}"
            )
        return [entry.strip().lower() for entry in v]

    # ── Derived helpers ──────────────────────────────────
    @property
    def is_local(self) -> bool:
        """A developer's machine or the tests: plain http, open sign-up."""
        return self.APP_ENV in ("development", "test")

    @property
    def postgres_dsn_async(self) -> str:
        """Async DSN for SQLAlchemy (asyncpg driver)."""
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def postgres_dsn_sync(self) -> str:
        """Sync DSN for Alembic migrations (psycopg2 driver)."""
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


# Single shared instance imported everywhere
settings = Settings()
