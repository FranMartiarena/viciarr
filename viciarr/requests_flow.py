"""Searching and requesting.

  /peli <name> [year]   Radarr lookup: options with their posters numbered in one image →
                        card (poster, synopsis, data) with [Download] or [Back]
  /serie <name> [year]  the same with Sonarr: card → [Continue] → all seasons or one →
                        season data (TVmaze) with [Download] or [Back]. If the series is
                        already there, only incomplete seasons are offered.
  /descargas            what is downloading and how much is left

After requesting, the message keeps [Cancel request] for 3 days, with a Yes/No
confirmation. Cancelling removes the download and the movie/series added by the bot.
The request uses the audio language chain and subtitles of whoever asked (/config).
"""

import asyncio
import io
import logging
import re
import secrets
import textwrap
import time
from collections import Counter
from datetime import datetime, timezone
from html import escape

import httpx
from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard, Update
from telegram.ext import ContextTypes

from . import access, arr, settings, store
from .i18n import language_name, season_short, subs_name, t

log = logging.getLogger("viciarr.requests")

MAX_RESULTS = 5
SEARCH_TTL = 30 * 60         # buttons of a search work for 30 minutes
REQUEST_TTL = 3 * 24 * 3600  # "Cancel request" works for 3 days


def esc(s) -> str:
    return escape(str(s or ""))


# --- formatting -------------------------------------------------------------------------------
def poster(r: dict) -> str | None:
    if r.get("remotePoster"):
        return r["remotePoster"]
    for i in r.get("images", []):
        if i.get("coverType") == "poster":
            return i.get("remoteUrl") or i.get("url")
    return None


def runtime(minutes: int | None) -> str:
    if not minutes:
        return ""
    return f"{minutes // 60}h {minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def rating(r: dict) -> str:
    rt = r.get("ratings") or {}
    if "imdb" in rt and rt["imdb"].get("value"):        # Radarr
        return f"⭐ {rt['imdb']['value']:.1f} IMDb"
    if "tmdb" in rt and rt["tmdb"].get("value"):
        return f"⭐ {rt['tmdb']['value']:.1f} TMDb"
    if rt.get("value"):                                   # Sonarr
        return f"⭐ {rt['value']:.1f}"
    return ""


def title_year(r: dict) -> str:
    return f"<b>{esc(r.get('title'))}</b> ({r.get('year') or '?'})"


def card(kind: str, r: dict) -> str:
    line = [runtime(r.get("runtime")) if kind == "movie" else "", rating(r),
            ", ".join(r.get("genres", [])[:3])]
    if kind == "series":
        seasons = len([s for s in r.get("seasons", []) if s.get("seasonNumber", 0) > 0])
        status = {"continuing": t("status_continuing"), "ended": t("status_ended")}.get(r.get("status"), "")
        line = [t("n_seasons", n=seasons) if seasons != 1 else t("one_season"), status,
                r.get("network", "")] + line
    text = f"{title_year(r)}\n{' · '.join(esc(x) for x in line if x)}\n\n"
    room = 1000 - len(text)            # a photo caption takes up to 1024 characters
    overview = r.get("overview") or t("no_overview")
    if len(overview) > room:
        overview = overview[: room - 1].rsplit(" ", 1)[0] + "…"
    return text + esc(overview)


def prefs_line(prefs: dict) -> str:
    """Audio and subtitles used in a request, only when they are not the defaults."""
    if not prefs["audio"] and prefs["subs"] == "bazarr":
        return ""
    return "\n" + t("request_prefs", audio=esc(audio_text(prefs["audio"])), subs=esc(subs_text(prefs["subs"])))


def audio_text(audio: list) -> str:
    if not audio:
        return t("audio_original")
    return " → ".join(language_name(a) for a in audio) + " → " + t("audio_original").lower()


def subs_text(subs: str) -> str:
    if subs == "bazarr":
        return t("subs_bazarr")
    if subs == "none":
        return t("subs_none")
    return subs_name(subs)


