"""viciarr: request movies and series to Radarr/Sonarr from Telegram."""

import logging

from telegram import BotCommand, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from . import access, bazarr, config_menu, notify, qbit, requests_flow, settings
from .i18n import t

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("viciarr")

# Spanish and English names always work; the menu shows the ones of the locale ("command_*").
MOVIE, SERIES, DOWNLOADS = ["peli", "movie"], ["serie", "series"], ["descargas", "downloads"]
HELP = ["ayuda", "help", "start"]


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Works anywhere: the ids needed for TELEGRAM_GROUP_ID and ALLOWED_USERS."""
    chat, user = update.effective_chat, update.effective_user
    if chat and update.effective_message:
        await update.effective_message.reply_text(
            t("id_reply", chat_id=chat.id, user_id=user.id if user else "?"), parse_mode="HTML")


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await access.check(update, context):
        return
    parts = [t("help_intro")]
    if settings.APPS["movie"]["key"]:
        parts.append(t("help_movie"))
    if settings.APPS["series"]["key"]:
        parts.append(t("help_series"))
    parts.append(t("help_downloads"))
    parts.append(t("help_notices_group") if not access.is_private(update) else t("help_notices_private"))
    parts.append(t("help_config"))
    parts.append(t("help_other"))
    await update.effective_message.reply_text("\n\n".join(parts), parse_mode="HTML",
                                              disable_web_page_preview=True)


async def set_commands(app: Application) -> None:
    commands = []
    if settings.APPS["movie"]["key"]:
        commands.append(BotCommand(t("command_movie"), t("cmd_movie")))
    if settings.APPS["series"]["key"]:
        commands.append(BotCommand(t("command_series"), t("cmd_series")))
    commands += [BotCommand(t("command_downloads"), t("cmd_downloads")), BotCommand("config", t("cmd_config")),
                 BotCommand(t("command_help"), t("cmd_help"))]
    await app.bot.set_my_commands(commands)


def main() -> None:
    settings.check()
    app = Application.builder().token(settings.TELEGRAM_TOKEN).post_init(set_commands).build()
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler([*HELP, t("command_help")], cmd_help))
    app.add_handler(CommandHandler([*MOVIE, t("command_movie")], requests_flow.cmd_movie))
    app.add_handler(CommandHandler([*SERIES, t("command_series")], requests_flow.cmd_series))
    app.add_handler(CommandHandler([*DOWNLOADS, t("command_downloads")], requests_flow.cmd_downloads))
    app.add_handler(CommandHandler("config", config_menu.cmd_config))
    app.add_handler(CallbackQueryHandler(config_menu.on_button, pattern=r"^cfg:"))
    app.add_handler(CallbackQueryHandler(requests_flow.on_button))   # everything else
    if settings.setup_mode():
        log.warning("TELEGRAM_GROUP_ID and ALLOWED_USERS are empty: setup mode, only /id answers. "
                    "Send /id to the bot (in the group or in private), put the numbers in .env "
                    "and restart.")
    app.job_queue.run_repeating(notify.tick, interval=60, first=10, name="notices")
    if bazarr.enabled():
        app.job_queue.run_repeating(notify.subs_tick, interval=120, first=60, name="subtitles")
    log.info("viciarr started: %s; group %s; %d allowed users; Bazarr %s; qBittorrent %s",
             ", ".join(settings.APPS[k]["name"] for k in settings.enabled_apps()),
             settings.GROUP_ID, len(settings.ALLOWED_USERS),
             "on" if bazarr.enabled() else "off", "on" if qbit.enabled() else "off")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
