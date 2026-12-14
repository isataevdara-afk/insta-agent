"""Хранение состояния агента в data/state.json (коммитится в репозиторий)."""
import json
import os
from datetime import datetime, timedelta, timezone

from . import config

DEFAULT_STATE = {
    "posts": {},            # id -> пост
    "telegram_offset": 0,   # последний обработанный апдейт Telegram
    "awaiting_comment": None,  # id поста, для которого ждём комментарий «что изменить»
    "history_titles": [],   # темы прошлых постов, чтобы не повторяться
    "token_refreshed_at": None,
    "reels_plan": [],        # сценарии рилс текущей недели
    "pending_video": None,   # видео, для которого выбирается подпись
    "awaiting_caption": False,
}


def load() -> dict:
    if not os.path.exists(config.STATE_FILE):
        return json.loads(json.dumps(DEFAULT_STATE))
    with open(config.STATE_FILE, encoding="utf-8") as f:
        state = json.load(f)
    for k, v in DEFAULT_STATE.items():
        state.setdefault(k, v)
    return state


def save(state: dict) -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    tmp = config.STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config.STATE_FILE)


def local_now() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=config.TZ_OFFSET_HOURS)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def next_slots(count: int, start: datetime | None = None, spec: str | None = None,
               taken: set | None = None) -> list[str]:
    """Ближайшие свободные слоты публикации (в UTC, ISO-строки)."""
    slots = []
    taken = taken or set()
    for part in (spec or config.POST_SLOTS).split(","):
        day, hm = part.strip().split("@")
        h, m = hm.split(":")
        slots.append((int(day), int(h), int(m)))
    now_local = start or local_now()
    result = []
    day = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(28):
        for wd, h, m in sorted(slots):
            if day.weekday() == wd:
                t = day.replace(hour=h, minute=m)
                if t > now_local:
                    utc = (t - timedelta(hours=config.TZ_OFFSET_HOURS)).replace(tzinfo=timezone.utc)
                    if utc.isoformat() in taken:
                        continue
                    result.append(utc.isoformat())
                    if len(result) == count:
                        return result
        day += timedelta(days=1)
    return result


def fmt_local(iso_utc: str) -> str:
    t = datetime.fromisoformat(iso_utc) + timedelta(hours=config.TZ_OFFSET_HOURS)
    days = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
    return f"{days[t.weekday()]} {t:%d.%m} в {t:%H:%M}"
