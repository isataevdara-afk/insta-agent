"""Минимальный клиент Telegram Bot API."""
import json

import requests

from . import config

API = "https://api.telegram.org/bot{token}/{method}"


def _call(method: str, data=None, files=None):
    if config.DRY_RUN:
        print(f"[DRY_RUN telegram] {method}: {json.dumps(data, ensure_ascii=False)[:300]}")
        return {"result": [] if method == "getUpdates" else {"message_id": 0}}
    r = requests.post(API.format(token=config.TELEGRAM_BOT_TOKEN, method=method),
                      data=data, files=files, timeout=60)
    res = r.json()
    if not res.get("ok"):
        raise RuntimeError(f"Telegram {method}: {res}")
    return res


def send_text(text: str, buttons=None):
    data = {"chat_id": config.TELEGRAM_CHAT_ID, "text": text[:4096],
            "disable_web_page_preview": "true"}
    if buttons:
        data["reply_markup"] = json.dumps({"inline_keyboard": buttons})
    return _call("sendMessage", data)


def send_album(paths: list[str]):
    """Отправляет до 10 картинок одним альбомом."""
    media, files = [], {}
    for i, p in enumerate(paths[:10]):
        key = f"f{i}"
        media.append({"type": "photo", "media": f"attach://{key}"})
        files[key] = open(p, "rb")
    try:
        return _call("sendMediaGroup",
                     {"chat_id": config.TELEGRAM_CHAT_ID, "media": json.dumps(media)}, files)
    finally:
        for f in files.values():
            f.close()


def get_updates(offset: int):
    return _call("getUpdates", {"offset": offset, "timeout": 0,
                                "allowed_updates": json.dumps(["message", "callback_query"])})["result"]


def answer_callback(cb_id: str, text: str = ""):
    try:
        _call("answerCallbackQuery", {"callback_query_id": cb_id, "text": text})
    except Exception:
        pass  # старые нажатия (>15 мин) Telegram уже не принимает — это нормально


def is_owner(chat_id) -> bool:
    return str(chat_id) == str(config.TELEGRAM_CHAT_ID)


MAX_DOWNLOAD = 20 * 1024 * 1024  # Telegram Bot API отдаёт ботам файлы до 20 МБ


def download_file(file_id: str) -> bytes:
    if config.DRY_RUN:
        return b"0" * 1024
    path = _call("getFile", {"file_id": file_id})["result"]["file_path"]
    r = requests.get(f"https://api.telegram.org/file/bot{config.TELEGRAM_BOT_TOKEN}/{path}",
                     timeout=300)
    r.raise_for_status()
    return r.content
