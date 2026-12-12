"""What has to survive a restart, in DATA_DIR/state.json:

- settings: what was changed with /config for everyone (quality profiles, notify_all).
- prefs:    each person's audio chain and subtitles ({"<user id>": {...}}).
- owners:   where to send the notices of each movie/series requested with the bot
            ({"movie:12": chat id}); the last request wins.
- subs:     subtitles chosen for each request ({"series:3": {"subs": "en",
            "applied": false}}); "applied" = the Bazarr profile is already set.
"""

import json
import logging
import threading

from . import settings

log = logging.getLogger("viciarr.store")

FILE = settings.DATA_DIR / "state.json"
EMPTY = {"settings": {}, "prefs": {}, "owners": {}, "subs": {}}
_lock = threading.Lock()


def _load() -> dict:
    try:
        data = json.loads(FILE.read_text())
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("can't read %s, starting empty", FILE)
        data = {}
    return {k: dict(data.get(k) or {}) for k in EMPTY}


_state = _load()


def save() -> bool:
    """Writes to a temporary file and renames it, so it is never left half written."""
    with _lock:
        try:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(_state, indent=2, ensure_ascii=False))
            tmp.replace(FILE)
            return True
        except OSError:
            log.exception("can't save %s: changes are lost on restart", FILE)
            return False


def section(name: str) -> dict:
    return _state[name]


def key(kind: str, item_id: int) -> str:
    return f"{kind}:{item_id}"


# --- settings for everyone ---------------------------------------------------------------
def get_setting(name: str, default=None):
    return _state["settings"].get(name, default)


def set_setting(name: str, value) -> bool:
    _state["settings"][name] = value
    return save()


# --- each person's preferences -----------------------------------------------------------
def prefs(user_id: int) -> dict:
    p = _state["prefs"].get(str(user_id), {})
    audio = [a for a in p.get("audio", []) if a in settings.AUDIO_LANGUAGES]
    subs = p.get("subs", "bazarr")
    if subs not in ("bazarr", "none") and subs not in settings.SUBS_LANGUAGES:
        subs = "bazarr"
    return {"audio": audio, "subs": subs}


def set_prefs(user_id: int, **changes) -> bool:
    _state["prefs"][str(user_id)] = {**prefs(user_id), **changes}
    return save()


# --- where notices go ----------------------------------------------------------------------
def owner(kind: str, item_id: int) -> int | None:
    return _state["owners"].get(key(kind, item_id))


def set_owner(kind: str, item_id: int, chat_id: int | None) -> None:
    k = key(kind, item_id)
    if chat_id is None:
        if _state["owners"].pop(k, None) is not None:
            save()
    elif _state["owners"].get(k) != chat_id:
        _state["owners"][k] = chat_id
        save()


# --- subtitles chosen per request ------------------------------------------------------------
def set_subs(kind: str, item_id: int, subs: str) -> None:
    """"bazarr" removes the mark: Bazarr's own default applies."""
    k = key(kind, item_id)
    if subs == "bazarr":
        if _state["subs"].pop(k, None) is not None:
            save()
        return
    _state["subs"][k] = {"subs": subs, "applied": False}
    save()


def subs_of(kind: str, item_id: int) -> str:
    return _state["subs"].get(key(kind, item_id), {}).get("subs", "bazarr")


def subs_not_applied() -> list[tuple[str, int, str]]:
    result = []
    for k, v in _state["subs"].items():
        if not v.get("applied"):
            kind, item_id = k.split(":")
            result.append((kind, int(item_id), v["subs"]))
    return result


def mark_subs_applied(kind: str, item_id: int) -> None:
    v = _state["subs"].get(key(kind, item_id))
    if v:
        v["applied"] = True
        save()


def forget(kind: str, item_id: int) -> None:
    """A cancelled request: no more notices nor subtitle profile."""
    k = key(kind, item_id)
    changed = _state["owners"].pop(k, None) is not None
    changed = _state["subs"].pop(k, None) is not None or changed
    if changed:
        save()
