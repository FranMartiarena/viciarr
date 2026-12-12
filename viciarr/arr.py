"""Radarr (kind "movie") and Sonarr (kind "series"): API, quality profiles and the
per-person audio language profiles.

Audio languages: one custom format per language ("viciarr: audio <language>", with a
Language condition) and, for each chain of languages, a copy of the base quality
profile ("<profile> · audio A>B") that scores them. Scores are geometric (each language
doubles the next one) and the smallest is larger than everything the base profile can
add or subtract, so the language beats size/quality and the first language beats any
combination of the next ones. When no release has those languages, the usual one is
downloaded. The copy is rebuilt from the base profile on every request, so it follows
changes to the base profile.
"""

import copy
import logging

import httpx

from . import settings, store
from .i18n import language_short

log = logging.getLogger("viciarr.arr")

CF_PREFIX = "viciarr: audio "
PROFILE_MARK = " · audio "


async def api(kind: str, method: str, path: str, **kw):
    app = settings.APPS[kind]
    timeout = kw.pop("timeout", 60)
    async with httpx.AsyncClient(base_url=app["url"] + "/api/v3", timeout=timeout,
                                 headers={"X-Api-Key": app["key"]}) as c:
        r = await c.request(method, path, **kw)
        r.raise_for_status()
        return r.json() if r.content else None


# --- quality profile and root folder -----------------------------------------------------------
async def base_profiles(kind: str) -> list[dict]:
    """Quality profiles the user can pick in /config (without viciarr's audio copies)."""
    return [p for p in await api(kind, "GET", "/qualityprofile") if PROFILE_MARK not in p["name"]]


def profile_name(kind: str) -> str:
    """Name chosen in /config, or QUALITY_PROFILE, or "" (= the first one)."""
    return store.get_setting(f"profile_{kind}") or settings.QUALITY_PROFILE


async def profile_id(kind: str, audio: list[str] | None = None) -> int:
    profiles = await api(kind, "GET", "/qualityprofile")
    bases = [p for p in profiles if PROFILE_MARK not in p["name"]]
    if not bases:
        raise RuntimeError(f"{settings.APPS[kind]['name']} has no quality profiles")
    name = profile_name(kind)
    base = next((p for p in bases if p["name"] == name), None)
    if base is None:
        if name:
            log.warning("%s has no quality profile '%s', using '%s'",
                        settings.APPS[kind]["name"], name, bases[0]["name"])
        base = bases[0]
    if not audio:
        return base["id"]
    return await _audio_profile(kind, base, profiles, audio)


async def root_folder(kind: str) -> str:
    app = settings.APPS[kind]
    if app["root"]:
        return app["root"]
    folders = await api(kind, "GET", "/rootfolder")
    if not folders:
        raise RuntimeError(f"{app['name']} has no root folder (Settings → Media Management)")
    return folders[0]["path"]


# --- audio languages ---------------------------------------------------------------------------
async def _language_format(kind: str, language: str) -> int:
    name = CF_PREFIX + language
    for f in await api(kind, "GET", "/customformat"):
        if f["name"] == name:
            return f["id"]
    schema = next(s for s in await api(kind, "GET", "/customformat/schema")
                  if s["implementation"] == "LanguageSpecification")
    ids = {o["name"]: o["value"] for f in schema["fields"] if f["name"] == "value"
           for o in f.get("selectOptions", [])}
    if language not in ids:
        raise RuntimeError(f"{settings.APPS[kind]['name']} doesn't know the language '{language}' "
                           f"(check AUDIO_LANGUAGES)")
    fields = [{"name": f["name"], "value": ids[language] if f["name"] == "value" else f.get("value")}
              for f in schema["fields"]]
    created = await api(kind, "POST", "/customformat", json={
        "name": name, "includeCustomFormatWhenRenaming": False,
        "specifications": [{"name": language, "implementation": "LanguageSpecification",
                            "negate": False, "required": True, "fields": fields}]})
    log.info("created custom format '%s' in %s", name, settings.APPS[kind]["name"])
    return created["id"]


async def _audio_profile(kind: str, base: dict, profiles: list, audio: list[str]) -> int:
    ids = [await _language_format(kind, a) for a in audio]
    unit = sum(abs(f["score"]) for f in base["formatItems"]) + 1
    scores = {fid: unit * 2 ** (len(ids) - 1 - k) for k, fid in enumerate(ids)}
    clone = copy.deepcopy(base)
    clone["name"] = base["name"] + PROFILE_MARK + ">".join(language_short(a) for a in audio)
    clone["formatItems"] = [dict(f, score=scores.get(f["format"], f["score"]))
                            for f in base["formatItems"]]
    present = {f["format"] for f in clone["formatItems"]}
    clone["formatItems"] += [{"format": fid, "name": CF_PREFIX + a, "score": scores[fid]}
                             for a, fid in zip(audio, ids) if fid not in present]
    if "language" in clone:     # Radarr rejects other languages when the profile says "Original"
        clone["language"] = {"id": -1, "name": "Any"}
    existing = next((p for p in profiles if p["name"] == clone["name"]), None)
    if existing:
        clone["id"] = existing["id"]
        await api(kind, "PUT", f"/qualityprofile/{existing['id']}", json=clone)
        return existing["id"]
    clone.pop("id", None)
    created = await api(kind, "POST", "/qualityprofile", json=clone)
    log.info("created quality profile '%s' in %s", clone["name"], settings.APPS[kind]["name"])
    return created["id"]
