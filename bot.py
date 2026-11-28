import asyncio
import html
import os
import random
import re
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]  # set in Render environment variables
# Your public URL, e.g. https://caption-bot.onrender.com
# Falls back to RENDER_EXTERNAL_URL, which Render sets automatically.
SERVICE_URL = os.environ.get("SERVICE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
PING_INTERVAL = int(os.environ.get("PING_INTERVAL", 600))  # seconds (must be < 900)
TAG = "EXTRACTED BY : @ASHIJI07"

INDEX_RE = re.compile(r"^\s*index\s*:\s*\d+\s*$", re.IGNORECASE)


# ---------- health server (Render free Web Service needs an open port) ----------
class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    do_HEAD = do_GET

    def log_message(self, *args):
        pass


def run_health():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), Health).serve_forever()


def self_ping():
    """Calls our own URL so Render's free tier never goes to sleep."""
    if not SERVICE_URL:
        print("SERVICE_URL not set - self-ping disabled")
        return
    time.sleep(60)  # let the server start first
    while True:
        try:
            urllib.request.urlopen(SERVICE_URL, timeout=15).read()
            print("self-ping ok")
        except Exception as e:
            print(f"self-ping failed: {e}")
        time.sleep(PING_INTERVAL)


# ---------- caption builder ----------
def build_caption(original: str | None) -> str:
    random_index = f"{random.randint(1, 999):03d}"
    lines = [l.strip() for l in (original or "").splitlines() if l.strip()]

    # drop old index lines and any previous tag
    lines = [
        l for l in lines
        if not INDEX_RE.match(l) and "EXTRACTED BY" not in l.upper()
    ]

    body = [f"Index: {random_index}"] + lines
    quote = html.escape("\n".join(body))

    return f"<blockquote>{quote}</blockquote>\n\n{html.escape(TAG)}"[:1024]


# ---------- handlers ----------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Send or forward a video and I'll re-caption it.")


async def handle_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    new_caption = build_caption(msg.caption or msg.text)

    if msg.text:  # plain text message
        await msg.reply_text(new_caption, parse_mode=ParseMode.HTML)
        return

    await ctx.bot.copy_message(
        chat_id=msg.chat_id,
        from_chat_id=msg.chat_id,
        message_id=msg.message_id,
        caption=new_caption,
        parse_mode=ParseMode.HTML,
    )


async def handle_channel_post(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    post = update.channel_post
    if post.caption and "EXTRACTED BY" in post.caption.upper():
        return
    await ctx.bot.edit_message_caption(
        chat_id=post.chat_id,
        message_id=post.message_id,
        caption=build_caption(post.caption),
        parse_mode=ParseMode.HTML,
    )


def main():
    threading.Thread(target=run_health, daemon=True).start()
    threading.Thread(target=self_ping, daemon=True).start()

    # Python 3.12+ no longer creates a default event loop automatically
    asyncio.set_event_loop(asyncio.new_event_loop())

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE
            & (
                filters.VIDEO
                | filters.Document.ALL
                | filters.AUDIO
                | filters.PHOTO
                | (filters.TEXT & ~filters.COMMAND)
            ),
            handle_message,
        )
    )
    app.add_handler(
        MessageHandler(
            filters.ChatType.CHANNEL & (filters.VIDEO | filters.Document.ALL),
            handle_channel_post,
        )
    )
    app.run_polling()


if __name__ == "__main__":
    main()
