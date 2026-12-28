"""Запускается каждые 15 минут: читает нажатия кнопок в Telegram
и публикует одобренные посты, когда наступило их время.
Запуск: python -m agent.tick"""
import os
from datetime import datetime

from . import config, content, instagram, state as st, telegram

HELP = ("Пришли видео — опубликую как рилс после одобрения.\n\nКоманды:\n/plan — сгенерировать контент на неделю сейчас\n"
        "/queue — что в очереди\n/publish — опубликовать ближайший пост сейчас\n/check — проверить доступ к Instagram\n/help — эта подсказка")


def handle_updates(state: dict) -> None:
    updates = telegram.get_updates(state["telegram_offset"])
    for u in updates:
        state["telegram_offset"] = u["update_id"] + 1
        try:
            handle_one(state, u)
        except Exception as e:
            try:
                telegram.send_text(f"⚠️ Ошибка при обработке команды: {e}")
            except Exception:
                pass


def handle_one(state: dict, u: dict) -> None:
    if "callback_query" in u:
        cb = u["callback_query"]
        if not telegram.is_owner(cb["message"]["chat"]["id"]):
            return
        action, post_id = cb["data"].split(":", 1)
        if action == "pick":
            telegram.answer_callback(cb["id"])
            handle_pick(state, post_id)
            return
        post = state["posts"].get(post_id)
        if not post:
            telegram.answer_callback(cb["id"], "Пост не найден")
            return
        if action == "ok":
            post["status"] = "approved"
            telegram.answer_callback(cb["id"], "Одобрено")
            telegram.send_text(f"✅ {post_id} одобрен, выйдет {st.fmt_local(post['publish_at'])}.")
        elif action == "now":
            post["status"] = "approved"
            post["publish_at"] = st.utc_now().isoformat()
            telegram.answer_callback(cb["id"], "Публикую")
        elif action == "del":
            post["status"] = "deleted"
            telegram.answer_callback(cb["id"], "Удалено")
            telegram.send_text(f"🗑 {post_id} удалён.")
        elif action == "redo":
            state["awaiting_comment"] = post_id
            telegram.answer_callback(cb["id"])
            telegram.send_text(f"✏️ Напиши одним сообщением, что изменить в {post_id}.")

    elif "message" in u:
        msg = u["message"]
        if not telegram.is_owner(msg["chat"]["id"]):
            return
        text = (msg.get("text") or "").strip()
        if text in ("/start", "/help"):
            telegram.send_text(HELP)
        elif text == "/plan":
            telegram.send_text("⏳ Готовлю контент на неделю, это займёт пару минут…")
            content.generate_week(state)
        elif text == "/check":
            from . import instagram
            sample = next((p["images"][0] for p in state["posts"].values() if p.get("images")), None)
            telegram.send_text("🔎 Проверка Instagram:\n" + instagram.diagnose(sample))
        elif text == "/publish":
            pend = [(pid, pp) for pid, pp in sorted(state["posts"].items())
                    if pp["status"] in ("review", "approved")]
            if not pend:
                telegram.send_text("Нет постов, ожидающих публикации. /plan — подготовить новые.")
            else:
                pid, pp = pend[0]
                pp["status"] = "approved"
                pp["publish_at"] = st.utc_now().isoformat()
                pp["fails"] = 0
                telegram.send_text(f"🚀 Публикую «{pp['title'][:50]}»…")
                publish_due(state)
        elif text == "/review":
            pend = [pid for pid, pp in sorted(state["posts"].items()) if pp["status"] == "review"]
            if not pend:
                telegram.send_text("Нет черновиков на проверке. /plan — подготовить новые.")
            else:
                telegram.send_text(f"Присылаю черновики на проверку ({len(pend)} шт.)…")
                for pid in pend:
                    try:
                        content.send_for_review(state, pid)
                    except Exception as e:
                        telegram.send_text(f"⚠️ Не удалось прислать {pid}: {e}")
        elif text == "/queue":
            telegram.send_text(queue_text(state))
        elif _video_of(msg):
            handle_video(state, _video_of(msg))
        elif text and state.get("awaiting_caption") and state.get("pending_video"):
            state["awaiting_caption"] = False
            video, state["pending_video"] = state["pending_video"], None
            content.create_reel(state, video, text, title="Своё видео")
        elif text and state.get("awaiting_comment"):
            post_id = state["awaiting_comment"]
            state["awaiting_comment"] = None
            telegram.send_text(f"⏳ Переделываю {post_id}…")
            content.redo(state, post_id, text)


def _video_of(msg: dict):
    if msg.get("video"):
        return msg["video"]
    doc = msg.get("document") or {}
    if str(doc.get("mime_type", "")).startswith("video/"):
        return doc
    return None


