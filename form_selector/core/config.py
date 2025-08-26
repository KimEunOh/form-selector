from __future__ import annotations

import os
from functools import lru_cache
from dotenv import load_dotenv
from typing import List


ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
# .env를 모듈 임포트 시 로드하여 import 순서 문제를 방지 (override=False: OS 변수 우선)
load_dotenv(dotenv_path=ENV_PATH, override=False)


class Settings:
    """Application settings loaded from environment at instantiation time."""

    def __init__(self) -> None:
        # Core endpoints and toggles
        self.FORM_TEMPLATE_BASE_URL: str = os.getenv(
            "FORM_TEMPLATE_BASE_URL", "https://dev-system.ntoday.kr"
        )
        self.SUBMIT_API_BASE_URL: str = os.getenv(
            "SUBMIT_API_BASE_URL", "https://dev-eform.ntoday.kr"
        )
        self.APPROVAL_API_BASE_URL: str = os.getenv(
            "APPROVAL_API_BASE_URL", "https://dev-api.ntoday.kr/api/v1/epaper"
        )

        # Optional registry configuration (future use)
        self.FORM_TEMPLATES_CONFIG_URL: str = os.getenv("FORM_TEMPLATES_CONFIG_URL", "")
        self.FORM_TEMPLATES_CONFIG_PATH: str = os.getenv(
            "FORM_TEMPLATES_CONFIG_PATH", "config/forms.json"
        )
        try:
            self.FORM_TEMPLATES_CACHE_TTL: int = int(
                os.getenv("FORM_TEMPLATES_CACHE_TTL", "300")
            )
        except ValueError:
            self.FORM_TEMPLATES_CACHE_TTL = 300

        # Feature flags
        self.ENABLE_LOCAL_TEMPLATES: bool = (
            os.getenv("ENABLE_LOCAL_TEMPLATES", "false").lower() == "true"
        )
        self.ENABLE_LOCAL_PUBLISHING_ROUTES: bool = (
            os.getenv("ENABLE_LOCAL_PUBLISHING_ROUTES", "false").lower() == "true"
        )

        # CORS
        self.ALLOWED_CORS_ORIGINS: str = os.getenv(
            "ALLOWED_CORS_ORIGINS",
            "https://dev-system.ntoday.kr, https://dev-eform.ntoday.kr, null",
        )

        # Session / Auth
        self.SESSION_SECRET_KEY: str = os.getenv(
            "SESSION_SECRET_KEY", "dev-insecure-secret-change-me"
        )
        try:
            self.SESSION_TTL_SECONDS: int = int(
                os.getenv("SESSION_TTL_SECONDS", "86400")
            )  # default: 24h
        except ValueError:
            self.SESSION_TTL_SECONDS = 86400
        self.SESSION_COOKIE_NAME: str = os.getenv(
            "SESSION_COOKIE_NAME", "eform_session"
        )
        self.SESSION_COOKIE_SECURE: bool = (
            os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
        )
        # Lax | Strict | None
        _same_site = os.getenv("SESSION_COOKIE_SAMESITE", "Lax").strip()
        self.SESSION_COOKIE_SAMESITE: str = (
            _same_site if _same_site in ("Lax", "Strict", "None") else "Lax"
        )
        # Optional domain; empty means default host-only
        self.SESSION_COOKIE_DOMAIN: str = os.getenv("SESSION_COOKIE_DOMAIN", "")

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_CORS_ORIGINS.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
