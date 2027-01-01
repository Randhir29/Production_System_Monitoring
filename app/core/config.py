"""Configuration and unsafe-start refusal (agent.md 17.2, 13.1).

Secrets and mode switches come from the environment. Non-secret technical values come from
prodash.toml. Anything an administrator changes at run time lives in app_settings (modules/settings).
"""

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from cryptography.fernet import Fernet
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.security import Argon2Params


class TechConfig(BaseModel):
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    pool_size: int = Field(default=5, ge=1)
    max_overflow: int = Field(default=10, ge=0)
    connect_timeout_seconds: int = Field(default=10, ge=1)
    pool_timeout_seconds: int = Field(default=10, ge=1)
    workers: int = Field(default=2, ge=1)
    trusted_proxies: list[str] = Field(default_factory=list)
    cors_origins: list[str] = Field(default_factory=list)
    attachment_dir: str = "/data/attachments"
    archive_dir: str = "/data/archive"
    argon2: Argon2Params = Field(default_factory=Argon2Params)

    @classmethod
    def from_file(cls, path: Path) -> Self:
        if not path.is_file():
            return cls()
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        db, api = raw.get("database", {}), raw.get("api", {})
        argon = raw.get("argon2", {})
        return cls(
            log_level=raw.get("logging", {}).get("level", "INFO"),
            pool_size=db.get("pool_size", 5),
            max_overflow=db.get("max_overflow", 10),
            connect_timeout_seconds=db.get("connect_timeout_seconds", 10),
            pool_timeout_seconds=db.get("pool_timeout_seconds", 10),
            workers=api.get("workers", 2),
            trusted_proxies=api.get("trusted_proxies", []),
            cors_origins=api.get("cors_origins", []),
            attachment_dir=api.get("attachment_dir", "/data/attachments"),
            archive_dir=api.get("archive_dir", "/data/archive"),
            argon2=Argon2Params(**argon),
        )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: Literal["development", "test", "production"]
    auth_mode: Literal["local", "ldap"]
    central_database_url: SecretStr
    redis_url: SecretStr
    jwt_secret_key: SecretStr
    fernet_key: SecretStr
    ldap_client_id: str | None = None
    ldap_client_secret: SecretStr | None = None
    ldap_token_url: str | None = None
    ldap_auth_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    sentry_dsn: str | None = None
    prodash_config: str = "deploy/config/prodash.toml"
    tech: TechConfig = Field(default_factory=TechConfig)

    @field_validator("central_database_url")
    @classmethod
    def _postgres_only(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value()
        if not url.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("CENTRAL_DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://)")
        if url.startswith("postgresql://"):
            return SecretStr("postgresql+psycopg://" + url.removeprefix("postgresql://"))
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def _jwt_length(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 bytes")
        return value

    @field_validator("fernet_key")
    @classmethod
    def _fernet_valid(cls, value: SecretStr) -> SecretStr:
        try:
            Fernet(value.get_secret_value().encode())
        except (ValueError, TypeError) as exc:
            raise ValueError("FERNET_KEY is not a valid Fernet key") from exc
        return value

    @model_validator(mode="after")
    def _safe_start(self) -> Self:
        if self.auth_mode == "local" and self.app_env == "production":
            raise ValueError("AUTH_MODE=local is not allowed when APP_ENV=production")
        self.tech = TechConfig.from_file(Path(self.prodash_config))
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.app_env != "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
