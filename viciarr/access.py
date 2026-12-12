"""Who can use the bot.

- In the configured group (TELEGRAM_GROUP_ID): everyone in it.
- In a private chat: members of that group (asked to Telegram with getChatMember and
  remembered for 10 minutes) and the ids in ALLOWED_USERS.
- Any other group or person: ignored (a private chat gets one line explaining why).
"""

import logging
import time

from telegram import Update
from telegram.error import TelegramError

from . import settings
from .i18n import t

log = logging.getLogger("viciarr.access")

MEMBER_CACHE = 10 * 60
_members: dict[int, tuple[bool, float]] = {}


def is_group(chat_id: int | None) -> bool:
    return settings.GROUP_ID is not None and chat_id == settings.GROUP_ID


def is_private(update: Update) -> bool:
    return bool(update.effective_chat and update.effective_chat.type == "private")


async def _in_group(bot, user_id: int) -> bool:
    if settings.GROUP_ID is None:
        return False
    ok, when = _members.get(user_id, (False, 0.0))
    if time.time() - when < MEMBER_CACHE:
        return ok
    try:
        m = await bot.get_chat_member(settings.GROUP_ID, user_id)
        ok = m.status in ("member", "administrator", "creator") or (
            m.status == "restricted" and bool(getattr(m, "is_member", False)))
    except TelegramError as e:
        log.warning("can't check whether %s is in the group: %r", user_id, e)
        return False                    # not cached: try again next time
    _members[user_id] = (ok, time.time())
    return ok


async def allowed(update: Update, context) -> bool:
    chat, user = update.effective_chat, update.effective_user
    if not chat:
        return False
    if is_group(chat.id):
        return True
    if chat.type != "private" or not user:
        return False
    if user.id in settings.ALLOWED_USERS:
        return True
    return await _in_group(context.bot, user.id)


async def check(update: Update, context) -> bool:
    """For commands: when not allowed in a private chat, says so (with the user id, which
    is what the bot's owner needs for ALLOWED_USERS) and returns False."""
    if await allowed(update, context):
        return True
    if is_private(update) and update.effective_message and update.effective_user:
        await update.effective_message.reply_text(
            t("not_allowed", user_id=update.effective_user.id), parse_mode="HTML")
    return False
