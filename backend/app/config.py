import secrets
_DEV_SECRET = secrets.token_urlsafe(48)
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE_PATH = ROOT_DIR / ".env"


class Settings(BaseSettings):
    APP_ENV: str = "development"
    APP_NAME: str = "Twiggy Genie"
    DATABASE_URL: str = f"sqlite:///{(ROOT_DIR / 'twiggy_genie.db').as_posix()}"

    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    INPUT_USD_PER_MILLION: float | None = None
    OUTPUT_USD_PER_MILLION: float | None = None
    LLM_PROVIDER: str = "gemini"
    GEMINI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "qwen/qwen3.8-27b"
    GROQ_FALLBACK: bool = False
    GOOGLE_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    LLM_MAX_CONCURRENT_REQUESTS: int = 2
    LLM_COOLDOWN_SECONDS: int = 60
    LLM_MIN_REQUEST_INTERVAL_MS: int = 0
    LLM_REQUEST_TIMEOUT_SECONDS: float = 45.0

    MCP_SERVER_URL: str = "http://localhost:8000/mcp"
    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    CONFIRMATION_TTL_SECONDS: int = 300
    HIGH_VALUE_ORDER_THRESHOLD: int = 2000
    DELIVERY_SPEED_KMH: float = 25.0
    ORDER_SIMULATOR_STEP_SECONDS: int = 15

    WEATHER_API_BASE_URL: str = "https://api.open-meteo.com"

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def effective_gemini_api_key(self) -> str:
        return (self.GEMINI_API_KEY or self.GOOGLE_API_KEY or "").strip().strip('"').strip("'")

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


def get_settings() -> Settings:
    cfg = Settings()
    if cfg.APP_ENV.lower() not in ("development","test") and (
            len(cfg.JWT_SECRET.strip()) < 32 or "change" in cfg.JWT_SECRET.lower()
            or len(set(cfg.JWT_SECRET)) < 12):
        raise RuntimeError("Set a unique random JWT_SECRET of at least 32 characters.")
    if not cfg.JWT_SECRET or cfg.JWT_SECRET.startswith("change-"):
        cfg.JWT_SECRET = _DEV_SECRET
    return cfg
