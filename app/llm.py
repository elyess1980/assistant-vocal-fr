import os
import time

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


def warm(timeout=420.0, attempts=2):
    """Charge le modele en memoire au demarrage pour eviter le delai du premier appel.

    Le chargement peut prendre plusieurs minutes sur un disque lent : on ne
    l'interrompt pas trop tot, sinon le serveur Ollama peut rester bloque.
    """
    for i in range(attempts):
        try:
            chat([{"role": "user", "content": "Bonjour."}], max_tokens=5, timeout=timeout)
            return True
        except Exception:
            time.sleep(5)
    return False


def chat(messages, max_tokens=140, timeout=150.0):
    payload = {
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "keep_alive": "12h",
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
