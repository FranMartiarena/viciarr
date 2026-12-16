"""Notices: every minute reads Radarr/Sonarr's history and tells the chat where each
movie/series was requested when it starts downloading, when it is ready (quality,
audio, rating) or can't be found, and, with Bazarr, when the chosen subtitles arrive.

- Requested in the group → notices in the group. Requested in private → only to that
  person, also for new episodes later. Nothing is announced in the group about it.
- Downloads not requested with the bot: only with notify_all (/config or NOTIFY_ALL),
  in the group.
- If a private notice can't be delivered (the person blocked the bot) it is dropped and
  only logged.
"""

import logging
import time
from html import escape

from telegram.error import TelegramError
from telegram.ext import ContextTypes

from . import arr, bazarr, qbit, settings, store
from .i18n import season_short, subs_name, t, table

log = logging.getLogger("viciarr.notify")

BATCH_WAIT = 120             # s without new grabs to consider a series batch complete
NO_RELEASE_WAIT = 600        # s after a bot request without any grab: say it is waiting
STALLED = 24 * 3600          # s without news with things half downloaded: partial notice
SUBS_WAIT = 24 * 3600        # s waiting for subtitles before saying they are not there yet


def esc(s) -> str:
    return escape(str(s or ""))


def notify_all() -> bool:
    return bool(store.get_setting("notify_all", settings.NOTIFY_ALL))


def destination(kind: str, item_id) -> int | None:
    chat = store.owner(kind, item_id)
    if chat is not None:
        return chat
    return settings.GROUP_ID if notify_all() and settings.GROUP_ID is not None else None


async def send(context, kind: str, item_id, text: str):
    chat = destination(kind, item_id)
    if chat is None:
        return None
    try:
        return await context.bot.send_message(chat, text, parse_mode="HTML")
    except TelegramError as e:
        if chat == settings.GROUP_ID:
            raise
        log.warning("private notice to %s not delivered (%r)", chat, e)
        return None


# --- batches: one "started downloading" (edited) and one "ready" per movie/series ----------------
def batches(context) -> dict:
    return context.bot_data.setdefault("batches", {})


def new_batch(title: str, from_bot: bool = False) -> dict:
    return {"title": title, "t0": time.time(), "t_grab": 0.0, "t_act": time.time(), "grab": {},
            "imp": set(), "msg": None, "chat": None, "text": "", "from_bot": from_bot}


def batch_for(context, kind: str, item_id: int, title: str, from_bot: bool = False) -> dict:
    return batches(context).setdefault((kind, item_id), new_batch(title, from_bot))


def drop_batch(context, kind: str, item_id: int) -> None:
    batches(context).pop((kind, item_id), None)


def episode_ranges(eps: list) -> str:
    """[(6, 9), (6, 10), (6, 11), (6, 31)] -> 'S6 E09–E11, E31'"""
    by_season = {}
    for s, e in sorted(set(eps)):
        by_season.setdefault(s, []).append(e)
    parts = []
    for s, nums in by_season.items():
        spans, start = [], nums[0]
        for a, b in zip(nums, nums[1:] + [None]):
            if b != a + 1:
                spans.append(f"E{start:02d}" + (f"–E{a:02d}" if a != start else ""))
                start = b
        parts.append(season_short(s) + " " + ", ".join(spans))
    return "; ".join(parts)


def aired(e: dict) -> bool:
    from .requests_flow import aired as _aired
    return _aired(e)


async def waiting_episodes(series_id: int, exclude: set) -> list:
    """Monitored, aired episodes without file that are not downloading."""
    eps = await arr.api("series", "GET", "/episode", params={"seriesId": series_id})
    return [(e["seasonNumber"], e["episodeNumber"]) for e in eps
            if e.get("monitored") and e["seasonNumber"] > 0 and not e.get("hasFile")
            and aired(e) and e["id"] not in exclude]


def gb(n) -> str:
    return f"{(n or 0) / 1e9:.1f} GB"


