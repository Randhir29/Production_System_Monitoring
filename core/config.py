import os

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ENV_PATH = os.path.join(BASE_DIR, ".env")

#print(BASE_DIR)

class Settings(BaseSettings):
    app_name: str = "Production Analysis System"
    environment: str ="dev"
    database_url: str
    encryption_key: str
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    password_reset_token_expire_minutes: int
    jwt_algorithm: str
    jwt_secret_key: SecretStr
    cookie_secure: bool = False
    smtp_host: str
    smtp_port: int = 587

    smtp_username: str
    smtp_password: SecretStr

    smtp_from_email: str
    smtp_from_name: str = "Application Support"

    smtp_use_tls: bool = True

    frontend_base_url: str

    model_config = SettingsConfigDict(
        env_file=ENV_PATH,
        env_file_encoding="utf-8"
    )

settings = Settings() # type: ignore

#print(f" Loaded Database URL: {settings.database_url}")