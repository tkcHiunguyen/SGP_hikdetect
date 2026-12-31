from pathlib import Path

from starlette.config import Config

_file = Path(__file__).resolve().parents[1] / ".env"
_env = Config(_file if _file.is_file() else None, encoding="utf-8-sig")

HOST = _env("HOST", default="127.0.0.1").strip()
PORT = _env("PORT", cast=int, default=8000)
DEBUG = _env("DEBUG", cast=bool, default=True)
FFMPEG_PATH = _env("FFMPEG_PATH", default="").strip()

DB_HOST = _env("DB_HOST", default="127.0.0.1").strip()
DB_PORT = _env("DB_PORT", cast=int, default=3306)
DB_USER = _env("DB_USER", default="").strip()
DB_PASSWORD = _env("DB_PASSWORD", default="")
DB_NAME = _env("DB_NAME", default="").strip()
DB_POOL_SIZE = _env("DB_POOL_SIZE", cast=int, default=5)
DB_MAX_OVERFLOW = _env("DB_MAX_OVERFLOW", cast=int, default=10)
DB_CONNECT_TIMEOUT = _env("DB_CONNECT_TIMEOUT", cast=int, default=5)

if not HOST:
    raise ValueError("HOST cannot be empty")
if not 1 <= PORT <= 65535:
    raise ValueError("PORT must be between 1 and 65535")
if not DB_HOST:
    raise ValueError("DB_HOST cannot be empty")
if not 1 <= DB_PORT <= 65535:
    raise ValueError("DB_PORT must be between 1 and 65535")
if DB_POOL_SIZE < 1:
    raise ValueError("DB_POOL_SIZE must be at least 1")
if DB_MAX_OVERFLOW < 0:
    raise ValueError("DB_MAX_OVERFLOW cannot be negative")
if DB_CONNECT_TIMEOUT < 1:
    raise ValueError("DB_CONNECT_TIMEOUT must be at least 1")
