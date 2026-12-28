"""Генерация контента и отправка черновиков на проверку."""
import os
import shutil

from . import config, llm, render, state as st, telegram

SYSTEM = """Ты — контент-стратег и копирайтер личного бренда в Instagram.
Пишешь посты строго по стратегии автора ниже. Только правда: не выдумывай кейсы,
цифры и клиентов, кроме тех, что есть в стратегии. Если нужен пример — пиши
«например» и делай его условным. Никаких обещаний гарантированного дохода.

СТРАТЕГИЯ АВТОРА:
{strategy}
"""

WEEK_PROMPT = """Подготовь контент на неделю.

Темы, которые уже были (не повторяй): {history}

Верни JSON строго такого вида:
{{
  "carousels": [  // ровно {n_carousels} шт., разные рубрики
    {{
      "rubric": "короткое название рубрики, 1–3 слова",
      "title": "заголовок обложки, до 70 символов, цепляющий",
      "slides": [ {{"heading": "до 50 символов", "body": "2–4 коротких предложения, до 280 символов"}} ],  // 4–6 слайдов
      "cta": "текст последнего слайда, до 120 символов",
      "caption": "подпись к посту 600–1200 символов, с абзацами, в конце вопрос к аудитории",
      "hashtags": ["8–12 хэштегов без #, на русском и английском, включая казахстанские"]
    }}
  ],
  "reels": [  // ровно {n_reels} шт. — сценарии для съёмки с лицом, 30–45 секунд
    {{
      "title": "о чём ролик",
      "hook": "первая фраза, 2 секунды, цепляет",
      "script": "полный текст, который автор говорит в камеру",
      "on_screen": "текст на экране по ходу ролика",
      "caption": "подпись 200–500 символов + призыв",
      "hashtags": ["5–10 хэштегов без #"]
    }}
  ],
  "stories": ["5 идей для сторис на неделю, одной строкой каждая (опросы, закулисье, вопросы)"]
}}"""

REDO_PROMPT = """Вот пост-карусель в JSON:
{post}

Автор просит переделать его так: «{comment}»

Верни исправленный пост в том же JSON-формате (rubric, title, slides, cta, caption, hashtags)."""


def _strategy() -> str:
    with open(os.path.join(config.PROMPTS_DIR, "strategy.md"), encoding="utf-8") as f:
        return f.read()


def _system() -> str:
    return SYSTEM.format(strategy=_strategy())


def build_caption(post: dict) -> str:
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in post.get("hashtags", [])[:15])
    return f"{post.get('caption', '').strip()}\n\n{tags}".strip()[:2200]


def _render(post_id: str, post: dict, version: int = 1) -> list[str]:
    # Новая папка на каждую версию: GitHub кэширует картинки по ссылке несколько минут
    for old in os.listdir(config.MEDIA_DIR) if os.path.isdir(config.MEDIA_DIR) else []:
        if old.startswith(post_id + "-v"):
            shutil.rmtree(os.path.join(config.MEDIA_DIR, old))
    out = os.path.join(config.MEDIA_DIR, f"{post_id}-v{version}")
    paths = render.render_carousel(post, out)
    post["fresh"] = True  # картинки ещё не загружены на GitHub — публиковать в следующий запуск
    return [os.path.relpath(p, config.ROOT).replace(os.sep, "/") for p in paths]


def send_for_review(state: dict, post_id: str) -> None:
    p = state["posts"][post_id]
    if p.get("type") == "reel":
        kind = "🎬 Рилс"
    else:
        kind = "📝 Черновик"
        telegram.send_album([os.path.join(config.ROOT, rel) for rel in p["images"]])
    text = (f"{kind} {post_id}\nПлан публикации: {st.fmt_local(p['publish_at'])}\n\n"
            f"{build_caption(p)}")
    telegram.send_text(text, buttons=[
        [{"text": "✅ Одобрить", "callback_data": f"ok:{post_id}"},
         {"text": "🚀 Сейчас", "callback_data": f"now:{post_id}"}],
        [{"text": "✏️ Переделать", "callback_data": f"redo:{post_id}"},
         {"text": "🗑 Удалить", "callback_data": f"del:{post_id}"}],
    ])
    p["status"] = "review"


ONE_CAROUSEL_PROMPT = """Подготовь ОДИН пост-карусель для Instagram.

Рубрика на этот раз: {rubric}
Темы, которые уже были (не повторяй их и не делай похожие): {history}

Верни JSON строго такого вида:
{{
  "rubric": "короткое название рубрики, 1-3 слова",
  "title": "заголовок обложки, до 70 символов, цепляющий",
  "slides": [ {{"heading": "до 50 символов", "body": "2-4 коротких предложения, до 280 символов"}} ],
  "cta": "текст последнего слайда, до 120 символов",
  "caption": "подпись к посту 600-1200 символов, с абзацами, в конце вопрос к аудитории",
  "hashtags": ["8-12 хэштегов без #, на русском и английском, включая казахстанские"]
}}
slides: от 4 до 6 штук."""

REELS_PROMPT = """Подготовь {n_reels} сценария рилс для Instagram (съёмка с лицом, 30-45 секунд) и 5 идей для сторис.

Темы, которые уже были (не повторяй): {history}

Верни JSON строго такого вида:
{{
  "reels": [
    {{
      "title": "о чём ролик",
      "hook": "первая фраза, 2 секунды, цепляет",
      "script": "полный текст, который автор говорит в камеру",
      "on_screen": "текст на экране по ходу ролика",
      "caption": "подпись 200-500 символов + призыв",
      "hashtags": ["5-10 хэштегов без #"]
    }}
  ],
  "stories": ["5 идей для сторис, одной строкой каждая"]
}}"""


