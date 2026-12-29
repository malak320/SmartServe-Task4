import os
import httpx
from dotenv import load_dotenv

load_dotenv()

token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

if not token:
    print("Bot Token is missing")

else:
    try:
        response = httpx.get(
            f"https://api.telegram.org/bot{token}/getMe",
            timeout=15
        )

        data = response.json()

        if data.get("ok"):
            print("Telegram connection: SUCCESS")
            print("Bot username:", data["result"]["username"])
        else:
            print("Telegram connection: FAILED")
            print("Check Bot Token")

    except Exception as error:
        print("Connection error:", type(error).__name__)