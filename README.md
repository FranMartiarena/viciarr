# viciarr

**English** · [Español](README.es.md)

A Telegram bot to request movies and series to **Radarr** and **Sonarr** from the chat.
It is for anyone who wants to download and watch movies and series quickly and easily:
on your own, with your family, or with a group of friends who share a library
(Jellyfin, Plex, Emby…).

- `/movie heat` → the options with their posters, numbered → the details → **⬇️ Download**.
- `/series the bear` → all the seasons or just one, with the dates and episodes of each.
  If the series is already there, it only offers what is missing.
- It tells you when something **starts downloading** and when it **is in the library**
  (quality, audio and rating), in the chat where it was requested: group requests are
  announced in the group, and private requests only to that person.
- `/config`: each person chooses their **audio language** (original, or an order such as
  "Latino → English → original") and their **subtitles** (with Bazarr). The quality profile
  can be changed from the chat.
- **Cancel a request** within 3 days, with confirmation.
- Optional: **Bazarr** (tells you when the subtitles you chose arrive),
  **qBittorrent** (episodes download in order), **TVmaze** (data about each season).
- The bot speaks English and Spanish.

> The bot doesn't download anything itself: it asks Radarr/Sonarr, which use your
> indexers and your download client. What is downloaded, and from where, is the
> responsibility of whoever installs it.

---

## What you need

1. **Radarr and/or Sonarr up and running**: with at least one indexer (directly or through
   Prowlarr), a download client and a root folder. If you can search for and download a
   movie from Radarr's web interface, the bot will work.
2. **Docker** with the `docker compose` plugin on the machine where the bot will run
   (it can be the same one as Radarr/Sonarr).
3. A **Telegram** account.

Estimated time: 15 minutes (with the above already working).

### The expected setup

viciarr is only the Telegram part. Everything else has to be in place first:

```
Telegram ──▶ viciarr ──▶ Radarr / Sonarr ──▶ Prowlarr (indexers) ── finds the release
                              │
                              └──▶ qBittorrent ── downloads it
                              │
                              └──▶ moves the file to the library ──▶ Jellyfin / Plex / Emby
                                                         │
                                                Bazarr ──┘ (subtitles, optional)
```

- **Radarr** (movies) and **Sonarr** (series) decide which release to download based on the
  quality profile, hand it to the download client and, when it finishes, move it to the
  library folder.
- **Indexers**: where releases come from. The easiest option is **Prowlarr**, where you add
  them once and it syncs them with Radarr and Sonarr.
- **Download client**: configured in Radarr and in Sonarr (Settings → Download Clients).
  Any client they support works; the bot's episode ordering is only for qBittorrent.
- **Root folder** in Radarr and Sonarr (Settings → Media Management), the same one your
  media server reads.

