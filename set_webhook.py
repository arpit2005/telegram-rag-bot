"""
set_webhook.py — point Telegram at your webhook URL.

Usage:
    python set_webhook.py https://your-public-url/webhook

To remove the webhook (switch back to polling):
    python set_webhook.py --remove
"""

import os
import sys

import httpx
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python set_webhook.py <url> | --remove")
    arg = sys.argv[1]
    if arg == "--remove":
        r = httpx.post(f"https://api.telegram.org/bot{BOT_TOKEN}/deleteWebhook")
    else:
        r = httpx.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
            json={"url": arg, "allowed_updates": ["message"]},
        )
    print(r.json())


if __name__ == "__main__":
    main()
