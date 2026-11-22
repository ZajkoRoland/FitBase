from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    google_client_id: str = (
        "137401623780-j7r0vep09glhjbmg23766ah8hloust41.apps.googleusercontent.com"
    )
    cors_origins: str = "http://localhost:8081,http://127.0.0.1:8081,http://localhost:19006"
    # Groq API beállítások (tartalék modell)
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_fallback_models: str = "qwen/qwen3.8-27b,openai/gpt-oss-20b,openai/gpt-oss-120b"
    # Google Gemini beállítások (elsődleges modell)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    gemini_fallback_models: str = "gemini-2.0-flash,gemini-2.0-flash-lite"
    # E-mail küldés beállításai (Renderen HTTPS API javasolt, helyileg SMTP)
    brevo_api_key: str = ""
    resend_api_key: str = ""
    email_from: str = "fitbase.support@gmail.com"
    email_from_name: str = "FitBase Support"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_tls: bool = True
    # Gyakorlatok képei (ha nincs beállítva külső URL, a helyi mappából szolgálja ki)
    media_dir: Path = (
        BACKEND_DIR / "images"
        if (BACKEND_DIR / "images").is_dir()
        else BACKEND_DIR.parent / "Gyakorlatok" / "images"
    )
    media_base_url: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def gemini_fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]

    @property
    def groq_fallback_model_list(self) -> list[str]:
        return [m.strip() for m in self.groq_fallback_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
