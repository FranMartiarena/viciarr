"""qBittorrent (optional): keeps the episodes of each series downloading in order
(E01, E02…) instead of whatever order the torrents were found in."""

import logging

import httpx

from . import arr, settings

log = logging.getLogger("viciarr.qbit")


def enabled() -> bool:
    return bool(settings.QBIT_PASS) and bool(settings.APPS["series"]["key"])


def desired_order(torrents: list, episodes: dict) -> list:
    """Hashes in the queue (priority > 0) in the desired order. Each series keeps its
    place relative to everything else and inside it goes by season/episode.
    episodes: {hash: (series id, season, episode)} from Sonarr's queue."""
    queued = sorted((x for x in torrents if x.get("priority", 0) > 0), key=lambda x: x["priority"])
    groups = {}
    for x in queued:
        h = x["hash"].lower()
        g = ("series", episodes[h][0]) if h in episodes else ("other", h)
        groups.setdefault(g, []).append(x)
    result = []
    for g, items in sorted(groups.items(), key=lambda kv: min(x["priority"] for x in kv[1])):
        if g[0] == "series":
            items = sorted(items, key=lambda x: (episodes[x["hash"].lower()][1:], x["priority"]))
        result += [x["hash"] for x in items]
    return result


async def sort_queue() -> None:
    queue = await arr.api("series", "GET", "/queue", params={"pageSize": 500, "includeEpisode": True})
    episodes = {}
    for it in queue.get("records", []):
        ep, h = it.get("episode") or {}, (it.get("downloadId") or "").lower()
        if h and ep:
            k = (it["seriesId"], ep["seasonNumber"], ep["episodeNumber"])
            episodes[h] = min(episodes.get(h, k), k)        # season packs: their first episode
    if len(episodes) < 2:
        return
    async with httpx.AsyncClient(base_url=settings.QBIT_URL + "/api/v2", timeout=30) as c:
        r = await c.post("/auth/login", data={"username": settings.QBIT_USER, "password": settings.QBIT_PASS})
        r.raise_for_status()
        if r.text.strip() != "Ok.":
            raise RuntimeError("qBittorrent rejected the user/password")
        torrents = (await c.get("/torrents/info")).json()
        current = [x["hash"] for x in sorted((x for x in torrents if x.get("priority", 0) > 0),
                                             key=lambda x: x["priority"])]
        wanted = desired_order(torrents, episodes)
        if wanted == current:
            return
        for h in reversed(wanted):              # each "move to top" leaves the order built
            (await c.post("/torrents/topPrio", data={"hashes": h})).raise_for_status()
        log.info("qBittorrent queue reordered (%d torrents)", len(wanted))
