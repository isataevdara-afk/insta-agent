"""Публикация в Instagram через официальный API (вход через Instagram,
профессиональный аккаунт «Автор» или «Бизнес»)."""
import time

import requests

from . import config


HOSTS = ["graph.facebook.com", "graph.instagram.com"]
_host_cache = {}


def _probe(host: str) -> str:
    """Проверяет, отвечает ли аккаунт через этот адрес API. Возвращает '' или текст ошибки."""
    try:
        r = requests.get(f"https://{host}/{config.IG_API_VERSION}/{config.IG_USER_ID or 'me'}",
                         params={"fields": "username", "access_token": config.IG_ACCESS_TOKEN},
                         timeout=60)
        d = r.json()
        if "error" in d:
            e = d["error"]
            return f"{e.get('message')} [code={e.get('code')}, subcode={e.get('error_subcode')}]"
        return ""
    except Exception as ex:
        return str(ex)


def _host() -> str:
    """Выбирает рабочий адрес API: сначала тот, что подходит токену, потом второй."""
    if "host" not in _host_cache:
        order = [config.IG_API_HOST] + [h for h in HOSTS if h != config.IG_API_HOST]
        _host_cache["host"] = next((h for h in order if not _probe(h)), config.IG_API_HOST)
    return _host_cache["host"]


def _try_container(url: str) -> str:
    """Создаёт фото-контейнер БЕЗ публикации (он сам исчезнет через сутки)."""
    try:
        r = requests.post(f"https://{_host()}/{config.IG_API_VERSION}/{user_id()}/media",
                          data={"image_url": url, "access_token": config.IG_ACCESS_TOKEN},
                          timeout=120).json()
        if "error" in r:
            e = r["error"]
            return f"❌ {e.get('message')} [code={e.get('code')}, subcode={e.get('error_subcode')}]"
        return "✅ Instagram принял картинку"
    except Exception as ex:
        return f"❌ {ex}"


TEST_IMAGE = "https://upload.wikimedia.org/wikipedia/commons/a/a9/Example.jpg"


def diagnose(sample_rel: str | None = None) -> str:
    """Текст для команды /check: что отвечает Instagram, без секретов."""
    lines = [f"ID аккаунта: {config.IG_USER_ID or 'не задан'}",
             f"Токен: начинается с {config.IG_ACCESS_TOKEN[:3] or '—'}, длина {len(config.IG_ACCESS_TOKEN)}"]
    for h in HOSTS:
        err = _probe(h)
        lines.append(f"{h}: {'✅ доступ есть' if not err else '❌ ' + err}")
    try:
        host = _host()
        r = requests.get(f"https://{host}/{config.IG_API_VERSION}/{user_id()}/content_publishing_limit",
                         params={"fields": "quota_usage,config", "access_token": config.IG_ACCESS_TOKEN},
                         timeout=60).json()
        lines.append(f"Лимит публикаций ({host}): {r.get('data') or r.get('error', {}).get('message')}")
    except Exception as ex:
        lines.append(f"Лимит публикаций: ошибка {ex}")
    lines.append("\nТест загрузки (без публикации):")
    lines.append(f"• картинка Википедии: {_try_container(TEST_IMAGE)}")
    if sample_rel and config.GITHUB_REPOSITORY:
        lines.append(f"• наша картинка с GitHub: {_try_container(config.public_url(sample_rel))}")
        cdn = f"https://cdn.jsdelivr.net/gh/{config.GITHUB_REPOSITORY}@{config.GITHUB_BRANCH}/{sample_rel}"
        lines.append(f"• наша картинка через CDN: {_try_container(cdn)}")
    return "\n".join(lines)


def _url(path: str, version: str | None = None) -> str:
    return f"https://{_host()}/{version or config.IG_API_VERSION}/{path}"


def _req(method: str, path: str, _version: str | None = None, **params):
    params["access_token"] = config.IG_ACCESS_TOKEN
    # media_publish не повторяем — иначе можно опубликовать пост дважды
    tries = 1 if path.endswith("media_publish") else 4
    for attempt in range(tries):
        try:
            r = requests.request(method, _url(path, _version), params=params if method == "GET" else None,
                                 data=params if method == "POST" else None, timeout=120)
            break
        except (requests.ConnectionError, requests.Timeout):
            if attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))
    data = r.json()
    if "error" in data:
        e = data["error"]
        details = ", ".join(f"{k}={e[k]}" for k in ("code", "error_subcode", "type") if k in e)
        user_msg = e.get("error_user_title") or e.get("error_user_msg") or ""
        what = "публикация" if path.endswith("media_publish") else (
            "загрузка медиа" if path.endswith("/media") else f"запрос {path.split('/')[-1]}")
        raise RuntimeError(f"Instagram API ({what}): {e.get('message')} [{details}] {user_msg}".strip())
    return data


