"""Configuration from environment variables (see .env.example)."""

import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    return default if not value else value.lower() in ("1", "true", "yes", "on", "si", "sí")


def _list(name: str, default: str = "") -> list[str]:
    return [x.strip() for x in _env(name, default).split(",") if x.strip()]


def _int_list(name: str) -> set[int]:
    result = set()
    for x in _list(name):
        try:
            result.add(int(x))
        except ValueError:
            raise SystemExit(f"{name}: '{x}' is not a Telegram user id (a number)")
    return result


TELEGRAM_TOKEN = _env("TELEGRAM_TOKEN")
GROUP_ID = int(_env("TELEGRAM_GROUP_ID")) if _env("TELEGRAM_GROUP_ID") else None
ALLOWED_USERS = _int_list("ALLOWED_USERS")
LANGUAGE = _env("LANGUAGE", "es")
DATA_DIR = Path(_env("DATA_DIR", "/data"))

APPS = {
    "movie": {"name": "Radarr", "url": _env("RADARR_URL", "http://radarr:7878").rstrip("/"),
              "key": _env("RADARR_API_KEY"), "root": _env("RADARR_ROOT"), "resource": "movie"},
    "series": {"name": "Sonarr", "url": _env("SONARR_URL", "http://sonarr:8989").rstrip("/"),
               "key": _env("SONARR_API_KEY"), "root": _env("SONARR_ROOT"), "resource": "series"},
}
QUALITY_PROFILE = _env("QUALITY_PROFILE")
NOTIFY_ALL = _bool("NOTIFY_ALL")

# Audio languages offered in /config, with the names Radarr/Sonarr use.
AUDIO_LANGUAGES = _list("AUDIO_LANGUAGES", "Spanish (Latino),Spanish,English")
# Subtitle languages offered in /config: Bazarr codes; "es+ea" = one profile with both.
SUBS_LANGUAGES = _list("SUBS_LANGUAGES", "es,en")

BAZARR_URL = _env("BAZARR_URL", "http://bazarr:6767").rstrip("/")
BAZARR_KEY = _env("BAZARR_API_KEY")

QBIT_URL = _env("QBITTORRENT_URL", "http://qbittorrent:8080").rstrip("/")
QBIT_USER = _env("QBITTORRENT_USER")
QBIT_PASS = _env("QBITTORRENT_PASS")

TVMAZE = _bool("TVMAZE", True)


def enabled_apps() -> list[str]:
    return [kind for kind, app in APPS.items() if app["key"]]


def setup_mode() -> bool:
    """Nobody is allowed yet: the bot only answers /id, to get the numbers for .env."""
    return GROUP_ID is None and not ALLOWED_USERS


def check() -> None:
    """Stops with a clear message when the minimum configuration is missing."""
    problems = []
    if not TELEGRAM_TOKEN:
        problems.append("TELEGRAM_TOKEN is empty (create a bot with @BotFather)")
    if not enabled_apps():
        problems.append("set RADARR_API_KEY and/or SONARR_API_KEY")
    if problems:
        raise SystemExit("viciarr can't start:\n- " + "\n- ".join(problems))
