# viciarr — decisiones de diseño

Decisiones tomadas por el dueño del proyecto (2026-12-12). Antes de cambiar algo de
esto, consultarlo.

## Alcance
- Solo pedir películas y series a Radarr/Sonarr desde Telegram: nada de otras
  funciones (alarmas, recordatorios, etc.).
- Licencia GPL-3.0. Repo en GitHub; imagen Docker publicada en GHCR con GitHub
  Actions (`ghcr.io/<usuario>/viciarr`). Commits con usuario de GitHub + email
  noreply (el usuario lo da al subir).

## Idioma
- Textos del bot en un JSON por idioma (`locales/es.json`, …). Primero español
  neutro (tú). El idioma se elige con `LANGUAGE`.
- Español e inglés (inglés agregado el 2026-12-16, v0.2.0). Sin `LANGUAGE`, el bot
  habla español, para no cambiarle nada a quien ya lo usa.
- `README.md` en inglés (portada de GitHub) y `README.es.md` en español. Una plantilla
  de `.env` por idioma: `.env.example` (`LANGUAGE=en`) y `.env.example.es`
  (`LANGUAGE=es`). `docker-compose.yml` único, en inglés. Al cambiar uno, cambiar el otro.
- El menú muestra los comandos en el idioma elegido (`/peli` o `/movie`); los de los dos
  idiomas funcionan siempre. Temporadas: T1 en español, S1 en inglés. Fechas:
  31/12/2026 en español, 2026-12-31 en inglés.

## Acceso
- Un grupo configurado: sus miembros lo usan en el grupo y por privado
  (getChatMember). Además, una lista opcional de ids de usuarios (`ALLOWED_USERS`).
- Avisos de descarga al chat donde se pidió (privado → solo a esa persona, también
  episodios nuevos más adelante; grupo → grupo). Si un privado falla, el aviso se
  pierde (solo log).
- Descargas no pedidas por el bot: no se avisan, salvo `NOTIFY_ALL=true` (al grupo).

## Calidad, carpetas y nombres
- Perfil de calidad fijo: `QUALITY_PROFILE` en el .env; si falta, el primero.
- Carpeta raíz: la primera de Radarr/Sonarr; se puede forzar con `RADARR_ROOT` /
  `SONARR_ROOT`.
- Mensajes genéricos: "lista en la biblioteca" (no se nombra Jellyfin/Plex).

## /config
- Lo puede usar cualquiera con acceso; el bot dice quién cambió qué.
- Para todos: perfil de calidad (uno para Radarr y otro para Sonarr) y "avisar todo".
  Lo cambiado en /config se guarda en el disco y manda sobre el .env.
- De cada persona (se aplica a sus pedidos; si dos piden lo mismo, vale el último):
  - **Audio**: "Original" por defecto (lo que traen casi todos los torrents, sin
    inferir idioma). O una cadena armada tocando idiomas en orden, de la lista
    `AUDIO_LANGUAGES`: "A si hay, si no B, …, si no original". El idioma gana al
    peso (dentro del tope del perfil).
  - **Subtítulos**: No / un idioma (`SUBS_LANGUAGES`). El bot le asigna a cada pedido
    el perfil de Bazarr de ese idioma (lo crea si no existe) y avisa cuando llegan.
- No se pregunta idioma ni subtítulos en cada pedido.

## Integraciones opcionales (se activan solo si se configuran)
- Bazarr: perfiles de subtítulos y aviso cuando llegan.
- qBittorrent: ordenar la cola para que los episodios bajen en orden.
- TVmaze: datos de cada temporada al elegir (sin clave).

## Pedidos
- Cancelar pedido: "¿Seguro?" con botones Sí / No (no hay que escribir una frase).
- No se muestra el peso antes de descargar.

## Cómo se implementa el audio
- Un formato personalizado (custom format) por idioma en Radarr/Sonarr
  ("viciarr: audio <idioma>", condición Language).
- Por cada cadena, una copia del perfil base ("<perfil> · audio A>B") con idioma
  "Any" (Radarr) y puntajes geométricos (el primero de la cadena el doble del
  segundo, …), todos por encima de la mayor diferencia de puntaje del perfil base,
  para que el idioma gane al peso. La copia se rehace desde el perfil base en cada
  pedido, así sigue los cambios del perfil base.

## Agregadas después
- Código (nombres y comentarios) en inglés; los textos que ve el usuario, en
  `locales/*.json`.
- Subtítulos de quien nunca abrió /config: lo que diga Bazarr (el bot no toca el
  perfil y no avisa de subs). Opciones en /config: "Lo que diga Bazarr", "Sin
  subtítulos" o un idioma de `SUBS_LANGUAGES`.
- Si la peli ya se habla en el idioma de subtítulos elegido, se buscan igual.
