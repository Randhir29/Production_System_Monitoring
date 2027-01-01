"""CLAUDE.md rules 2 and 3: the API process must never load a plant driver or the sync worker."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = (
    "import sys, os\n"
    "sys.path.insert(0, os.environ['REPO_ROOT'])\n"
    "from cryptography.fernet import Fernet\n"
    "os.environ.update(APP_ENV='test', AUTH_MODE='local', REDIS_URL='redis://localhost:1/0',\n"
    "  CENTRAL_DATABASE_URL='postgresql+psycopg://u@h/d', JWT_SECRET_KEY='j'*40,\n"
    "  FERNET_KEY=Fernet.generate_key().decode())\n"
    "from app.main import create_app\n"
    "create_app()\n"
    "bad = [m for m in ('aiomysql', 'prodash_sync') if m in sys.modules]\n"
    "raise SystemExit(','.join(bad) if bad else 0)\n"
)


def test_api_does_not_import_plant_drivers_or_sync() -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-c", CODE],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "REPO_ROOT": str(ROOT)},
    )  # noqa: S603
    assert result.returncode == 0, result.stderr or result.stdout