async def start_text(kind: str, item_id: int, b: dict, queue: set) -> str:
    g = list(b["grab"].values())
    qualities = " / ".join(sorted({x["q"] for x in g if x["q"]}))
    size = sum(x["size"] for x in g)
    detail = f"\n🎞 {esc(qualities)}{' · ' + gb(size) if size else ''}" if qualities or size else ""
    if kind == "movie":
        return t("started_movie", title=esc(b["title"])) + detail
    eps = [x["ep"] for x in g if x["ep"]]
    seasons = ", ".join(season_short(s) for s in sorted({s for s, _ in eps}))
    n = len(b["grab"])
    text = t("started_series", title=esc(b["title"]),
             episodes=t("n_episodes", n=n) if n != 1 else t("one_episode"),
             seasons=f" ({seasons})" if seasons else "") + detail
    waiting = await waiting_episodes(item_id, set(b["grab"]) | b["imp"] | queue)
    if waiting:
        text += "\n" + t("waiting_no_release", episodes=episode_ranges(waiting))
    return text


async def queue_ids(kind: str) -> dict:
    """{movie/series id: {ids in the queue (episodes; for movies, the movie)}}"""
    queue = await arr.api(kind, "GET", "/queue", params={"pageSize": 500})
    result = {}
    for it in queue.get("records", []):
        if kind == "movie" and it.get("movieId"):
            result.setdefault(it["movieId"], set()).add(it["movieId"])
        elif kind == "series" and it.get("seriesId"):
            result.setdefault(it["seriesId"], set()).add(it.get("episodeId"))
    return result


async def read_history(context, kind: str) -> None:
    """Moves new Radarr/Sonarr events into the batches."""
    last = context.bot_data.setdefault("last_event", {})
    params = {"page": 1, "pageSize": 100, "sortKey": "date", "sortDirection": "descending",
              "includeMovie" if kind == "movie" else "includeSeries": True}
    if kind == "series":
        params["includeEpisode"] = True
    records = (await arr.api(kind, "GET", "/history", params=params)).get("records", [])
    top = max((x["id"] for x in records), default=0)
    if kind not in last:            # at start: don't repeat old events
        last[kind] = top
        return
    new = sorted((x for x in records if x["id"] > last[kind]), key=lambda x: x["id"])
    last[kind] = max(last[kind], top)
    for x in new:
        ev = x["eventType"]
        if ev not in ("grabbed", "downloadFolderImported"):
            continue   # downloadFailed: Radarr/Sonarr look for another one by themselves
        item_id = x.get("movieId") if kind == "movie" else x.get("seriesId")
        if destination(kind, item_id) is None:
            continue
        work = x.get("movie") or x.get("series") or {}
        b = batch_for(context, kind, item_id, work.get("title") or x.get("sourceTitle"))
        item = x.get("episodeId") if kind == "series" else item_id
        b["t_act"] = time.time()
        if ev == "grabbed":
            ep = x.get("episode") or {}
            b["grab"][item] = {"q": ((x.get("quality") or {}).get("quality") or {}).get("name", ""),
                               "size": int((x.get("data") or {}).get("size") or 0),
                               "ep": (ep["seasonNumber"], ep["episodeNumber"]) if ep else None}
            b["t_grab"] = time.time()
        else:
            b["imp"].add(item)
            b["grab"].setdefault(item, {"q": "", "size": 0, "ep": None})


# --- "ready" message ----------------------------------------------------------------------------
def file_line(f: dict) -> str:
    """'🎞 Bluray-1080p · x264 · 2.2 GB\n🔊 Audio: English 5.1'"""
    mi = f.get("mediaInfo") or {}
    quality = ((f.get("quality") or {}).get("quality") or {}).get("name", "")
    codec = mi.get("videoCodec") or ""
    if codec and mi.get("videoBitDepth") == 10:
        codec += " 10-bit"
    parts = [x for x in (quality, codec, gb(f.get("size"))) if x]
    names = table("audio_codes")
    langs = [names.get(a.strip().lower(), a.strip()) for a in (mi.get("audioLanguages") or "").split("/") if a.strip()]
    channels = mi.get("audioChannels")
    audio = " + ".join(dict.fromkeys(langs)) or "?"
    if channels:
        audio += f" {channels:g}" if channels != 2 else " " + t("stereo")
    return f"🎞 {' · '.join(parts)}\n" + t("audio_line", audio=esc(audio))


def subs_line(have: int, total: int, chosen: str) -> tuple[str, bool]:
    name = subs_name(chosen)
    if have >= total:
        return t("subs_ready_line", language=name), True
    progress = f" ({have}/{total})" if total > 1 else ""
    return t("subs_searching_line", language=name) + progress, False


