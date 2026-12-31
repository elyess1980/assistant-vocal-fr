import base64
import io
import os
import re
import threading
import wave
from functools import lru_cache

try:
    from piper_tts import PiperVoice
except ImportError:  # anciennes versions de piper-tts
    try:
        from piper import PiperVoice
    except ImportError:
        from piper.voice import PiperVoice

VOICE_PATH = os.getenv("PIPER_VOICE", "/app/voices/fr_FR-siwis-medium.onnx")

_voice = None
_voice_lock = threading.Lock()
_synth_lock = threading.Lock()


def _get_voice():
    global _voice
    with _voice_lock:
        if _voice is None:
            _voice = PiperVoice.load(VOICE_PATH)
    return _voice


@lru_cache(maxsize=128)
def synth_bytes(text):
    text = (text or "").strip()
    if not text:
        return b""
    if len(text) > 500:
        text = text[:497].rsplit(" ", 1)[0] + "..."
    voice = _get_voice()
    buf = io.BytesIO()
    with _synth_lock:
        with wave.open(buf, "wb") as wav_file:
            if hasattr(voice, "synthesize_wav"):
                voice.synthesize_wav(text, wav_file)
            else:
                voice.synthesize(text, wav_file)
    return buf.getvalue()


def synth_data_uri(text):
    try:
        data = synth_bytes(text)
    except Exception:
        return None
    if not data:
        return None
    return "data:audio/wav;base64," + base64.b64encode(data).decode("ascii")


def split_sentences(text, max_parts=8):
    """Decoupe un texte en phrases pour permettre une lecture par morceaux."""
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    if not parts:
        return []
    if len(parts) > max_parts:
        parts = parts[:max_parts - 1] + [" ".join(parts[max_parts - 1:])]
    return parts


def synth_data_uri_parts(text):
    """Synthese phrase par phrase : la lecture peut commencer des la premiere."""
    uris = []
    for part in split_sentences(text):
        uri = synth_data_uri(part)
        if uri:
            uris.append(uri)
    return uris


@lru_cache(maxsize=128)
def synth_merged_data_uri(text):
    """Concatene les phrases synthétisées en un seul WAV pour les passerelles."""
    chunks = []
    params = None
    for part in split_sentences(text):
        wav_bytes = synth_bytes(part)
        if not wav_bytes:
            continue
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
                if params is None:
                    params = wav.getparams()
                chunks.append(wav.readframes(wav.getnframes()))
        except Exception:
            continue
    if not chunks or params is None:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams(params)
        for chunk in chunks:
            out.writeframesraw(chunk)
        out.writeframes(b"")
    return "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def warm():
    """Charge la voix et precalcul un court texte pour eviter le delai du premier appel."""
    try:
        synth_bytes("Bonjour, je suis l'assistante vocale.")
    except Exception:
        pass
