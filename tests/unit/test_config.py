from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.core.config import Settings, TechConfig

GOOD = {
    "app_env": "test",
    "auth_mode": "local",
    "central_database_url": "postgresql+psycopg://u@h/db",
    "redis_url": "redis://h:6379/0",
    "jwt_secret_key": "j" * 32,
    "fernet_key": Fernet.generate_key().decode(),
}


def make(**changes: object) -> Settings:
    return Settings(_env_file=None, **{**GOOD, **changes})  # type: ignore[arg-type]


def test_good_settings_start() -> None:
    assert make().secure_cookies is True
    assert make(app_env="development").secure_cookies is False


def test_local_mode_in_production_is_refused() -> None:
    with pytest.raises(ValidationError, match="AUTH_MODE=local"):
        make(app_env="production", auth_mode="local")
    assert make(app_env="production", auth_mode="ldap").auth_mode == "ldap"


@pytest.mark.parametrize(
    "missing", ["app_env", "auth_mode", "central_database_url", "redis_url", "jwt_secret_key", "fernet_key"]
)
def test_missing_variable_is_refused(missing: str, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in GOOD:
        monkeypatch.delenv(name.upper(), raising=False)
    values = {k: v for k, v in GOOD.items() if k != missing}
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_unknown_env_or_mode_is_refused() -> None:
    with pytest.raises(ValidationError):
        make(app_env="staging")
    with pytest.raises(ValidationError):
        make(auth_mode="oauth")


def test_short_jwt_key_is_refused() -> None:
    with pytest.raises(ValidationError, match="32 bytes"):
        make(jwt_secret_key="j" * 31)


def test_invalid_fernet_key_is_refused() -> None:
    with pytest.raises(ValidationError, match="Fernet"):
        make(fernet_key="not-a-key")


def test_central_database_must_be_postgresql() -> None:
    with pytest.raises(ValidationError, match="PostgreSQL"):
        make(central_database_url="mysql+aiomysql://u@h/db")
    assert (
        make(central_database_url="postgresql://u@h/db")
        .central_database_url.get_secret_value()
        .startswith("postgresql+psycopg://")
    )


def test_secrets_do_not_appear_in_repr() -> None:
    text = repr(make())
    assert "j" * 32 not in text and GOOD["fernet_key"] not in text


def test_prodash_toml_is_read(tmp_path: Path) -> None:
    toml = tmp_path / "p.toml"
    toml.write_text(
        '[logging]\nlevel = "WARNING"\n[api]\nworkers = 4\ntrusted_proxies = ["proxy-one"]\n[argon2]\ntime_cost = 2\n'
    )
    tech = TechConfig.from_file(toml)
    assert tech.log_level == "WARNING" and tech.workers == 4
    assert tech.trusted_proxies == ["proxy-one"] and tech.argon2.time_cost == 2
    assert TechConfig.from_file(tmp_path / "missing.toml").workers == 2
