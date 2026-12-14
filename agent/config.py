"""Настройки агента. Все секреты берутся из переменных окружения
(в GitHub — из Settings → Secrets and variables → Actions)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
MEDIA_DIR = os.path.join(ROOT, "media")
PROMPTS_DIR = os.path.join(ROOT, "prompts")
STATE_FILE = os.path.join(DATA_DIR, "state.json")

# --- ИИ ---
# LLM_PROVIDER: "gemini" (бесплатно) или "claude" (платно, качество выше)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-4-5")

# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# Бот отвечает только этому чату (твоему), остальных игнорирует
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# --- Instagram ---
IG_ACCESS_TOKEN = os.getenv("IG_ACCESS_TOKEN", "")
IG_API_VERSION = os.getenv("IG_API_VERSION", "v24.0")
# ID аккаунта Instagram (цифры из настроек Meta). Нужен для токена системного пользователя.
IG_USER_ID = os.getenv("IG_USER_ID", "")
# Токен «единого входа» (начинается с EAA) работает через graph.facebook.com,
# старый токен входа через Instagram (начинается с IG) — через graph.instagram.com
IG_API_HOST = os.getenv("IG_API_HOST") or (
    "graph.instagram.com" if IG_ACCESS_TOKEN.startswith("IG") else "graph.facebook.com")

# --- Расписание ---
# Часовой пояс Астаны/Караганды: UTC+5
TZ_OFFSET_HOURS = int(os.getenv("TZ_OFFSET_HOURS", "5"))
# В какие дни недели (0=пн) и во сколько публиковать карусели
POST_SLOTS = os.getenv("POST_SLOTS", "1@19:00,3@19:00")  # карусели: вт и чт в 19:00
REEL_SLOTS = os.getenv("REEL_SLOTS", "0@19:00,2@19:00,4@19:00")  # рилс: пн, ср, пт в 19:00

# --- Публичные ссылки на картинки ---
# Instagram скачивает картинки по ссылке, поэтому репозиторий должен быть публичным.
GITHUB_REPOSITORY = os.getenv("GITHUB_REPOSITORY", "")  # заполняет GitHub сам
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main")

# DRY_RUN=1 — ничего не отправлять наружу, только печатать (для проверки)
DRY_RUN = os.getenv("DRY_RUN", "0") == "1"


def public_url(rel_path: str) -> str:
    return f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/{GITHUB_BRANCH}/{rel_path}"
