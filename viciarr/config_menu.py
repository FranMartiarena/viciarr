"""/config, with buttons. Anyone who can use the bot can change it; the message says who
changed what.

- Your preferences (in a private chat; from the group a button sends them there):
    audio: "Original" or a chain of languages from AUDIO_LANGUAGES, tapped in order;
    subtitles: what Bazarr says (default), none, or a language from SUBS_LANGUAGES.
- For everyone: quality profile for movies and for series, and "notify everything"
  (downloads not requested with the bot, announced in the group).
"""

import logging
from html import escape

from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from . import access, arr, bazarr, notify, settings, store
from .i18n import language_name, t
from .requests_flow import audio_text, subs_text

log = logging.getLogger("viciarr.config")


def subs_options() -> list[str]:
    return ["bazarr", "none"] + settings.SUBS_LANGUAGES


def main_view(user_id: int | None, private: bool) -> tuple[str, Keyboard]:
    lines = [t("cfg_title")]
    rows = []
    if private and user_id is not None:
        p = store.prefs(user_id)
        lines.append(t("cfg_yours"))
        lines.append(t("cfg_audio_line", value=escape(audio_text(p["audio"]))))
        mine = [Button(t("btn_cfg_audio"), callback_data="cfg:audio")]
        if bazarr.enabled():
            lines.append(t("cfg_subs_line", value=escape(subs_text(p["subs"]))))
            mine.append(Button(t("btn_cfg_subs"), callback_data="cfg:subs"))
        rows.append(mine)
    else:
        lines.append(t("cfg_yours_private"))
        rows.append([Button(t("btn_cfg_mine"), callback_data="cfg:me")])
    lines.append(t("cfg_everyone"))
    global_row = []
    for kind in settings.enabled_apps():
        lines.append(t(f"cfg_profile_{kind}", value=escape(arr.profile_name(kind) or t("cfg_profile_first"))))
        global_row.append(Button(t(f"btn_cfg_profile_{kind}"), callback_data=f"cfg:prof:{kind}"))
    rows.append(global_row)
    if settings.GROUP_ID is not None:
        on = notify.notify_all()
        lines.append(t("cfg_notify_line", value=t("on") if on else t("off")))
        rows.append([Button(t("btn_cfg_notify_off") if on else t("btn_cfg_notify_on"), callback_data="cfg:notify")])
    rows.append([Button(t("btn_close"), callback_data="cfg:close")])
    return "\n\n".join(lines), Keyboard(rows)


def audio_view(user_id: int) -> tuple[str, Keyboard]:
    p = store.prefs(user_id)
    text = t("cfg_audio_title", value=escape(audio_text(p["audio"])))
    add = [Button(f"+ {language_name(a)}", callback_data=f"cfg:a+:{i}")
           for i, a in enumerate(settings.AUDIO_LANGUAGES) if a not in p["audio"]]
    rows = [add[k:k + 2] for k in range(0, len(add), 2)]
    if p["audio"]:
        rows.append([Button(t("btn_audio_reset"), callback_data="cfg:a0")])
    rows.append([Button(t("btn_back"), callback_data="cfg:main")])
    return text, Keyboard(rows)


def subs_view(user_id: int) -> tuple[str, Keyboard]:
    p = store.prefs(user_id)
    text = t("cfg_subs_title", value=escape(subs_text(p["subs"])))
    buttons = [Button(("✓ " if p["subs"] == v else "") + subs_text(v), callback_data=f"cfg:s:{i}")
               for i, v in enumerate(subs_options())]
    rows = [buttons[k:k + 2] for k in range(0, len(buttons), 2)]
    rows.append([Button(t("btn_back"), callback_data="cfg:main")])
    return text, Keyboard(rows)


async def profile_view(kind: str) -> tuple[str, Keyboard]:
    current = arr.profile_name(kind)
    profiles = await arr.base_profiles(kind)
    if not current and profiles:
        current = profiles[0]["name"]
    rows = [[Button(("✓ " if p["name"] == current else "") + p["name"], callback_data=f"cfg:p:{kind}:{p['id']}")]
            for p in profiles]
    rows.append([Button(t("btn_back"), callback_data="cfg:main")])
    return t(f"cfg_profile_title_{kind}"), Keyboard(rows)


async def cmd_config(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await access.check(update, context):
        return
    text, keyboard = main_view(update.effective_user.id if update.effective_user else None,
                               access.is_private(update))
    await update.effective_message.reply_text(text, parse_mode="HTML", reply_markup=keyboard)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not q.from_user or not await access.allowed(update, context):
        return
    uid, private = q.from_user.id, access.is_private(update)
    who = escape(q.from_user.first_name or "?")
    parts = (q.data or "").split(":")
    action = parts[1] if len(parts) > 1 else ""
    note = ""

    if action == "me":                   # from the group: preferences in a private chat
        text, keyboard = main_view(uid, True)
        try:
            await context.bot.send_message(uid, text, parse_mode="HTML", reply_markup=keyboard)
            await q.answer(t("cfg_sent_private"))
        except TelegramError:
            await q.answer(t("cfg_open_private_first"), show_alert=True)
        return
    if action == "close":
        await q.answer()
        await q.message.delete()
        return
    if action in ("audio", "a+", "a0", "subs", "s") and not private:
        await q.answer(t("cfg_only_private"), show_alert=True)
        return

    await q.answer()
    view = "main"
    try:
        if action == "audio":
            view = "audio"
        elif action == "a+" and parts[2].isdigit() and int(parts[2]) < len(settings.AUDIO_LANGUAGES):
            language = settings.AUDIO_LANGUAGES[int(parts[2])]
            audio = store.prefs(uid)["audio"]
            if language not in audio:
                store.set_prefs(uid, audio=audio + [language])
            view = "audio"
        elif action == "a0":
            store.set_prefs(uid, audio=[])
            view = "audio"
        elif action == "subs":
            view = "subs"
        elif action == "s" and parts[2].isdigit() and int(parts[2]) < len(subs_options()):
            store.set_prefs(uid, subs=subs_options()[int(parts[2])])
            view = "subs"
        elif action == "prof" and parts[2] in settings.enabled_apps():
            text, keyboard = await profile_view(parts[2])
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=keyboard)
            return
        elif action == "p" and parts[2] in settings.enabled_apps():
            kind, pid = parts[2], int(parts[3])
            chosen = next((p for p in await arr.base_profiles(kind) if p["id"] == pid), None)
            if chosen:
                store.set_setting(f"profile_{kind}", chosen["name"])
                note = t(f"cfg_changed_profile_{kind}", who=who, value=escape(chosen["name"]))
                log.info("%s set the %s profile to %s", q.from_user.id, kind, chosen["name"])
        elif action == "notify" and settings.GROUP_ID is not None:
            on = not notify.notify_all()
            store.set_setting("notify_all", on)
            note = t("cfg_changed_notify", who=who, value=t("on") if on else t("off"))
            log.info("%s set notify_all to %s", q.from_user.id, on)
    except Exception:
        log.exception("config button %s", q.data)
        await q.message.reply_text(t("something_failed"))
        return

    if view == "audio":
        text, keyboard = audio_view(uid)
    elif view == "subs":
        text, keyboard = subs_view(uid)
    else:
        text, keyboard = main_view(uid, private)
    if note:
        text += f"\n\n<i>{note}</i>"
    try:
        await q.edit_message_text(text, parse_mode="HTML", reply_markup=keyboard)
    except TelegramError:
        pass                            # nothing visible changed