# --- searches kept in chat_data ---------------------------------------------------------------
def save_search(context, kind: str, results: list) -> str:
    searches = context.chat_data.setdefault("searches", {})
    now = time.time()
    for k in [k for k, v in searches.items() if now - v["t"] > SEARCH_TTL]:
        searches.pop(k)
    token = secrets.token_hex(3)
    searches[token] = {"t": now, "kind": kind, "results": results, "photo": None}
    return token


def get_search(context, token: str) -> dict | None:
    s = context.chat_data.get("searches", {}).get(token)
    if not s or time.time() - s["t"] > SEARCH_TTL:
        return None
    return s


def get_result(context, token: str, i: int):
    s = get_search(context, token)
    return (s["kind"], s["results"][i]) if s and i < len(s["results"]) else (None, None)


# --- list of options with numbered posters ------------------------------------------------------
POSTER_W, POSTER_H, GAP = 230, 345, 12


async def fetch_posters(urls: list) -> list:
    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
        async def one(u):
            if not u:
                return None
            try:   # TMDB has lighter sizes than the original
                r = await c.get(u.replace("/original/", "/w342/"))
                r.raise_for_status()
                return r.content
            except Exception:
                return None
        return await asyncio.gather(*(one(u) for u in urls))


def collage(images: list, titles: list) -> bytes:
    """One image with the posters side by side and the number of each option."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    n = len(images)
    canvas = Image.new("RGB", (n * POSTER_W + (n + 1) * GAP, POSTER_H + 2 * GAP), (24, 24, 28))
    d = ImageDraw.Draw(canvas)
    number, label = ImageFont.load_default(size=34), ImageFont.load_default(size=22)
    for i, (img, title) in enumerate(zip(images, titles)):
        x, y = GAP + i * (POSTER_W + GAP), GAP
        try:
            p = Image.open(io.BytesIO(img)).convert("RGB")
            canvas.paste(ImageOps.fit(p, (POSTER_W, POSTER_H)), (x, y))
        except Exception:   # no poster: grey box with the title
            d.rectangle([x, y, x + POSTER_W, y + POSTER_H], fill=(62, 62, 70))
            d.multiline_text((x + 14, y + 80), textwrap.fill(title, 17), font=label, fill=(235, 235, 235))
        d.ellipse([x + 8, y + 8, x + 62, y + 62], fill=(229, 57, 53), outline="white", width=3)
        d.text((x + 35, y + 35), str(i + 1), font=number, fill="white", anchor="mm")
    buf = io.BytesIO()
    canvas.save(buf, "JPEG", quality=85)
    return buf.getvalue()


async def send_list(chat, context, token: str) -> None:
    s = get_search(context, token)
    results = s["results"]
    rows = [[Button(f"{i + 1}. {'✅ ' if r.get('id') else ''}{r.get('title')} ({r.get('year') or '?'})"[:60],
                    callback_data=f"v:{token}:{i}")] for i, r in enumerate(results)]
    rows.append([Button(t("btn_cancel"), callback_data="x")])
    keyboard = Keyboard(rows)
    text = t("which_one") + (t("which_one_have") if any(r.get("id") for r in results) else "")
    if s["photo"] is None:          # the first time build the collage; then reuse its file_id
        s["photo"] = False
        try:
            await chat.send_chat_action("upload_photo")
            images = await fetch_posters([poster(r) for r in results])
            if any(images):
                s["photo"] = await asyncio.to_thread(collage, images, [r.get("title") or "?" for r in results])
        except Exception:
            log.exception("collage")
    if s["photo"]:
        try:
            m = await chat.send_photo(s["photo"], caption=text, reply_markup=keyboard)
            s["photo"] = m.photo[-1].file_id
            return
        except Exception:
            log.exception("sending collage")
            s["photo"] = False
    await chat.send_message(text, reply_markup=keyboard)


async def search(update: Update, context: ContextTypes.DEFAULT_TYPE, kind: str) -> None:
    if not await access.check(update, context):
        return
    if not settings.APPS[kind]["key"]:
        await update.effective_message.reply_text(t("app_disabled", app=settings.APPS[kind]["name"]))
        return
    term = " ".join(context.args).strip()
    if not term:
        await update.effective_message.reply_text(t(f"usage_{kind}"), parse_mode="HTML")
        return
    # The lookup goes through Radarr/Sonarr's metadata server (internet), which sometimes
    # hangs for a while: retry once and then give a clear message instead of the raw error.
    results = None
    for attempt in (1, 2):
        try:
            results = await arr.api(kind, "GET", f"/{settings.APPS[kind]['resource']}/lookup",
                                    params={"term": term}, timeout=30)
            break
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            down = isinstance(e, httpx.TransportError) or e.response.status_code >= 500
            log.warning("lookup attempt %s failed: %r", attempt, e)
            if down and attempt == 1:
                await asyncio.sleep(3)
                continue
            await update.effective_message.reply_text(
                t("lookup_down") if down else t("lookup_failed", error=type(e).__name__))
            return
        except Exception as e:
            log.exception("lookup")
            await update.effective_message.reply_text(t("lookup_failed", error=type(e).__name__))
            return
    results = (results or [])[:MAX_RESULTS]
    if not results:
        await update.effective_message.reply_text(t("nothing_found", term=term))
        return
    await send_list(update.effective_chat, context, save_search(context, kind, results))


async def cmd_movie(update, context):
    await search(update, context, "movie")


async def cmd_series(update, context):
    await search(update, context, "series")


# --- card of one option ------------------------------------------------------------------------
async def edit(q, text: str, keyboard=None) -> None:
    """Changes the text of a bot message, photo (caption) or text."""
    if q.message.photo:
        await q.edit_message_caption(caption=text, parse_mode="HTML", reply_markup=keyboard)
    else:
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=keyboard)


def rows_of(buttons: list, per_row: int) -> list:
    return [buttons[k:k + per_row] for k in range(0, len(buttons), per_row)]


def aired(e: dict) -> bool:
    f = e.get("airDateUtc")
    return bool(f) and datetime.fromisoformat(f.replace("Z", "+00:00")) <= datetime.now(timezone.utc)


async def series_state(r: dict) -> tuple[list, Counter]:
    """Series already in Sonarr: seasons with files, and aired episodes still missing."""
    eps = await arr.api("series", "GET", "/episode", params={"seriesId": r["id"]})
    have = sorted({e["seasonNumber"] for e in eps if e.get("hasFile") and e["seasonNumber"] > 0})
    missing = Counter(e["seasonNumber"] for e in eps
                      if e["seasonNumber"] > 0 and not e.get("hasFile") and aired(e))
    return have, missing


async def show(update: Update, context, token: str, i: int):
    q = update.callback_query
    kind, r = get_result(context, token, i)
    if not r:
        await edit(q, t("search_expired"))
        return
    back = Button(t("btn_back"), callback_data=f"b:{token}")
    close = Button(t("btn_cancel"), callback_data="x")
    action = None
    if kind == "movie":
        if r.get("id"):
            extra = "\n\n" + t("movie_have")
        else:
            extra, action = "", f"d:{token}:{i}:all"
    elif not r.get("id"):
        extra, action = "", f"t:{token}:{i}"
    else:
        have, missing = await series_state(r)
        extra = "\n\n" + (t("series_have", seasons=", ".join(season_short(n) for n in have)) if have
                          else t("series_have_waiting"))
        if missing:
            extra += "\n" + t("series_missing", seasons=", ".join(season_short(n) for n in sorted(missing)))
            action = f"t:{token}:{i}"
        else:
            extra += "\n" + t("series_complete_short")
    if action:
        label = t("btn_download") if kind == "movie" else t("btn_continue")
        rows = [[Button(label, callback_data=action)], [back, close]]
    else:
        rows = [[back, Button("OK", callback_data="x")]]
    await q.message.delete()
    text, keyboard = card(kind, r), Keyboard(rows)
    photo = poster(r)
    try:
        if photo:
            await q.message.chat.send_photo(photo, caption=text + extra, parse_mode="HTML", reply_markup=keyboard)
            return
    except Exception:
        log.warning("can't send poster %s", photo)
    await q.message.chat.send_message(text + extra, parse_mode="HTML", reply_markup=keyboard)


async def seasons(update: Update, context, token: str, i: int):
    """Series, after Continue: all seasons or one."""
    q = update.callback_query
    kind, r = get_result(context, token, i)
    if not r:
        await edit(q, t("search_expired"))
        return
    if not r.get("id"):
        nums = sorted(s["seasonNumber"] for s in r.get("seasons", []) if s.get("seasonNumber", 0) > 0)
        rows = [[Button(t("btn_all_seasons"), callback_data=f"u:{token}:{i}:all")]]
        if len(nums) > 1:
            rows += rows_of([Button(season_short(n), callback_data=f"u:{token}:{i}:s{n}") for n in nums], 5)
        question = t("pick_season")
    else:
        _, missing = await series_state(r)
        if not missing:
            await edit(q, card(kind, r) + "\n\n" + t("series_complete"))
            return
        rows = rows_of([Button(t("btn_season_missing", n=n, k=k), callback_data=f"u:{token}:{i}:s{n}")
                        for n, k in sorted(missing.items())], 2)
        if len(missing) > 1:
            rows.insert(0, [Button(t("btn_all_missing"), callback_data=f"u:{token}:{i}:all")])
        question = t("pick_missing_season")
    rows.append([Button(t("btn_back"), callback_data=f"v:{token}:{i}"), Button(t("btn_cancel"), callback_data="x")])
    await edit(q, f"{title_year(r)}\n\n{question}", Keyboard(rows))


async def tvmaze_seasons(context, token: str, r: dict) -> dict:
    """{number: TVmaze data} (episodes, dates, summary). Cached with the search."""
    s = get_search(context, token)
    cache = s.setdefault("tvmaze", {})
    show_id = r.get("tvMazeId")
    if not settings.TVMAZE or not show_id:
        return {}
    if show_id not in cache:
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                res = await c.get(f"https://api.tvmaze.com/shows/{show_id}/seasons")
                res.raise_for_status()
                cache[show_id] = {x["number"]: x for x in res.json() if x.get("number")}
        except Exception as e:
            log.warning("tvmaze %s: %r", show_id, e)
            return {}
    return cache[show_id]


def day(s: str | None) -> str:
    return t("date", y=s[:4], m=s[5:7], d=s[8:10]) if s and len(s) >= 10 else ""


def strip_html(s: str | None) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


async def season_info(update: Update, context, token: str, i: int, mode: str):
    """Data of the chosen season (or all) with Download and Back."""
    q = update.callback_query
    kind, r = get_result(context, token, i)
    if not r:
        await edit(q, t("search_expired"))
        return
    tv = await tvmaze_seasons(context, token, r)
    eps = await arr.api("series", "GET", "/episode", params={"seriesId": r["id"]}) if r.get("id") else []
    head = title_year(r)
    lines = []
    if mode == "all":
        nums = sorted(s["seasonNumber"] for s in r.get("seasons", []) if s.get("seasonNumber", 0) > 0)
        if r.get("id"):
            _, missing = await series_state(r)
            head += " — " + t("all_missing")
            lines.append(t("missing_episodes", n=sum(missing.values()),
                           seasons=", ".join(f"{season_short(n)} ({k})" for n, k in sorted(missing.items()))))
        else:
            head += " — " + t("all_seasons")
            total = sum(tv[n].get("episodeOrder") or 0 for n in nums if n in tv)
            years = [tv[n]["premiereDate"][:4] for n in nums if tv.get(n, {}).get("premiereDate")]
            data = [t("n_seasons", n=len(nums)) if len(nums) != 1 else t("one_season")]
            if total:
                data.append(t("n_episodes", n=total))
            if years:
                data.append(years[0] if years[0] == years[-1] else f"{years[0]}–{years[-1]}")
            lines.append(" · ".join(data))
            lines.append(t("new_seasons_too"))
    else:
        n = int(mode[1:])
        x = tv.get(n, {})
        head += " — " + t("season_n", n=n)
        data = []
        from_sonarr = [e for e in eps if e["seasonNumber"] == n]
        total = x.get("episodeOrder") or len(from_sonarr)
        if total:
            data.append(t("n_episodes", n=total))
        start, end = day(x.get("premiereDate")), day(x.get("endDate"))
        if start:
            data.append(start if start == end or not end else f"{start} – {end}")
        if data:
            lines.append(" · ".join(data))
        if from_sonarr:
            lines.append(t("in_library_of", have=sum(1 for e in from_sonarr if e.get("hasFile")),
                           total=len(from_sonarr)))
        summary = strip_html(x.get("summary"))
        if summary:
            lines.append("\n" + esc(summary[:600] + ("…" if len(summary) > 600 else "")))
    keyboard = Keyboard([
        [Button(t("btn_download"), callback_data=f"d:{token}:{i}:{mode}")],
        [Button(t("btn_back"), callback_data=f"t:{token}:{i}"), Button(t("btn_cancel"), callback_data="x")]])
    await edit(q, head + "\n\n" + "\n".join(lines), keyboard)


async def back_to_list(update: Update, context, token: str):
    q = update.callback_query
    if not get_search(context, token):
        await edit(q, t("search_expired"))
        return
    await q.message.delete()
    await send_list(q.message.chat, context, token)


# --- request and cancel --------------------------------------------------------------------------
def save_request(context, request: dict) -> str:
    requests = context.chat_data.setdefault("requests", {})
    now = time.time()
    for k in [k for k, v in requests.items() if now - v["t"] > REQUEST_TTL]:
        requests.pop(k)
    token = secrets.token_hex(3)
    requests[token] = dict(request, t=now)
    return token


async def request_episodes(r: dict, mode: str, profile: int) -> dict | None:
    """Series already in Sonarr: monitor and search only the missing episodes. The series
    moves to the quality profile (audio) of whoever asks: the last request wins."""
    sid = r["id"]
    eps = await arr.api("series", "GET", "/episode", params={"seriesId": sid})
    ids = [e["id"] for e in eps if e["seasonNumber"] > 0 and not e.get("hasFile")
           and (mode == "all" or f"s{e['seasonNumber']}" == mode)]
    if not ids:
        return None
    series = await arr.api("series", "GET", f"/series/{sid}")
    was_monitored = series["monitored"]
    if not was_monitored or series["qualityProfileId"] != profile:
        series["monitored"] = True
        series["qualityProfileId"] = profile
        await arr.api("series", "PUT", f"/series/{sid}", json=series)
    await arr.api("series", "PUT", "/episode/monitor", json={"episodeIds": ids, "monitored": True})
    await arr.api("series", "POST", "/command", json={"name": "EpisodeSearch", "episodeIds": ids})
    return {"kind": "series", "id": sid, "new": False, "episodes": ids, "was_monitored": was_monitored}


def cancel_keyboard(token: str) -> Keyboard:
    return Keyboard([[Button(t("btn_cancel_request"), callback_data=f"c:{token}")]])


async def request(update: Update, context, token: str, i: int, mode: str):
    from . import notify
    q = update.callback_query
    kind, r = get_result(context, token, i)
    if not r:
        await edit(q, t("search_expired"))
        return
    who = update.effective_user.first_name if update.effective_user else "?"
    prefs = store.prefs(update.effective_user.id) if update.effective_user else {"audio": [], "subs": "bazarr"}
    name = f"{r.get('title')} ({r.get('year')})"
    what = " — " + t("season_n", n=mode[1:]) if mode.startswith("s") else ""
    try:
        profile = await arr.profile_id(kind, prefs["audio"])
        if kind == "series" and r.get("id"):
            req = await request_episodes(r, mode, profile)
            if not req:
                await edit(q, f"<b>{esc(name)}</b>\n" + t("nothing_missing"))
                return
        else:
            data = dict(r, qualityProfileId=profile, rootFolderPath=await arr.root_folder(kind), monitored=True)
            if kind == "movie":
                data.update(minimumAvailability="released",
                            addOptions={"searchForMovie": True, "monitor": "movieOnly"})
            elif mode == "all":
                data.update(seasonFolder=True, monitorNewItems="all",
                            addOptions={"searchForMissingEpisodes": True, "monitor": "all"})
            else:   # one season: without "monitor", Sonarr follows seasons[].monitored
                data.update(seasonFolder=True, monitorNewItems="none",
                            seasons=[dict(s, monitored=f"s{s['seasonNumber']}" == mode) for s in r.get("seasons", [])],
                            addOptions={"searchForMissingEpisodes": True})
            created = await arr.api(kind, "POST", f"/{settings.APPS[kind]['resource']}", json=data)
            req = {"kind": kind, "id": created["id"], "new": True}
    except httpx.HTTPStatusError as e:
        log.warning("request failed: %s", e.response.text[:300])
        await edit(q, f"<b>{esc(name)}</b>\n" + t("request_failed"))
        return
    notify.batch_for(context, kind, req["id"], r.get("title"), from_bot=True)
    req.update(name=name + what, msg=q.message.message_id, photo=bool(q.message.photo))
    rtoken = save_request(context, req)
    store.set_owner(kind, req["id"], update.effective_chat.id)
    store.set_subs(kind, req["id"], prefs["subs"])
    log.info("%s requested %s %s%s%s", who, kind, name, what, " (private)" if access.is_private(update) else "")
    await edit(q, f"<b>{esc(name)}</b>{esc(what)}\n" + t("requested_by", who=esc(who)) + prefs_line(prefs),
               cancel_keyboard(rtoken))


async def ask_cancel(update: Update, context, token: str):
    """Cancel request: the same message turns into Are you sure? Yes / No."""
    q = update.callback_query
    if not context.chat_data.get("requests", {}).get(token):
        await edit(q, t("cannot_cancel"))
        return
    await q.edit_message_reply_markup(Keyboard([
        [Button(t("btn_cancel_yes"), callback_data=f"cs:{token}")],
        [Button(t("btn_cancel_no"), callback_data=f"cn:{token}")]]))


async def keep_request(update: Update, context, token: str):
    q = update.callback_query
    if context.chat_data.get("requests", {}).get(token):
        await q.edit_message_reply_markup(cancel_keyboard(token))
    else:
        await q.edit_message_reply_markup(None)


def iso_ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


async def undo(req: dict) -> str:
    """Removes the download from the client and the movie/series from Radarr/Sonarr.
    Files are deleted only if all of them were downloaded after the request."""
    kind, rid = req["kind"], req["id"]
    field = "movieId" if kind == "movie" else "seriesId"
    queue = await arr.api(kind, "GET", "/queue", params={"pageSize": 500})
    for it in queue.get("records", []):
        if it.get(field) == rid and (req["new"] or it.get("episodeId") in req["episodes"]):
            await arr.api(kind, "DELETE", f"/queue/{it['id']}", params={"removeFromClient": "true", "blocklist": "false"})
    if req["new"]:
        if kind == "movie":
            m = await arr.api(kind, "GET", f"/movie/{rid}")
            files = [m["movieFile"]] if m.get("movieFile") else []
        else:
            files = await arr.api(kind, "GET", "/episodefile", params={"seriesId": rid})
        only_ours = all(iso_ts(f["dateAdded"]) >= req["t"] - 60 for f in files)
        await arr.api(kind, "DELETE", f"/{settings.APPS[kind]['resource']}/{rid}",
                      params={"deleteFiles": str(only_ours).lower(), "addImportExclusion": "false"})
        return ""
    await arr.api(kind, "PUT", "/episode/monitor", json={"episodeIds": req["episodes"], "monitored": False})
    if not req["was_monitored"]:
        series = await arr.api(kind, "GET", f"/series/{rid}")
        series["monitored"] = False
        await arr.api(kind, "PUT", f"/series/{rid}", json=series)
    return "\n" + t("cancel_keeps_episodes")


async def confirm_cancel(update: Update, context, token: str):
    from . import notify
    q = update.callback_query
    req = context.chat_data.get("requests", {}).get(token)
    if not req:
        await edit(q, t("already_cancelled"))
        return
    who = update.effective_user.first_name if update.effective_user else "?"
    try:
        note = await undo(req)
    except Exception:
        log.exception("cancelling %s", req["name"])
        await q.message.reply_text(t("cancel_failed"))
        await q.edit_message_reply_markup(cancel_keyboard(token))
        return
    context.chat_data["requests"].pop(token, None)
    notify.drop_batch(context, req["kind"], req["id"])
    if req["new"]:
        store.forget(req["kind"], req["id"])
    log.info("%s cancelled %s", who, req["name"])
    await edit(q, f"<b>{esc(req['name'])}</b>\n" + t("cancelled_by", who=esc(who)) + note)


# --- /descargas ----------------------------------------------------------------------------------
def bar(pct: float) -> str:
    full = round(pct / 10)
    return "▓" * full + "░" * (10 - full)


async def cmd_downloads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await access.check(update, context):
        return
    lines = []
    for kind in settings.enabled_apps():
        try:
            queue = await arr.api(kind, "GET", "/queue", params={
                "pageSize": 50, "includeMovie" if kind == "movie" else "includeSeries": True})
        except Exception:
            lines.append(t("app_not_responding", app=settings.APPS[kind]["name"]))
            continue
        seen = {}
        for it in queue.get("records", []):
            title = (it.get("movie") or it.get("series") or {}).get("title") or it.get("title")
            size, left = it.get("size") or 0, it.get("sizeleft") or 0
            pct = 100 * (size - left) / size if size else 0
            v = seen.setdefault(title, {"pct": [], "eta": it.get("timeleft"), "n": 0})
            v["pct"].append(pct)
            v["n"] += 1
        for title, v in seen.items():
            pct = sum(v["pct"]) / len(v["pct"])
            eps = " " + t("n_episodes_paren", n=v["n"]) if v["n"] > 1 else ""
            eta = " · " + t("time_left", eta=v["eta"]) if v["eta"] else ""
            lines.append(f"<b>{esc(title)}</b>{eps}\n{bar(pct)} {pct:.0f}%{esc(eta)}")
    await update.effective_message.reply_text("\n\n".join(lines) if lines else t("nothing_downloading"),
                                              parse_mode="HTML")


# --- buttons ---------------------------------------------------------------------------------------
async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q or not await access.allowed(update, context):
        return
    await q.answer()
    parts = (q.data or "").split(":")
    try:
        if parts[0] == "x":
            await q.message.delete()
        elif parts[0] == "v":
            await show(update, context, parts[1], int(parts[2]))
        elif parts[0] == "b":
            await back_to_list(update, context, parts[1])
        elif parts[0] == "t":
            await seasons(update, context, parts[1], int(parts[2]))
        elif parts[0] == "u":
            await season_info(update, context, parts[1], int(parts[2]), parts[3])
        elif parts[0] == "d":
            await request(update, context, parts[1], int(parts[2]), parts[3])
        elif parts[0] == "c":
            await ask_cancel(update, context, parts[1])
        elif parts[0] == "cs":
            await confirm_cancel(update, context, parts[1])
        elif parts[0] == "cn":
            await keep_request(update, context, parts[1])
    except Exception:
        log.exception("button %s", q.data)
        await q.message.chat.send_message(t("something_failed"))
