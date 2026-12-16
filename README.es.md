# viciarr

[English](README.md) · **Español**

Bot de Telegram para pedir películas y series a **Radarr** y **Sonarr** desde el chat.
Es para cualquiera que quiera descargar y ver las películas y series de forma
rápida y fácil: solo o en familia, o con un grupo de amigos que comparten una biblioteca
(Jellyfin, Plex, Emby…).

- `/peli heat` → las opciones con sus pósters numerados → la ficha → **⬇️ Descargar**.
- `/serie the bear` → todas las temporadas o una sola, con fechas y episodios de cada una.
  Si la serie ya está, solo ofrece lo que falta.
- Avisa cuando algo **empieza a descargarse** y cuando **ya está en la biblioteca**
  (calidad, audio y puntaje), en el chat donde se pidió: lo pedido en el grupo se avisa
  en el grupo y lo pedido por privado, solo a esa persona.
- `/config`: cada persona elige su **idioma de audio** (original, o un orden como
  "latino → inglés → original") y sus **subtítulos** (con Bazarr). El perfil de calidad
  se cambia desde el chat.
- **Cancelar pedido** durante 3 días, con confirmación.
- Opcional: **Bazarr** (avisa cuando llegan los subtítulos que elegiste),
  **qBittorrent** (los episodios se descargan en orden), **TVmaze** (datos de cada temporada).

> El bot no descarga nada por su cuenta: le pide a Radarr/Sonarr, que usan tus
> indexadores y tu cliente de descargas. Qué se descarga y de dónde es responsabilidad
> de quien lo instala.

---

## Qué necesitas

1. **Radarr y/o Sonarr funcionando**: con al menos un indexador (directo o con
   Prowlarr), un cliente de descargas y una carpeta raíz. Si desde la web de Radarr
   puedes buscar y descargar una película, el bot va a funcionar.
2. **Docker** con el plugin `docker compose` en la máquina donde va a correr el bot
   (puede ser la misma que Radarr/Sonarr).
3. Una cuenta de **Telegram**.

Tiempo estimado: 15 minutos (con lo anterior ya funcionando).

### El setup esperado

viciarr es solo la parte de Telegram. Todo lo demás tiene que estar armado antes:

```
Telegram ──▶ viciarr ──▶ Radarr / Sonarr ──▶ Prowlarr (indexadores) ── busca la versión
                              │
                              └──▶ qBittorrent ── la descarga
                              │
                              └──▶ mueve el archivo a la biblioteca ──▶ Jellyfin / Plex / Emby
                                                         │
                                                Bazarr ──┘ (subtítulos, opcional)
```

- **Radarr** (películas) y **Sonarr** (series) deciden qué versión bajar según el perfil
  de calidad, se la pasan al cliente de descargas y, cuando termina, la mueven a la
  carpeta de la biblioteca.
- **Indexadores**: de dónde salen las versiones. Lo más cómodo es **Prowlarr**, que los
  carga una vez y los sincroniza con Radarr y Sonarr.
- **Cliente de descargas**: configurado en Radarr y en Sonarr (Settings → Download
  Clients). Cualquiera que soporten sirve; el orden de episodios del bot es solo para
  qBittorrent.
- **Carpeta raíz** en Radarr y Sonarr (Settings → Media Management), la misma que lee
  tu servidor de medios.

