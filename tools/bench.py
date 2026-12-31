"""Mesure la duree reelle de chaque etape de l'assistante, via HTTP.

S'utilise depuis l'hote (ou depuis le conteneur) contre l'application en cours :
    python tools/bench.py [fichier.wav] [--url http://localhost:8080]

Le fichier .wav est optionnel : fourni, il mesure aussi la boucle vocale
complete (reconnaissance + agent + voix de synthese).
"""
import argparse
import json
import time
import urllib.request
import uuid


def post_json(url, payload, timeout=300):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_multipart(url, fields, file_field, file_path, timeout=600):
    boundary = "----bench" + uuid.uuid4().hex
    body = b""
    for name, value in fields.items():
        body += (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n"
        ).encode("utf-8")
    body += (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"audio.wav\"\r\n"
        f"Content-Type: audio/wav\r\n\r\n"
    ).encode("utf-8")
    with open(file_path, "rb") as f:
        body += f.read()
    body += f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def bench(label, fn):
    start = time.perf_counter()
    try:
        result = fn()
        ok = True
    except Exception as exc:
        result, ok = str(exc), False
    dt = time.perf_counter() - start
    etat = "OK " if ok else "ERREUR"
    print(f"{etat} {label:<46} {dt:7.2f} s   {str(result)[:70]}")
    return dt


def wait_ready(url, max_seconds=300):
    print("Attente que l'assistante soit prete (modeles charges)...")
    start = time.time()
    while time.time() - start < max_seconds:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=5) as resp:
                h = json.loads(resp.read().decode("utf-8"))
            if h.get("llm_ready") and h.get("stt_ready"):
                print(f"Prete en {time.time() - start:.1f} s (modele IA: {h.get('model')}, STT: {h.get('stt_model')})")
                return True
        except Exception:
            pass
        time.sleep(3)
    print("ATTENTION : l'assistante ne repond pas prete ; les mesures seront faussees par les chargements.")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", nargs="?", default="")
    parser.add_argument("--url", default="http://localhost:8080")
    args = parser.parse_args()

    print("Benchmark de l'assistante vocale (parcours HTTP reel)")
    print("-" * 105)
    wait_ready(args.url)
    print("-" * 105)

    state = {}

    def new_session():
        res = post_json(args.url + "/api/session", {})
        state["sid"] = res["session_id"]
        return f"accueil en {len(res.get('audio_parts') or [])} morceaux audio"

    bench("Nouvelle session (accueil + synthese vocale)", new_session)
    bench(
        "Message agent : prise de RDV (sans IA)",
        lambda: (
            lambda r: f"etat={r['state']} · {r['reply'][:60]}"
        )(post_json(args.url + "/api/chat", {"session_id": state["sid"], "text": "je voudrais un rendez-vous demain a 10 heures"})),
    )
    bench(
        "Question rapide : horaires (sans IA)",
        lambda: (
            lambda r: f"etat={r['state']} · {r['reply'][:60]}"
        )(post_json(args.url + "/api/chat", {"session_id": state["sid"], "text": "quels sont vos horaires ?"})),
    )
    if args.wav:
        bench(
            "Boucle vocale complete (reconnaissance + agent + voix)",
            lambda: (
                lambda r: f"entendu : {r.get('transcript', '')[:60]}"
            )(post_multipart(args.url + "/api/voice", {"session_id": state["sid"]}, "file", args.wav)),
        )
    else:
        print("INFO Pas de fichier .wav fourni : boucle vocale non mesuree (usage : bench.py test.wav).")
    post_json(args.url + "/api/end", {"session_id": state["sid"]})

    print("-" * 105)
    print("Reportez ces chiffres dans l'issue #3 avec : CPU, RAM, WHISPER_MODEL, OLLAMA_MODEL.")


if __name__ == "__main__":
    main()
