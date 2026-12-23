import os
import asyncio
import html
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

from sozo.core.runtime import VAULT_PATH
from sozo.core.services import log_natural_event, show_today, list_events, get_stats, search_events
from sozo.cli.utils import extract_date


def _allowed_user_id() -> int:
    return int(os.getenv("TELEGRAM_USER_ID", 0))


# --- COMMAND HANDLERS ---

async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return
    await update.message.reply_text("🌌 Sōzō Bridge active. Type /help to see commands.")


async def handle_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return
    help_text = """
🌌 *Sōzō Bot Commands*
/today - View today's events
/logs - View your 15 most recent logs
/stats - View activity statistics
/search <query> - Search your timeline
/read <note> - Read a vault note
/help - Show this menu

*Natural Language Logging:*
Just type a sentence to log an event via AI.
_Example: Just spent 2 hours debugging Python #programming_
    """
    await update.message.reply_text(help_text, parse_mode="Markdown")


async def handle_read(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return

    query = " ".join(context.args)
    if not query:
        await update.message.reply_text("Please provide a note name to read. \nUsage: /read projects")
        return

    needle = query.lower()
    found = sorted(p for p in VAULT_PATH.rglob("*.md") if needle in p.name.lower())
    if not found:
        await update.message.reply_text(f"✖ Could not find any note matching '{query}'.")
        return

    filepath = found[0]
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        reply_header = f"📄 Reading: {filepath.name}\n{'-'*30}\n"
        full_text = reply_header + content

        chunk_size = 4000
        chunks = [full_text[i:i + chunk_size] for i in range(0, len(full_text), chunk_size)]

        for i, chunk in enumerate(chunks):
            await update.message.reply_text(chunk)
            if i < len(chunks) - 1:
                await asyncio.sleep(0.5)

    except Exception as e:
        await update.message.reply_text(f"✖ Error reading note: {e}")


async def handle_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return
    events = show_today()
    if not events:
        await update.message.reply_text("No events logged today.")
        return

    reply = "📅 <b>Today's Actions:</b>\n\n"
    for e in events:
        safe_value = html.escape(e[3])
        reply += f"• <b>{e[2].capitalize()}</b> → {safe_value}\n"
    await update.message.reply_text(reply, parse_mode="HTML")


async def handle_logs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return
    events = list_events()[-15:]
    if not events:
        await update.message.reply_text("No events found in the timeline.")
        return

    reply = "🕒 <b>Recent Logs:</b>\n\n"
    for e in events:
        date_str = extract_date(e[1])
        safe_value = html.escape(e[3])
        reply += f"• <code>{date_str}</code>: <b>{e[2].capitalize()}</b> → {safe_value}\n"
    await update.message.reply_text(reply, parse_mode="HTML")


async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return

    query = " ".join(context.args)
    if not query:
        await update.message.reply_text("Please provide a search term. \nUsage: /search python")
        return

    events = search_events(query)[:10]
    if not events:
        await update.message.reply_text(f"No results found for '{query}'.")
        return

    safe_query = html.escape(query)
    reply = f"🔍 <b>Search Results for '{safe_query}':</b>\n\n"
    for e in events:
        date_str = extract_date(e[1])
        safe_value = html.escape(e[3])
        reply += f"• <code>{date_str}</code>: <b>{e[2].capitalize()}</b> → {safe_value}\n"

    await update.message.reply_text(reply, parse_mode="HTML")


async def handle_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return
    stats = get_stats()
    if not stats:
        await update.message.reply_text("No stats available yet.")
        return

    reply = "📊 *Activity Stats:*\n\n"
    for cat, count in stats:
        reply += f"• *{cat.capitalize()}*: {count} events\n"
    await update.message.reply_text(reply, parse_mode="Markdown")


# --- AI PARSER HANDLER ---

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != _allowed_user_id():
        return

    raw_text = update.message.text
    await update.message.reply_chat_action("typing")

    try:
        category, value, final_tags = log_natural_event(raw_text)
        tag_str = " ".join([f"#{t}" for t in final_tags]) if final_tags else ""

        reply = f"✔ *Saved to Timeline:*\n📁 {category.upper()} → {value}\n🏷 {tag_str}"
        await update.message.reply_text(reply, parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"✖ Error parsing log: {e}")


# --- BOT LAUNCHER ---

def start_bridge():
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN in .env")

    app = (
        Application.builder()
        .token(token)
        .connect_timeout(30.0)
        .read_timeout(30.0)
        .build()
    )

    app.add_handler(CommandHandler("start", handle_start))
    app.add_handler(CommandHandler("help", handle_help))
    app.add_handler(CommandHandler("today", handle_today))
    app.add_handler(CommandHandler("logs", handle_logs))
    app.add_handler(CommandHandler("stats", handle_stats))
    app.add_handler(CommandHandler("search", handle_search))
    app.add_handler(CommandHandler("read", handle_read))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("📲 Sōzō Telegram Bridge listening via long polling...")
    app.run_polling()
