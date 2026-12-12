"""Bazarr (optional): sets the subtitle profile each person chose and reads which
subtitles a movie/episode already has."""

import json
import logging

import httpx

from . import settings, store

log = logging.getLogger("viciarr.bazarr")


def enabled() -> bool:
    return bool(settings.BAZARR_KEY)


async def api(method: str, path: str, form: dict | None = None, **params):
    async with httpx.AsyncClient(base_url=settings.BAZARR_URL + "/api", timeout=60,
                                 headers={"X-API-KEY": settings.BAZARR_KEY}) as c:
        r = await c.request(method, path, params=params or None, data=form)
        r.raise_for_status()
        return r.json() if r.content else None


def codes(subs: str) -> list[str]:
    """'es+ea' → ['es', 'ea']"""
    return [c.strip() for c in subs.split("+") if c.strip()]


async def profile_for(subs: str) -> int:
    """Bazarr language profile with exactly those languages; created if missing."""
    wanted = sorted(codes(subs))
    profiles = await api("GET", "/system/languages/profiles")
    for p in profiles:
        if sorted(i["language"] for i in p["items"]) == wanted:
            return p["profileId"]
    enabled_codes = {lang["code2"] for lang in await api("GET", "/system/languages") if lang.get("enabled")}
    missing = [c for c in wanted if c not in enabled_codes]
    if missing:
        raise RuntimeError(f"enable {', '.join(missing)} in Bazarr → Settings → Languages")
    new_id = max((p["profileId"] for p in profiles), default=0) + 1
    profiles.append({
        "profileId": new_id, "name": f"viciarr {subs}", "cutoff": 65535,
        "items": [{"id": k + 1, "language": c, "audio_exclude": "False",
                   "audio_only_include": "False", "hi": "False", "forced": "False"}
                  for k, c in enumerate(codes(subs))],
        "mustContain": [], "mustNotContain": [], "originalFormat": 0, "tag": None})
    await api("POST", "/system/settings", form={"languages-profiles": json.dumps(profiles)})
    log.info("created Bazarr language profile 'viciarr %s'", subs)
    return new_id


def _paths(kind: str) -> tuple[str, str]:
    return ("/movies", "radarrid") if kind == "movie" else ("/series", "seriesid")


async def apply_chosen() -> None:
    """Sets the chosen subtitle profile (or none) on each request. Bazarr only knows a
    movie/series once it has a file, so this is retried until it works."""
    for kind, item_id, subs in store.subs_not_applied():
        path, field = _paths(kind)
        try:
            found = await api("GET", path, **{f"{field}[]": item_id})
            if not found.get("data"):
                continue
            profile = "null" if subs == "none" else str(await profile_for(subs))
            await api("POST", path, form={field: item_id, "profileid": profile})
            store.mark_subs_applied(kind, item_id)
            log.info("Bazarr: %s %s → subtitles %s", kind, item_id, subs)
        except Exception as e:
            log.warning("can't set the subtitle profile of %s %s: %r", kind, item_id, e)


async def search_missing(kind: str, item_id: int) -> None:
    path, field = _paths(kind)
    await api("PATCH", path, **{field: item_id, "action": "search-missing"})


async def movie_subs(radarr_id: int) -> list:
    d = await api("GET", "/movies", **{"radarrid[]": radarr_id})
    return d["data"][0]["subtitles"] if d.get("data") else []


async def episode_subs(ids: list) -> dict:
    d = await api("GET", "/episodes", **{"episodeid[]": ids})
    return {e["sonarrEpisodeId"]: e["subtitles"] for e in d.get("data", [])}


def has_language(subs: list, chosen: str) -> bool:
    present = {s.get("code2") for s in subs if s.get("path") or s.get("embedded_track_id") is not None}
    return bool(present & set(codes(chosen)))