If you don't have this yet, the [Servarr wiki](https://wiki.servarr.com/) explains how to
install each app, and the [TRaSH guides](https://trash-guides.info/) explain how to
organize folders and profiles.

**What it is tested with**: everything in Docker with the
[linuxserver.io](https://www.linuxserver.io/) images, on the same Docker network as viciarr:
Radarr 7.0, Sonarr 4.0, Prowlarr, qBittorrent 5.3 and Bazarr 1.6, with Jellyfin as the
media server. Older versions of Radarr/Sonarr are not tested; choosing the audio language
needs custom formats (Radarr 4+, Sonarr 4+). It is also not tested with Plex, Emby or
other download clients (the bot doesn't talk to them directly, so they should work).

---

## Step-by-step installation

### 1. Create the bot in Telegram

1. In Telegram, open [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a name (the one people see, for example "Home movies") and a username ending in
   `bot` (for example `our_home_movies_bot`).
3. BotFather replies with a **token** that looks like `1234567890:AAH...`. Copy it: it is
   the bot's password. **Don't share it** (if it leaks, use `/revoke` in BotFather to
   generate a new one).

### 2. Get the API keys

- **Radarr**: Settings → General → Security → **API Key**.
- **Sonarr**: Settings → General → Security → **API Key**.
- (Optional) **Bazarr**: Settings → General → Security → **API Key**.

You can use only Radarr (just movies) or only Sonarr (just series).

### 3. Create the folder and the files

On the machine where the bot will run:

```bash
mkdir -p ~/viciarr && cd ~/viciarr
curl -fsSLO https://raw.githubusercontent.com/FranMartiarena/viciarr/main/docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/FranMartiarena/viciarr/main/.env.example -o .env
chmod 600 .env
```

`chmod 600` makes `.env` readable only by your user, because it holds the token and the
API keys.

### 4. Fill in `.env`

Open `.env` with any editor (`nano .env`) and fill in at least:

```ini
TELEGRAM_TOKEN=1234567890:AAH...      # the token from step 1
RADARR_API_KEY=...                    # step 2
SONARR_API_KEY=...                    # step 2
```

Leave `TELEGRAM_GROUP_ID` and `ALLOWED_USERS` empty for now: you fill them in at step 6.

**The Radarr/Sonarr addresses** (`RADARR_URL`, `SONARR_URL`) depend on where they run:

| Where Radarr/Sonarr run | What to put |
|---|---|
| In Docker, on this same machine | Join viciarr to their network (see below) and use `http://radarr:7878` and `http://sonarr:8989` (the container name). |
| Installed without Docker on this machine, or on another machine in your network | That machine's IP: `http://192.168.1.50:7878`. Don't use `localhost`: inside the container, `localhost` is the container itself. |

To **join viciarr to your containers' network**:

```bash
docker network ls
```

Find the network of your Radarr/Sonarr stack (usually called `folder_default`, for example
`arr_default`). In `docker-compose.yml`, uncomment the `networks` lines and put that name
in `name:`.

### 5. Start the bot

```bash
docker compose up -d
docker compose logs -f
```

The log should show `viciarr started` and a **setup mode** warning: nobody is allowed to
use it yet; it only answers `/id`. Leave the log with `Ctrl+C` (the bot keeps running).

### 6. Decide who can use it

There are two ways, and you can use both at once:

- **A group**: every member of the group can use the bot in the group and in private. Add
  the bot to the group (in the group: Add members → search for the bot's username) and
  send `/id` in the group. The bot replies with the **chat id** (a negative number, like
  `-1001234567890`): put it in `TELEGRAM_GROUP_ID`.
- **Individual people**: each one opens a private chat with the bot, taps **Start** and
  sends `/id`. Put those numbers in `ALLOWED_USERS`, separated by commas:
  `ALLOWED_USERS=11111111,22222222`.

Then restart the bot so it reads the changes:

```bash
docker compose up -d --force-recreate
```

### 7. Try it

Send `/movie heat` (in the group or in private). You should see the numbered posters. Pick
one and tap **⬇️ Download**. In Radarr's web interface the movie shows up as added and
searching. `/help` shows everything the bot does.

---

## Settings from the chat: `/config`

Anyone who can use the bot can change these settings. The bot says who changed what.

**For everyone**
- **Quality profile** for movies and for series: any of the Radarr/Sonarr profiles.
  Overrides `QUALITY_PROFILE`.
- **Announce everything** (if there is a group): also announces in the group what was not
  requested with the bot (for example, something added from Radarr's web interface). Off
  by default.

**For each person** (changed in private; from the group, the "My audio and subtitles"
button sends them to you in private). They are used for what that person requests; if two
people request the same thing, the latest request wins.
- **Audio**: "Original" (the default) is the language it was filmed in, which is what
  almost all releases have. Tap languages to build an order (for example, Latino →
  English): the first one available is downloaded, even if it is larger, and if there is
  none, the original. The languages shown come from `AUDIO_LANGUAGES`.
  Note: many releases don't state their language in the name, so sometimes the original is
  downloaded even if another one exists.
- **Subtitles** (with Bazarr): "Bazarr's default" (the default: the bot doesn't touch
  anything), "No subtitles", or a language from `SUBS_LANGUAGES`. If you choose a language,
  the bot tells you when they arrive.

### What the bot creates in your apps

So you can recognize it and delete it if you stop using the bot:

- **Radarr/Sonarr**, only when someone chooses audio languages: one custom format per
  language (`viciarr: audio Spanish (Latino)`, …) and a copy of your quality profile for
  each order of languages (`HD-1080p · audio Latino>English`). In Radarr, the copy has its
  language set to "Any", because "Original" rejects releases in other languages. Your
  profiles are not modified; the copy is rebuilt on every request to follow the changes in
  your profile.
- **Bazarr**, only when someone chooses a subtitle language that has no profile: a language
  profile `viciarr <code>`. The language has to be enabled in Bazarr → Settings →
  Languages.

---

## Optional extras

### Bazarr (subtitles)
Fill in `BAZARR_URL` and `BAZARR_API_KEY`. Bazarr has to be connected to Radarr/Sonarr.
`SUBS_LANGUAGES` holds the languages that can be chosen in `/config`, with Bazarr's codes
(`es`, `en`, `pt`…). With `es+ea`, the profile looks for both European and Latin American
Spanish.

### qBittorrent (episodes in order)
If a series downloads out of order, the bot reorders the queue so it goes E01, E02…
Fill in `QBITTORRENT_URL`, `QBITTORRENT_USER` and `QBITTORRENT_PASS`, and enable in
qBittorrent: Options → BitTorrent → **Torrent Queueing**.

### TVmaze
Data about each season (episodes, dates, summary) when choosing a series. On by default,
no key needed. To turn it off: `TVMAZE=false`.

---

## All the variables

| Variable | Required | What for |
|---|---|---|
| `TELEGRAM_TOKEN` | yes | Token from @BotFather. |
| `TELEGRAM_GROUP_ID` | one of the two | Group whose members can use the bot. |
| `ALLOWED_USERS` | one of the two | Ids of people (separated by commas) who can use it in private. |
| `LANGUAGE` | no (`es`) | Bot language: `en` or `es` (a file in `locales/`). `.env.example` sets it to `en`; if the variable is missing, the bot speaks Spanish. Commands work in both languages either way. |
| `RADARR_URL` / `RADARR_API_KEY` | at least one app | Radarr (movies). |
| `SONARR_URL` / `SONARR_API_KEY` | at least one app | Sonarr (series). |
| `QUALITY_PROFILE` | no | Quality profile (exact name). Empty = the first one. `/config` overrides it. |
| `RADARR_ROOT` / `SONARR_ROOT` | no | Root folder. Empty = the first one in each app. |
| `NOTIFY_ALL` | no (`false`) | Announce in the group what was not requested with the bot. `/config` overrides it. |
| `AUDIO_LANGUAGES` | no | Audio languages for `/config`, with the Radarr/Sonarr names (`Spanish (Latino),Spanish,English`). |
| `BAZARR_URL` / `BAZARR_API_KEY` | no | Subtitles. |
| `SUBS_LANGUAGES` | no (`es,en`) | Subtitle languages for `/config` (Bazarr codes). |
| `QBITTORRENT_URL` / `_USER` / `_PASS` | no | Order the episode queue. |
| `TVMAZE` | no (`true`) | Season data from TVmaze. |
| `DATA_DIR` | no (`/data`) | Where it keeps its state (in Docker, the `viciarr-data` volume). |

---

## Updating

```bash
cd ~/viciarr
docker compose pull
docker compose up -d
```

Your settings and preferences live in the `viciarr-data` volume and are not lost.

## Troubleshooting

- **The bot doesn't answer at all**: check `docker compose logs -f`. If it says *setup
  mode*, step 6 is missing. If it answers "This bot is private…", that user is neither in
  the group nor in `ALLOWED_USERS`.
- **"I couldn't search (ConnectError)"**: the bot can't reach Radarr/Sonarr. Check the
  addresses from step 4. To test from the container:
  `docker compose exec viciarr python -c "import httpx; print(httpx.get('http://radarr:7878/ping').text)"`.
- **401 Unauthorized** in the log: the API key was copied wrong.
- **The commands don't show up in the group when typing `/`**: close and reopen the chat;
  Telegram takes a while to update the menu.
- **The bot speaks Spanish**: set `LANGUAGE=en` in `.env` and run
  `docker compose up -d --force-recreate`.
- **"First open a private chat with me"**: Telegram doesn't let a bot write to someone who
  never opened a private chat with it. Find the bot, tap **Start** and try again.
- **Private notices don't arrive**: if the person blocked the bot, the notice is lost (it
  stays in the log). Private requests are never announced in the group.
- **It downloaded in the original language even though I chose another**: there was no
  release marked with that language. If one appears later, Radarr/Sonarr will only take it
  if the profile allows upgrades.

## Privacy

The bot stores in `state.json` (`viciarr-data` volume) your settings, each person's
preferences (by their Telegram id) and which chat to notify about each request. It doesn't
send data to any service other than Telegram, your Radarr/Sonarr/Bazarr/qBittorrent and, if
enabled, TVmaze (only the series id).

## Development

```bash
git clone https://github.com/FranMartiarena/viciarr && cd viciarr
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env    # fill it in; DATA_DIR=./data to run it outside Docker
set -a && . ./.env && set +a && DATA_DIR=./data python -m viciarr
```

- The code is in `viciarr/`; the texts, in `locales/<language>.json`. To translate, copy
  `locales/en.json` to your language, translate the values (not the keys) and use
  `LANGUAGE=<language>`. Missing keys are taken from Spanish.
- The design decisions are in [DECISIONES.md](DECISIONES.md) (in Spanish).

## License

[GPL-3.0](LICENSE).
