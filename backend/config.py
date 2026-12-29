from pathlib import Path

from starlette.config import Config

_file = Path(__file__).resolve().parents[1] / ".env"
_env = Config(_file if _file.is_file() else None, encoding="utf-8-sig")

HOST = _env("HOST", default="127.0.0.1").strip()
PORT = _env("PORT", cast=int, default=8000)
DEBUG = _env("DEBUG", cast=bool, default=True)
FFMPEG_PATH = _env("FFMPEG_PATH", default="").strip()

if not HOST:
    raise ValueError("HOST cannot be empty")
if not 1 <= PORT <= 65535:
    raise ValueError("PORT must be between 1 and 65535")
