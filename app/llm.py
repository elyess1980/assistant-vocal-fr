import os

import httpx

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434").rstrip("/")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b-instruct")


class LLMError(RuntimeError):
    pass


def model_ready():
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3.0)
        r.raise_for_status()
        names = [m.get("name", "") for m in r.json().get("models", [])]
    except Exception:
        return False
    candidates = {MODEL, MODEL + ":latest"}
    base = MODEL.split(":")[0]
    return any(n in candidates or n.split(":")[0] == base for n in names)


def chat(messages, max_tokens=140, timeout=90.0):
    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "keep_alive": "30m",
        "options": {
            "temperature": 0.2,
            "top_p": 0.9,
            "num_ctx": 2048,
            "num_predict": max_tokens,
        },
    }
    try:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=timeout)
        r.raise_for_status()
        text = (r.json().get("message") or {}).get("content", "").strip()
    except Exception as exc:
        raise LLMError(str(exc)) from exc
    if not text:
        raise LLMError("reponse vide")
    return text