def user_id() -> str:
    if config.IG_USER_ID:
        return config.IG_USER_ID
    return _req("GET", "me", fields="user_id,username")["user_id"]


def _wait_ready(container_id: str, timeout_s: int = 300):
    start = time.time()
    while time.time() - start < timeout_s:
        status = _req("GET", container_id, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Контейнер {container_id}: {status}")
        time.sleep(5)
    raise RuntimeError("Instagram слишком долго обрабатывает медиа")


# Варианты создания элементов карусели: API Meta на разных аккаунтах принимает разные
CAROUSEL_VARIANTS = [
    {"name": "стандарт", "version": None, "extra": {}},
    {"name": "с типом IMAGE", "version": None, "extra": {"media_type": "IMAGE"}},
    {"name": "v21 стандарт", "version": "v21.0", "extra": {}},
    {"name": "v21 с типом IMAGE", "version": "v21.0", "extra": {"media_type": "IMAGE"}},
]


def _child(uid: str, url: str, variant: dict) -> str:
    return _req("POST", f"{uid}/media", _version=variant["version"], image_url=url,
                is_carousel_item="true", **variant["extra"])["id"]


def publish_carousel(image_urls: list[str], caption: str, preferred: str | None = None) -> tuple[str, str]:
    """Публикует карусель (2–10 JPEG по публичным ссылкам).
    Возвращает (id поста, название сработавшего варианта)."""
    if config.DRY_RUN:
        print(f"[DRY_RUN instagram] карусель из {len(image_urls)} фото:\n{caption[:200]}")
        return "dry-run", "dry-run"
    uid = user_id()
    urls = image_urls[:10]
    variants = sorted(CAROUSEL_VARIANTS, key=lambda v: v["name"] != preferred)
    errors, variant, first = [], None, None
    for v in variants:
        try:
            first = _child(uid, urls[0], v)
            variant = v
            break
        except RuntimeError as e:
            errors.append(f"{v['name']}: {e}")
    if not variant:
        raise RuntimeError("ни один вариант карусели не прошёл:\n" + "\n".join(errors))
    children = [first] + [_child(uid, u, variant) for u in urls[1:]]
    for c in children:
        _wait_ready(c)
    container = _req("POST", f"{uid}/media", _version=variant["version"], media_type="CAROUSEL",
                     children=",".join(children), caption=caption)
    _wait_ready(container["id"])
    media_id = _req("POST", f"{uid}/media_publish", _version=variant["version"],
                    creation_id=container["id"])["id"]
    return media_id, variant["name"]


def refresh_token() -> str:
    """Продлевает долгоживущий токен ещё на 60 дней, возвращает новый."""
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token",
                             "access_token": config.IG_ACCESS_TOKEN}, timeout=60)
    data = r.json()
    if "access_token" not in data:
        raise RuntimeError(f"Не удалось продлить токен: {data}")
    return data["access_token"]


def publish_reel(video: bytes, caption: str) -> str:
    """Публикует рилс: загружает видео напрямую в Instagram (без публичной ссылки)."""
    if config.DRY_RUN:
        print(f"[DRY_RUN instagram] рилс {len(video) // 1024} КБ:\n{caption[:200]}")
        return "dry-run"
    uid = user_id()
    c = _req("POST", f"{uid}/media", media_type="REELS", upload_type="resumable",
             caption=caption, share_to_feed="true")
    # Instagram возвращает точный адрес загрузки в поле uri
    upload_url = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{config.IG_API_VERSION}/{c['id']}"
    r = requests.post(
        upload_url,
        headers={"Authorization": f"OAuth {config.IG_ACCESS_TOKEN}",
                 "offset": "0", "file_size": str(len(video))},
        data=video, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f"Загрузка видео: {r.status_code} {r.text[:300]}")
    _wait_ready(c["id"], timeout_s=900)  # видео обрабатывается дольше
    return _req("POST", f"{uid}/media_publish", creation_id=c["id"])["id"]