Si todavía no tienes esto, la [wiki de Servarr](https://wiki.servarr.com/) explica cómo
instalar cada app, y las [guías de TRaSH](https://trash-guides.info/) explican cómo
organizar carpetas y perfiles.

**Con qué está probado**: todo en Docker con las imágenes de
[linuxserver.io](https://www.linuxserver.io/), en la misma red de Docker que viciarr:
Radarr 7.0, Sonarr 4.0, Prowlarr, qBittorrent 5.3 y Bazarr 1.6, con Jellyfin como
servidor de medios. Versiones más viejas de Radarr/Sonarr no están probadas; la
elección de idioma de audio necesita formatos personalizados (Radarr 4+, Sonarr 4+).
Tampoco está probado con Plex, Emby ni otros clientes de descargas (el bot no les
habla directamente, así que deberían funcionar).

---

## Instalación paso a paso

### 1. Crea el bot en Telegram

1. En Telegram, abre [@BotFather](https://t.me/BotFather) y envía `/newbot`.
2. Elige un nombre (el que se ve, por ejemplo "Películas de casa") y un usuario que
   termine en `bot` (por ejemplo `pelis_de_casa_bot`).
3. BotFather te responde con un **token** parecido a
   `1234567890:AAH...`. Cópialo: es la contraseña del bot. **No lo compartas** (si se
   filtra, en BotFather usa `/revoke` para generar otro).

### 2. Consigue las API keys

- **Radarr**: Settings → General → Security → **API Key**.
- **Sonarr**: Settings → General → Security → **API Key**.
- (Opcional) **Bazarr**: Settings → General → Security → **API Key**.

Puedes usar solo Radarr (solo películas) o solo Sonarr (solo series).

### 3. Crea la carpeta y los archivos

En la máquina donde va a correr el bot:

```bash
mkdir -p ~/viciarr && cd ~/viciarr
curl -fsSLO https://raw.githubusercontent.com/FranMartiarena/viciarr/main/docker-compose.yml
curl -fsSL https://raw.githubusercontent.com/FranMartiarena/viciarr/main/.env.example.es -o .env
chmod 600 .env
```

`chmod 600` hace que solo tu usuario pueda leer `.env`, porque guarda el token y las
API keys.

### 4. Completa `.env`

Abre `.env` con cualquier editor (`nano .env`) y completa como mínimo:

```ini
TELEGRAM_TOKEN=1234567890:AAH...      # el token del paso 1
RADARR_API_KEY=...                    # paso 2
SONARR_API_KEY=...                    # paso 2
```

Deja `TELEGRAM_GROUP_ID` y `ALLOWED_USERS` vacíos por ahora: los completas en el paso 6.

**Las direcciones de Radarr/Sonarr** (`RADARR_URL`, `SONARR_URL`) dependen de dónde corren:

| Dónde corren Radarr/Sonarr | Qué poner |
|---|---|
| En Docker, en esta misma máquina | Une viciarr a su red (ver abajo) y usa `http://radarr:7878` y `http://sonarr:8989` (el nombre del contenedor). |
| Instalados sin Docker en esta máquina, u otra máquina de tu red | La IP de esa máquina: `http://192.168.1.50:7878`. No uses `localhost`: dentro del contenedor, `localhost` es el propio contenedor. |

Para **unir viciarr a la red de tus contenedores**:

```bash
docker network ls
```

Busca la red de tu stack de Radarr/Sonarr (suele llamarse `carpeta_default`, por
ejemplo `arr_default`). En `docker-compose.yml` descomenta las líneas de `networks` y
pon ese nombre en `name:`.

### 5. Arranca el bot

```bash
docker compose up -d
docker compose logs -f
```

En el log tiene que aparecer `viciarr started` y un aviso de **setup mode**: todavía
nadie tiene permiso para usarlo; solo responde `/id`. Sal del log con `Ctrl+C` (el bot
sigue corriendo).

### 6. Decide quién puede usarlo

Hay dos formas, y puedes usar las dos a la vez:

- **Un grupo**: todos los miembros del grupo pueden usar el bot en el grupo y por
  privado. Agrega el bot al grupo (en el grupo: Agregar miembros → busca el usuario del
  bot) y envía `/id` en el grupo. El bot responde el **id del chat** (un número negativo,
  como `-1001234567890`): ponlo en `TELEGRAM_GROUP_ID`.
- **Personas sueltas**: cada una le abre un chat privado al bot, toca **Iniciar** y
  envía `/id`. Pon esos números en `ALLOWED_USERS`, separados por comas:
  `ALLOWED_USERS=11111111,22222222`.

Después reinicia el bot para que lea los cambios:

```bash
docker compose up -d --force-recreate
```

### 7. Pruébalo

Envía `/peli heat` (en el grupo o por privado). Deberías ver los pósters numerados.
Elige una y toca **⬇️ Descargar**. En la web de Radarr la película aparece agregada y
buscando. `/ayuda` muestra todo lo que hace el bot.

---

## Configuración desde el chat: `/config`

Cualquiera que pueda usar el bot puede cambiar estos ajustes. El bot dice quién cambió qué.

**Para todos**
- **Perfil de calidad** de películas y de series: cualquiera de los perfiles de
  Radarr/Sonarr. Manda sobre `QUALITY_PROFILE`.
- **Avisar todo** (si hay grupo): también avisa en el grupo lo que no se pidió con el
  bot (por ejemplo, algo agregado desde la web de Radarr). Viene apagado.

**De cada persona** (se cambian por privado; desde el grupo, el botón "Mi audio y
subtítulos" te los manda al privado). Se usan en lo que pida esa persona; si dos personas
piden lo mismo, vale lo del último pedido.
- **Audio**: "Original" (por defecto) es el idioma en que se filmó, que es lo que traen
  casi todas las versiones. Tocando idiomas armas un orden (por ejemplo, latino →
  inglés): se descarga el primero de la lista que haya, aunque pese más, y si no hay
  ninguno, el original. Los idiomas que aparecen salen de `AUDIO_LANGUAGES`.
  Ojo: muchas versiones no dicen su idioma en el nombre, así que a veces se descarga
  el original aunque exista otra.
- **Subtítulos** (con Bazarr): "Lo que diga Bazarr" (por defecto: el bot no toca nada),
  "Sin subtítulos", o un idioma de `SUBS_LANGUAGES`. Si eliges un idioma, el bot te
  avisa cuando llegan.

### Qué crea el bot en tus apps

Para que puedas reconocerlo y borrarlo si dejas de usarlo:

- **Radarr/Sonarr**, solo cuando alguien elige idiomas de audio: un formato
  personalizado por idioma (`viciarr: audio Spanish (Latino)`, …) y una copia de tu
  perfil de calidad por cada orden de idiomas (`HD-1080p · audio Latino>Inglés`).
  En Radarr, la copia queda con idioma "Any", porque con "Original" rechaza las
  versiones en otro idioma. Tus perfiles no se modifican; la copia se rehace en cada
  pedido para seguir los cambios de tu perfil.
- **Bazarr**, solo cuando alguien elige un idioma de subtítulos que no tiene perfil: un
  perfil de idiomas `viciarr <código>`. El idioma tiene que estar habilitado en
  Bazarr → Settings → Languages.

---

## Opcionales

### Bazarr (subtítulos)
Completa `BAZARR_URL` y `BAZARR_API_KEY`. Bazarr tiene que estar conectado a
Radarr/Sonarr. En `SUBS_LANGUAGES` van los idiomas que se pueden elegir en `/config`,
con los códigos de Bazarr (`es`, `en`, `pt`…). Con `es+ea`, el perfil busca español de
España y latino juntos.

### qBittorrent (episodios en orden)
Si una serie se descarga en desorden, el bot reordena la cola para que vaya E01, E02…
Completa `QBITTORRENT_URL`, `QBITTORRENT_USER` y `QBITTORRENT_PASS`, y activa en
qBittorrent: Opciones → BitTorrent → **Cola de torrents** (*Torrent Queueing*).

### TVmaze
Datos de cada temporada (episodios, fechas, resumen) al elegir una serie. Viene
prendido, no necesita clave. Para apagarlo: `TVMAZE=false`.

---

## Todas las variables

| Variable | Obligatoria | Para qué |
|---|---|---|
| `TELEGRAM_TOKEN` | sí | Token de @BotFather. |
| `TELEGRAM_GROUP_ID` | una de las dos | Grupo cuyos miembros pueden usar el bot. |
| `ALLOWED_USERS` | una de las dos | Ids de personas (separados por comas) que pueden usarlo por privado. |
| `LANGUAGE` | no (`es`) | Idioma del bot: `es` o `en` (un archivo de `locales/`). Con `en`, el menú muestra `/movie`, `/series`, `/downloads` y `/help`; los comandos en los dos idiomas funcionan siempre. |
| `RADARR_URL` / `RADARR_API_KEY` | una app al menos | Radarr (películas). |
| `SONARR_URL` / `SONARR_API_KEY` | una app al menos | Sonarr (series). |
| `QUALITY_PROFILE` | no | Perfil de calidad (nombre exacto). Vacío = el primero. `/config` manda sobre esto. |
| `RADARR_ROOT` / `SONARR_ROOT` | no | Carpeta raíz. Vacío = la primera de cada app. |
| `NOTIFY_ALL` | no (`false`) | Avisar en el grupo lo que no se pidió con el bot. `/config` manda sobre esto. |
| `AUDIO_LANGUAGES` | no | Idiomas de audio para `/config`, con los nombres de Radarr/Sonarr (`Spanish (Latino),Spanish,English`). |
| `BAZARR_URL` / `BAZARR_API_KEY` | no | Subtítulos. |
| `SUBS_LANGUAGES` | no (`es,en`) | Idiomas de subtítulos para `/config` (códigos de Bazarr). |
| `QBITTORRENT_URL` / `_USER` / `_PASS` | no | Ordenar la cola de episodios. |
| `TVMAZE` | no (`true`) | Datos de temporadas desde TVmaze. |
| `DATA_DIR` | no (`/data`) | Dónde guarda su estado (en Docker, el volumen `viciarr-data`). |

---

## Actualizar

```bash
cd ~/viciarr
docker compose pull
docker compose up -d
```

Tus ajustes y preferencias quedan en el volumen `viciarr-data` y no se pierden.

## Problemas frecuentes

- **El bot no responde nada**: mira `docker compose logs -f`. Si dice *setup mode*,
  falta el paso 6. Si responde "Este bot es privado…", ese usuario no está en el grupo
  ni en `ALLOWED_USERS`.
- **"No pude buscar (ConnectError)"**: el bot no llega a Radarr/Sonarr. Revisa las
  direcciones del paso 4. Para probar desde el contenedor:
  `docker compose exec viciarr python -c "import httpx; print(httpx.get('http://radarr:7878/ping').text)"`.
- **401 Unauthorized** en el log: la API key está mal copiada.
- **En el grupo no aparecen los comandos al escribir `/`**: cierra y vuelve a abrir el
  chat; Telegram tarda en actualizar el menú.
- **"Primero ábreme un chat privado"**: Telegram no deja que un bot le escriba a alguien
  que nunca le abrió el privado. Busca el bot, toca **Iniciar** y vuelve a intentarlo.
- **No llegan los avisos por privado**: si la persona bloqueó al bot, el aviso se pierde
  (queda en el log). Lo pedido por privado nunca se anuncia en el grupo.
- **Se descargó en el idioma original aunque elegí otro**: no había ninguna versión
  marcada con ese idioma. Radarr/Sonarr la tomarán si aparece después solo si el
  perfil permite mejoras (*upgrades*).

## Privacidad

El bot guarda en `state.json` (volumen `viciarr-data`) tus ajustes, las preferencias de cada persona (por su
id de Telegram) y a qué chat avisar de cada pedido. No manda datos a ningún servicio
aparte de Telegram, tus Radarr/Sonarr/Bazarr/qBittorrent y, si está prendido, TVmaze
(solo el id de la serie).

## Desarrollo

```bash
git clone https://github.com/FranMartiarena/viciarr && cd viciarr
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cp .env.example.es .env    # complétalo; DATA_DIR=./data para correrlo fuera de Docker
set -a && . ./.env && set +a && DATA_DIR=./data python -m viciarr
```

- Código en `viciarr/`; los textos, en `locales/<idioma>.json`. Para traducir, copia
  `locales/es.json` a tu idioma, traduce los valores (no las claves) y usa
  `LANGUAGE=<idioma>`. Las claves que falten se toman del español.
- Las decisiones de diseño están en [DECISIONES.md](DECISIONES.md).

## Licencia

[GPL-3.0](LICENSE).