def handle_video(state: dict, video: dict) -> None:
    if video.get("file_size", 0) > telegram.MAX_DOWNLOAD:
        telegram.send_text("⚠️ Видео больше 20 МБ — Telegram не даёт ботам скачивать такие файлы.\n"
                           "Отправь его как обычное видео (не файлом), со сжатием, "
                           "или укороти/уменьши качество до 720p.")
        return
    state["pending_video"] = {"file_id": video["file_id"], "file_size": video.get("file_size", 0)}
    buttons = [[{"text": f"Рилс {i}: {r.get('title', '')[:40]}", "callback_data": f"pick:{i - 1}"}]
               for i, r in enumerate(state.get("reels_plan", []), 1)]
    buttons.append([{"text": "✍️ Своя подпись", "callback_data": "pick:custom"}])
    telegram.send_text("🎬 Видео получил. Какой это сценарий? Возьму подпись из него.", buttons)


def handle_pick(state: dict, choice: str) -> None:
    video = state.get("pending_video")
    if not video:
        telegram.send_text("Не нашёл видео — пришли его ещё раз.")
        return
    if choice == "custom":
        state["awaiting_caption"] = True
        telegram.send_text("✍️ Напиши подпись к рилс одним сообщением.")
        return
    plan = state.get("reels_plan", [])
    idx = int(choice)
    if idx >= len(plan):
        telegram.send_text("Этого сценария уже нет — выбери «Своя подпись».")
        return
    r = plan[idx]
    state["pending_video"] = None
    content.create_reel(state, video, r.get("caption", ""), title=r.get("title", "Рилс"),
                        hashtags=r.get("hashtags"))


def queue_text(state: dict) -> str:
    names = {"review": "ждёт проверки", "approved": "одобрен", "draft": "черновик"}
    rows = [f"• {pid}: {names[p['status']]}, {st.fmt_local(p['publish_at'])} — {p['title']}"
            for pid, p in sorted(state["posts"].items()) if p["status"] in names]
    return "Очередь:\n" + "\n".join(rows) if rows else "Очередь пуста. /plan — подготовить контент."


def publish_due(state: dict) -> None:
    now = st.utc_now()
    for pid, p in sorted(state["posts"].items()):
        if p["status"] != "approved" or datetime.fromisoformat(p["publish_at"]) > now:
            continue
        if p.get("fresh"):
            continue  # картинки нарисованы в этом запуске и ещё не на GitHub
        try:
            if p.get("type") == "reel":
                video = telegram.download_file(p["video_file_id"])
                media_id = instagram.publish_reel(video, content.build_caption(p))
            else:
                urls = [config.public_url(rel) for rel in p["images"]]
                media_id, variant = instagram.publish_carousel(
                    urls, content.build_caption(p), preferred=state.get("carousel_variant"))
                state["carousel_variant"] = variant  # запоминаем рабочий способ
            p["status"] = "published"
            p["media_id"] = media_id
            telegram.send_text(f"🎉 Опубликовано: {p['title']}")
        except Exception as e:
            p["fails"] = p.get("fails", 0) + 1
            telegram.send_text(f"⚠️ Не удалось опубликовать {pid} (попытка {p['fails']}): {e}")
            if p["fails"] >= 3:
                # три неудачи подряд — возвращаем на проверку, чтобы можно было повторить кнопкой
                p["fails"] = 0
                telegram.send_text(f"Пост {pid} вернул на проверку — нажми «Сейчас», когда починим.")
                content.send_for_review(state, pid)


def weekly_plan(state: dict) -> None:
    """Раз в неделю (по умолчанию в понедельник после 8:00 по Астане) сам готовит контент."""
    now = st.local_now()
    day, hour = int(os.getenv("PLAN_DAY", "0")), int(os.getenv("PLAN_HOUR", "8"))
    week = now.strftime("%G-W%V")
    if "last_auto_week" not in state:
        state["last_auto_week"] = week  # первый запуск: текущую неделю не трогаем, контент уже есть
        return
    if state.get("last_auto_week") == week:
        return  # на эту неделю контент уже сделан
    if now.weekday() == day and now.hour < hour:
        return  # понедельник, но ещё слишком рано — ждём PLAN_HOUR
    # Если недавняя попытка упала — не долбим каждые 15 минут, ждём 2 часа
    retry_after = state.get("plan_retry_after")
    if retry_after and st.utc_now().isoformat() < retry_after:
        return
    # Новая неделя наступила и момент настал. Неделю помечаем сделанной ТОЛЬКО после успеха,
    # иначе сбой генерации (таймаут ИИ) навсегда оставил бы неделю без контента.
    from datetime import timedelta
    try:
        content.generate_week(state)
        state["last_auto_week"] = week
        state["plan_retry_after"] = None
    except Exception as e:
        state["plan_retry_after"] = (st.utc_now() + timedelta(hours=2)).isoformat()
        telegram.send_text(f"⚠️ Не получилось подготовить контент на неделю: {e}\n"
                           "Попробую сам через пару часов. Или напиши /plan, чтобы повторить сейчас.")


def main():
    state = st.load()
    for p in state["posts"].values():
        p.pop("fresh", None)  # прошлый запуск уже загрузил картинки на GitHub
    try:
        handle_updates(state)
        weekly_plan(state)
        publish_due(state)
    finally:
        st.save(state)


if __name__ == "__main__":
    main()
