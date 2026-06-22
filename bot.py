"""Telegram bot: send tao.app subnet names to your account."""

from __future__ import annotations

import logging
import os
import sys

from dotenv import load_dotenv
from telegram import Update

from app_paths import env_file
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

from incentive_monitor import monitor_enabled, start_incentive_monitor, stop_incentive_monitor
from tao_client import (
    fetch_subnet_max_incentives,
    fetch_subnet_names,
    format_subnet_incentive_list,
    format_subnet_list,
)

load_dotenv(env_file())

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

TELEGRAM_MAX_MESSAGE = 4096


def _allowed_user_ids() -> set[int]:
    raw = os.getenv("TELEGRAM_ALLOWED_USER_IDS", "").strip()
    if not raw:
        return set()
    return {int(part.strip()) for part in raw.split(",") if part.strip()}


def _is_allowed(update: Update) -> bool:
    allowed = _allowed_user_ids()
    if not allowed:
        # If unset, allow anyone who talks to the bot (fine for local testing).
        return True
    user = update.effective_user
    return user is not None and user.id in allowed


async def _reply_chunks(update: Update, text: str) -> None:
    if update.message is None:
        return

    chunks: list[str] = []
    while text:
        if len(text) <= TELEGRAM_MAX_MESSAGE:
            chunks.append(text)
            break
        split_at = text.rfind("\n", 0, TELEGRAM_MAX_MESSAGE)
        if split_at <= 0:
            split_at = TELEGRAM_MAX_MESSAGE
        chunks.append(text[:split_at])
        text = text[split_at:].lstrip("\n")

    for index, chunk in enumerate(chunks):
        prefix = f"({index + 1}/{len(chunks)})\n\n" if len(chunks) > 1 else ""
        await update.message.reply_text(prefix + chunk)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text("You are not allowed to use this bot.")
        return

    user = update.effective_user
    user_id = user.id if user else "unknown"
    monitor_note = (
        "Background: max incentive is checked every 2 minutes. "
        "You get a message when a subnet drops from 1.0.\n\n"
        if monitor_enabled()
        else ""
    )
    await update.message.reply_text(
        "Burn Note Bot — tao.app subnet list\n\n"
        "Commands:\n"
        "/subnets — all subnet names\n"
        "/incentives — max incentive per subnet (manual)\n"
        "/whoami — show your Telegram user id (for .env)\n\n"
        f"{monitor_note}"
        f"Your user id: `{user_id}`",
        parse_mode=ParseMode.MARKDOWN,
    )


async def cmd_whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text("You are not allowed to use this bot.")
        return

    user = update.effective_user
    if user is None:
        return
    await update.message.reply_text(f"Your Telegram user id: {user.id}")


async def cmd_subnets(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text("You are not allowed to use this bot.")
        return

    await update.message.reply_text("Fetching subnets from tao.app…")

    try:
        pairs = await fetch_subnet_names()
        message = format_subnet_list(pairs)
    except Exception as exc:  # noqa: BLE001 - surface to user
        logger.exception("Failed to fetch subnets")
        await update.message.reply_text(f"Error: {exc}")
        return

    await _reply_chunks(update, message)


async def cmd_incentives(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text("You are not allowed to use this bot.")
        return

    await update.message.reply_text(
        "Fetching max incentive for each subnet from Taostats…\n"
        "(about 2 minutes for ~128 subnets — paced to avoid rate limits)"
    )

    try:
        pairs = await fetch_subnet_names()
        incentives = await fetch_subnet_max_incentives([n for n, _ in pairs])
        message = format_subnet_incentive_list(pairs, incentives)
    except Exception as exc:  # noqa: BLE001 - surface to user
        logger.exception("Failed to fetch max incentives")
        await update.message.reply_text(f"Error: {exc}")
        return

    await _reply_chunks(update, message)


async def _post_init(application: Application) -> None:
    start_incentive_monitor(application)


async def _post_shutdown(application: Application) -> None:
    stop_incentive_monitor()


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Set TELEGRAM_BOT_TOKEN in .env (from @BotFather).", file=sys.stderr)
        sys.exit(1)

    app = (
        Application.builder()
        .token(token)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("whoami", cmd_whoami))
    app.add_handler(CommandHandler("subnets", cmd_subnets))
    app.add_handler(CommandHandler("incentives", cmd_incentives))

    logger.info("Bot started. Press Ctrl+C to stop.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
