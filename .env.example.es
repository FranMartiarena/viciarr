# Copia este archivo a .env y complétalo (guía paso a paso en README.es.md).

# --- Telegram (obligatorio) ------------------------------------------------------
# Token del bot, lo da @BotFather.
TELEGRAM_TOKEN=
# Quién puede usarlo (al menos uno de los dos). Para saber los números, mándale /id al bot.
# Id del grupo (número negativo): sus miembros lo usan en el grupo y por privado.
TELEGRAM_GROUP_ID=
# Ids de usuarios que pueden usarlo por privado aunque no estén en el grupo, separados por comas.
ALLOWED_USERS=
# Idioma del bot (archivo en locales/): es, en
LANGUAGE=es

# --- Radarr y Sonarr (al menos uno) -----------------------------------------------
# API key: Settings → General → Security → API Key.
RADARR_URL=http://radarr:7878
RADARR_API_KEY=
SONARR_URL=http://sonarr:8989
SONARR_API_KEY=
# Perfil de calidad para los pedidos (nombre exacto). Vacío = el primero. Se cambia desde /config.
QUALITY_PROFILE=
# Carpeta raíz donde van los pedidos. Vacío = la primera configurada en Radarr/Sonarr.
RADARR_ROOT=
SONARR_ROOT=
# Avisar en el grupo también las descargas que no se pidieron con el bot (true/false).
NOTIFY_ALL=false
# Idiomas de audio que cada persona puede poner en orden en /config (nombres de Radarr/Sonarr).
AUDIO_LANGUAGES="Spanish (Latino),Spanish,English"

# --- Bazarr (opcional: subtítulos) ------------------------------------------------
BAZARR_URL=http://bazarr:6767
BAZARR_API_KEY=
# Idiomas de subtítulos que se pueden elegir en /config (códigos de Bazarr; es+ea = los dos juntos).
SUBS_LANGUAGES=es,en

# --- qBittorrent (opcional: que los episodios bajen en orden) -----------------------
QBITTORRENT_URL=http://qbittorrent:8080
QBITTORRENT_USER=
QBITTORRENT_PASS=

# --- Otros ------------------------------------------------------------------------
# Datos de cada temporada desde TVmaze al elegir una serie (true/false).
TVMAZE=true
