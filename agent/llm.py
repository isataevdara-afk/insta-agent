"""Обращение к ИИ. Возвращает разобранный JSON."""
import json
import re
import time

import requests

from . import config


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def _gemini(system: str, user: str) -> str:
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{config.GEMINI_MODEL}:generateContent")
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
    }
    r = requests.post(url, json=body, timeout=180,
                      headers={"x-goog-api-key": config.GEMINI_API_KEY})
    if r.status_code != 200:
        raise RuntimeError(f"Gemini API {r.status_code}: {r.text[:500]}")
    data = r.json()
    return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])


def _claude(system: str, user: str) -> str:
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": config.ANTHROPIC_API_KEY,
                 "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": config.CLAUDE_MODEL, "max_tokens": 8000, "system": system,
              "messages": [{"role": "user", "content": user + "\n\nОтветь только JSON."}]},
        timeout=180,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Claude API {r.status_code}: {r.text[:500]}")
    return "".join(b.get("text", "") for b in r.json()["content"])


def ask_json(system: str, user: str, retries: int = 3):
    fn = _claude if config.LLM_PROVIDER == "claude" else _gemini
    last = None
    for attempt in range(retries):
        try:
            return _extract_json(fn(system, user))
        except Exception as e:  # сеть, лимиты, кривой JSON
            last = e
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"ИИ не ответил после {retries} попыток: {last}")
