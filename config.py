"""Конфигурация бота."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
ADMIN_PANEL_SECRET = os.getenv("ADMIN_PANEL_SECRET", "admin123")
ADMIN_PANEL_PORT = int(os.getenv("ADMIN_PANEL_PORT", "8080"))

# Канал, на который нужно подписаться для получения материала (без @). Пусто — проверка отключена.
CHANNEL_USERNAME = (os.getenv("CHANNEL_USERNAME", "") or "").strip().lstrip("@")

DATABASE_URL = f"sqlite+aiosqlite:///{BASE_DIR / 'bot.db'}"

# Папка для загружаемых материалов
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

WARMUP_DAYS = 14