async def ready_movie(movie_id: int, chosen: str) -> tuple[str, bool]:
    m = await arr.api("movie", "GET", f"/movie/{movie_id}")
    files = await arr.api("movie", "GET", "/moviefile", params={"movieId": movie_id})
    from .requests_flow import rating
    text = t("ready", title=f"<b>{esc(m['title'])}</b> ({m.get('year')})")
    if rating(m):
        text += f"\n{rating(m)}"
    if files:
        text += "\n" + file_line(files[0])
    return await _with_subs(text, chosen, lambda: bazarr.movie_subs(movie_id), 1)


async def ready_series(series_id: int, ep_ids: list, chosen: str) -> tuple[str, bool]:
    s = await arr.api("series", "GET", f"/series/{series_id}")
    eps = await arr.api("series", "GET", "/episode", params={"seriesId": series_id, "includeEpisodeFile": True})
    eps = [e for e in eps if e["id"] in ep_ids]
    n = len(eps)
    from .requests_flow import rating
    text = t("ready", title=f"<b>{esc(s['title'])}</b>" + (" " + t("n_episodes_paren", n=n) if n > 1 else ""))
    if n == 1:
        e = eps[0]
        text += f"\n{season_short(e['seasonNumber'])}E{e['episodeNumber']:02d} {esc(e.get('title', ''))}"
    if rating(s):
        text += f"\n{rating(s)}"
    f = next((e.get("episodeFile") for e in eps if e.get("episodeFile")), None)
    if f:
        text += "\n" + file_line(f)
    return await _with_subs(text, chosen, lambda: bazarr.episode_subs(ep_ids), len(ep_ids), ep_ids)


async def _with_subs(text: str, chosen: str, fetch, total: int, ep_ids=None) -> tuple[str, bool]:
    """Adds the subtitles line. Returns (text, nothing left to wait for)."""
    if chosen == "none":
        return text + "\n" + t("subs_none_line"), True
    if chosen == "bazarr" or not bazarr.enabled():
        return text, True
    try:
        subs = await fetch()
        if ep_ids is None:
            have = 1 if bazarr.has_language(subs, chosen) else 0
        else:
            have = sum(1 for i in ep_ids if bazarr.has_language(subs.get(i, []), chosen))
    except Exception:
        have = 0
    line, done = subs_line(have, total, chosen)
    return text + "\n" + line, done


async def close_batch(context, kind: str, item_id: int, b: dict, queue: set, partial=False):
    pending = context.bot_data.setdefault("subs_pending", {})
    imp = sorted(i for i in b["imp"] if i)
    chosen = store.subs_of(kind, item_id)
    if kind == "movie":
        if imp:
            text, done = await ready_movie(item_id, chosen)
            if not done:
                pending[("movie", item_id)] = {"t": time.time(), "title": b["title"], "searched": False}
        else:
            text = t("movie_failed", title=esc(b["title"]))
        await send(context, kind, item_id, text)
        return
    if imp:
        text, done = await ready_series(item_id, imp, chosen)
        if not done:
            p = pending.setdefault(("series", item_id), {"t": time.time(), "title": b["title"],
                                                         "searched": False, "eps": []})
            p["eps"] = sorted(set(p["eps"]) | set(imp))
            p["searched"] = False
    else:
        text = t("series_failed", title=esc(b["title"]))
    if partial:
        text += "\n" + t("still_downloading", n=len(queue))
    waiting = await waiting_episodes(item_id, set(imp) | queue)
    if waiting:
        text += "\n" + t("still_waiting", episodes=episode_ranges(waiting))
    await send(context, kind, item_id, text)