def generate_week(state: dict, n_carousels: int = 2, n_reels: int = 3) -> None:
    stamp = st.local_now().strftime("%Y%m%d")
    rubrics = ["Было → стало (разбор процесса или кейса)",
               "Инструменты и ИИ (конкретный приём для Google Таблиц/Excel)",
               "Системное мышление (операционка, процессы)",
               "Закулисье (как работаю, ошибки, путь)"]
    made = 0
    # Каждую карусель генерируем отдельным небольшим запросом и сразу шлём на проверку:
    # если один запрос упадёт по таймауту, остальные и уже готовые посты не теряются.
    for i in range(n_carousels):
        history = ", ".join(state["history_titles"][-40:]) or "пока нет"
        try:
            post = llm.ask_json(_system(), ONE_CAROUSEL_PROMPT.format(
                rubric=rubrics[i % len(rubrics)], history=history))
        except Exception as e:
            telegram.send_text(f"⚠️ Пост {i + 1} из {n_carousels} не сгенерировался ({e}). "
                               "Остальное продолжаю, этот добери командой /plan позже.")
            continue
        post_id = f"{stamp}-{i + 1}"
        post["images"] = _render(post_id, post)
        post["publish_at"] = st.next_slots(1, taken=taken_slots(state))[0]
        post["status"] = "draft"
        state["posts"][post_id] = post
        state["history_titles"].append(post.get("title", ""))
        send_for_review(state, post_id)
        made += 1

    # Рилсы и сторис — отдельным запросом
    history = ", ".join(state["history_titles"][-40:]) or "пока нет"
    try:
        plan = llm.ask_json(_system(), REELS_PROMPT.format(n_reels=n_reels, history=history))
    except Exception as e:
        telegram.send_text(f"⚠️ Сценарии рилс не сгенерировались ({e}). "
                           f"Карусели готовы ({made}). Рилсы добери командой /plan позже.")
        return
    reels = plan.get("reels", [])
    state["reels_plan"] = reels
    if reels:
        msg = ["🎬 Сценарии рилс на неделю. Сними и пришли видео сюда в бот — "
               "я предложу подпись и опубликую после твоего одобрения:"]
        for i, r in enumerate(reels, 1):
            state["history_titles"].append(r.get("title", ""))
            msg.append(f"\n— Рилс {i}: {r.get('title')}\n"
                       f"Крючок: {r.get('hook')}\n\nТекст:\n{r.get('script')}\n\n"
                       f"На экране: {r.get('on_screen')}\n\nПодпись:\n{r.get('caption')}")
        for chunk in _chunks("\n".join(msg)):
            telegram.send_text(chunk)
    if plan.get("stories"):
        telegram.send_text("📱 Идеи для сторис:\n" + "\n".join(f"• {s}" for s in plan["stories"]))


REEL_REDO_PROMPT = """Вот подпись к рилс:
{caption}

Хэштеги: {hashtags}

Автор просит переделать так: «{comment}»

Верни JSON: {{"caption": "...", "hashtags": ["без #"]}}"""


def redo(state: dict, post_id: str, comment: str) -> None:
    import json
    old = state["posts"][post_id]
    if old.get("type") == "reel":
        new = llm.ask_json(_system(), REEL_REDO_PROMPT.format(
            caption=old.get("caption", ""), hashtags=", ".join(old.get("hashtags", [])),
            comment=comment))
        old["caption"] = new.get("caption", old.get("caption", ""))
        old["hashtags"] = new.get("hashtags", old.get("hashtags", []))
        old["status"] = "draft"
        send_for_review(state, post_id)
        return
    keep = {k: old[k] for k in ("rubric", "title", "slides", "cta", "caption", "hashtags") if k in old}
    new = llm.ask_json(_system(), REDO_PROMPT.format(
        post=json.dumps(keep, ensure_ascii=False), comment=comment))
    new["publish_at"] = old["publish_at"]
    new["version"] = old.get("version", 1) + 1
    new["images"] = _render(post_id, new, new["version"])
    new["status"] = "draft"
    state["posts"][post_id] = new
    send_for_review(state, post_id)


def _chunks(text: str, size: int = 4000):
    while text:
        cut = text.rfind("\n", 0, size) if len(text) > size else len(text)
        cut = cut if cut > 0 else size
        yield text[:cut]
        text = text[cut:].lstrip("\n")


def taken_slots(state: dict) -> set:
    return {p["publish_at"] for p in state["posts"].values()
            if p["status"] in ("draft", "review", "approved")}


def create_reel(state: dict, video: dict, caption: str, title: str, hashtags=None) -> str:
    """Создаёт черновик рилс из присланного видео и отправляет на проверку."""
    n = sum(1 for p in state["posts"].values() if p.get("type") == "reel") + 1
    post_id = f"{st.local_now():%Y%m%d}-r{n}"
    state["posts"][post_id] = {
        "type": "reel",
        "title": title,
        "video_file_id": video["file_id"],
        "caption": caption,
        "hashtags": hashtags or [],
        "publish_at": st.next_slots(1, spec=config.REEL_SLOTS, taken=taken_slots(state))[0],
        "status": "draft",
    }
    send_for_review(state, post_id)
    return post_id
