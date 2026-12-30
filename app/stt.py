import os
import threading

from faster_whisper import WhisperModel

MODEL_NAME = os.getenv("WHISPER_MODEL", "base")
CACHE = os.getenv("WHISPER_CACHE", "/models/whisper")
COMPUTE = os.getenv("WHISPER_COMPUTE", "int8")
THREADS = int(os.getenv("WHISPER_THREADS", "2"))
LOCAL_ONLY = os.getenv("WHISPER_LOCAL_ONLY", "1") == "1"

_model = None
_lock = threading.Lock()


def is_ready():
    return _model is not None


def load():
    global _model
    with _lock:
        if _model is None:
            kwargs = dict(
                device="cpu",
                compute_type=COMPUTE,
                download_root=CACHE,
                cpu_threads=THREADS,
            )
            if LOCAL_ONLY:
                try:
                    _model = WhisperModel(MODEL_NAME, local_files_only=True, **kwargs)
                    return _model
                except Exception:
                    pass
            _model = WhisperModel(MODEL_NAME, **kwargs)
    return _model


def transcribe(path, initial_prompt=None):
    model = load()
    segments, _info = model.transcribe(
        path,
        language="fr",
        beam_size=1,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=initial_prompt or None,
    )
    return " ".join(seg.text.strip() for seg in segments).strip()