async def tick(context: ContextTypes.DEFAULT_TYPE):
    """Every minute: qBittorrent order, history, and the notices that are due."""
    if qbit.enabled():
        try:
            await qbit.sort_queue()
        except Exception as e:
            log.warning("can't sort the qBittorrent queue: %r", e)
    all_batches = batches(context)
    for kind in settings.enabled_apps():
        try:
            await read_history(context, kind)
        except Exception:
            log.warning("can't read %s history", settings.APPS[kind]["name"])
            continue
        mine = [(k, b) for k, b in all_batches.items() if k[0] == kind]
        if not mine:
            continue
        try:
            queue = await queue_ids(kind)
        except Exception:
            log.warning("can't read %s queue", settings.APPS[kind]["name"])
            continue
        now = time.time()
        for (_, item_id), b in mine:
            in_queue = queue.get(item_id, set())
            try:
                if not b["grab"]:              # bot request and nothing found to download
                    if b["from_bot"] and now - b["t0"] > NO_RELEASE_WAIT:
                        await send(context, kind, item_id, t("no_release_yet", title=esc(b["title"])))
                        all_batches.pop((kind, item_id))
                    continue
                complete = kind == "movie" or now - b["t_grab"] > BATCH_WAIT
                if (complete and set(b["grab"]) - b["imp"] or b["msg"]) and not b.get("fixed"):
                    text = await start_text(kind, item_id, b, in_queue)
                    if not b["msg"] and complete:
                        m = await send(context, kind, item_id, text)
                        if m:
                            b["msg"], b["chat"], b["text"] = m.message_id, m.chat_id, text
                        else:
                            b["fixed"] = True   # not delivered: don't retry every minute
                    elif b["msg"] and text != b["text"]:
                        await context.bot.edit_message_text(text, b["chat"], b["msg"], parse_mode="HTML")
                        b["text"] = text
                if not in_queue and now - b["t_grab"] > BATCH_WAIT:
                    await close_batch(context, kind, item_id, b, in_queue)
                    all_batches.pop((kind, item_id))
                elif in_queue and b["imp"] and now - b["t_act"] > STALLED:
                    await close_batch(context, kind, item_id, b, in_queue, partial=True)
                    for i in b["imp"]:                 # what is left stays in this batch
                        b["grab"].pop(i, None)
                    b["imp"], b["t_act"], b["fixed"] = set(), now, True
            except Exception:
                log.exception("notice for %s %s", kind, item_id)


# --- subtitles ------------------------------------------------------------------------------
async def pending_name(kind: str, item_id: int, p: dict) -> str:
    try:
        if kind == "movie":
            m = await arr.api("movie", "GET", f"/movie/{item_id}")
            return f"<b>{esc(m['title'])}</b> ({m.get('year')})"
        eps = await arr.api("series", "GET", "/episode", params={"seriesId": item_id})
        ranges = episode_ranges([(e["seasonNumber"], e["episodeNumber"]) for e in eps if e["id"] in p["eps"]])
        return f"<b>{esc(p['title'])}</b>" + (f" — {ranges}" if ranges else "")
    except Exception:
        return f"<b>{esc(p['title'])}</b>"


async def subs_tick(context: ContextTypes.DEFAULT_TYPE):
    """Every 2 minutes: sets chosen Bazarr profiles, asks Bazarr to search, and tells
    when the chosen subtitles are there."""
    await bazarr.apply_chosen()
    pending = context.bot_data.setdefault("subs_pending", {})
    for (kind, item_id), p in list(pending.items()):
        age = time.time() - p["t"]
        chosen = store.subs_of(kind, item_id)
        if chosen in ("bazarr", "none"):
            pending.pop((kind, item_id))
            continue
        try:
            if not p["searched"] and age > 120:      # Bazarr already got the file
                await bazarr.search_missing(kind, item_id)
                p["searched"] = True
                continue
            if kind == "movie":
                done = bazarr.has_language(await bazarr.movie_subs(item_id), chosen)
                detail = ""
            else:
                subs = await bazarr.episode_subs(p["eps"])
                have = sum(1 for i in p["eps"] if bazarr.has_language(subs.get(i, []), chosen))
                done = have == len(p["eps"])
                detail = " " + t("n_of_episodes", have=have, total=len(p["eps"])) if len(p["eps"]) > 1 else ""
        except Exception:
            log.warning("can't check subtitles of %s %s", kind, item_id)
            continue
        name = await pending_name(kind, item_id, p) if done or age > SUBS_WAIT else ""
        if done:
            await send(context, kind, item_id, t("subs_ready", language=subs_name(chosen), name=name) + detail)
            pending.pop((kind, item_id))
        elif age > SUBS_WAIT:
            await send(context, kind, item_id, t("subs_not_yet", language=subs_name(chosen), name=name) + detail)
            pending.pop((kind, item_id))
