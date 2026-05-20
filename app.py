"""
app.py — FastAPI webhook for the Telegram bot.

Run locally:  uvicorn app:app --host 0.0.0.0 --port 8000
Webhook URL:  https://<your-public-host>/webhook

Every incoming message:
  1. Stored in user-scoped RAG memory
  2. Past memories for THIS user retrieved
  3. Claude Sonnet 4 generates a reply using user's history as context
  4. Reply sent back via Telegram Bot API
"""

import os

import httpx
from anthropic import Anthropic
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request

from memory import Memory

load_dotenv()

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"

app = FastAPI()
memory = Memory(db_path=os.getenv("DB_PATH", "memory.db"))
claude = Anthropic()

SYSTEM_PROMPT = """You are a helpful assistant in a private 1-on-1 Telegram chat.
You have access to the user's past messages with you, retrieved by relevance.
Use them when they help answer the current message. If past messages don't
help, just answer the current question directly. Be concise — Telegram
messages should be short. Never mention 'past messages' or 'context' — just
answer naturally as if you remember the conversation."""


def build_prompt(current_message: str, recalled: list[str]) -> str:
    if not recalled:
        return current_message
    history_block = "\n".join(f"- {m}" for m in recalled)
    return (
        f"Relevant past messages from this user (for your context only):\n"
        f"{history_block}\n\n"
        f"Current message: {current_message}"
    )


async def send_reply(chat_id: int, text: str) -> None:
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"{TELEGRAM_API}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
        )
        r.raise_for_status()


@app.post("/webhook")
async def webhook(request: Request):
    """Telegram POSTs every update here."""
    update = await request.json()
    msg = update.get("message")
    if not msg or "text" not in msg:
        return {"ok": True, "ignored": "no text"}

    user_id = msg["from"]["id"]
    chat_id = msg["chat"]["id"]
    text = msg["text"]

    # Slash commands
    if text.strip() == "/forget":
        n = memory.forget_user(user_id)
        await send_reply(chat_id, f"Wiped {n} memories. We start fresh.")
        return {"ok": True}
    if text.strip() == "/stats":
        s = memory.stats()
        await send_reply(chat_id, f"Total memories across all users: {s['total_memories']}, distinct users: {s['distinct_users']}")
        return {"ok": True}

    # Recall + reply
    recalled = memory.recall(user_id, text, top_k=5)
    prompt = build_prompt(text, recalled)

    response = claude.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=512,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    reply_text = response.content[0].text

    # Store both sides of the exchange
    memory.remember(user_id, f"User said: {text}")
    memory.remember(user_id, f"I replied: {reply_text}")

    await send_reply(chat_id, reply_text)
    return {"ok": True}


@app.get("/health")
def health():
    return {"status": "ok", "model": CLAUDE_MODEL, **memory.stats()}
