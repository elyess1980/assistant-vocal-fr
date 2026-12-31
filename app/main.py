import os
import tempfile
import threading
from contextlib import asynccontextmanager
import csv
import io
import secrets

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent, db, llm, stt, tts

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


_warm_done = threading.Event()
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()


def require_admin(x_api_key: str | None = Header(default=None)):
    if not ADMIN_API_KEY:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Cle d'administration requise")


@asynccontextmanager
async def lifespan(_app):
    db.init_db()

    def warm():
        try:
            stt.load()
        except Exception as exc:  # pragma: no cover
            print("Chargement Whisper impossible :", exc)
        tts.warm()
        llm.warm()
        _warm_done.set()

    threading.Thread(target=warm, daemon=True).start()
    yield


app = FastAPI(title="Assistante Vocale FR", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatIn(BaseModel):
    session_id: str
    text: str = Field(min_length=1, max_length=2000)


class EndIn(BaseModel):
    session_id: str


class SettingsIn(BaseModel):
    nom: str = Field(default="", max_length=120)
    activite: str = Field(default="", max_length=120)
    adresse: str = Field(default="", max_length=250)
    telephone: str = Field(default="", max_length=40)
    services: str = Field(default="", max_length=1000)
    informations: str = Field(default="", max_length=20000)
    duree_rdv: int = Field(default=30, ge=5, le=240)
    horaires: dict = Field(default_factory=dict)


@app.exception_handler(Exception)
async def unhandled_exception(_request, exc):  # pragma: no cover
    return JSONResponse(status_code=500, content={"detail": "Erreur interne"})


@app.get("/")
def home():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "llm_ready": llm.model_ready() and _warm_done.is_set(),
        "model": llm.MODEL,
        "stt_model": stt.MODEL_NAME,
        "stt_ready": stt.is_ready(),
    }


@app.post("/api/session")
def new_session():
    session, greeting, parts = agent.new_session()
    return {
        "session_id": session["id"],
        "greeting": greeting,
        "audio": parts[0] if parts else None,
        "audio_parts": parts,
    }


@app.post("/api/chat")
def chat(payload: ChatIn):
    result = agent.handle_text(payload.session_id, payload.text)
    if result is None:
        raise HTTPException(status_code=404, detail="Session inconnue ou terminée")
    return result


@app.post("/api/voice")
async def voice(session_id: str = Form(...), file: UploadFile = File(...)):
    session = agent.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session inconnue ou terminée")
    suffix = os.path.splitext(file.filename or "audio.webm")[1] or ".webm"
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="appel_")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(await file.read())
        try:
            settings = db.get_settings()
            services = [s.strip() for s in (settings.get("services") or "").split(",") if s.strip()]
            prompt = ""
            if services:
                activite = (settings.get("activite") or "").strip()
                prompt = (f"{activite}. " if activite else "") + "Services proposés : " + ", ".join(services) + "."
            transcript = stt.transcribe(path, initial_prompt=prompt)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Transcription impossible : {exc}")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    result = agent.handle_text(session_id, transcript or "")
    if result is None:
        raise HTTPException(status_code=404, detail="Session inconnue ou terminée")
    result["transcript"] = transcript
    return result


@app.post("/api/end")
def end(payload: EndIn):
    return {"ok": agent.end_session(payload.session_id)}


@app.get("/api/calls", dependencies=[Depends(require_admin)])
def calls():
    return db.list_calls()

@app.get("/api/appointments", dependencies=[Depends(require_admin)])
def appointments():
    return db.list_appointments()

@app.delete("/api/appointments/{appt_id}", dependencies=[Depends(require_admin)])
def delete_appointment(appt_id: int):
    if not db.cancel_appointment(appt_id):
        raise HTTPException(status_code=404, detail="Rendez-vous introuvable")
    return {"ok": True}


@app.get("/api/messages", dependencies=[Depends(require_admin)])
def messages():
    return db.list_messages()

@app.post("/api/messages/{msg_id}/done", dependencies=[Depends(require_admin)])
def message_done(msg_id: int):
    if not db.set_message_done(msg_id, True):
        raise HTTPException(status_code=404, detail="Message introuvable")
    return {"ok": True}


@app.get("/api/settings", dependencies=[Depends(require_admin)])
def get_settings():
    return db.get_settings()

@app.put("/api/settings", dependencies=[Depends(require_admin)])
def put_settings(payload: SettingsIn):
    data = payload.model_dump()
    horaires = data.get("horaires")
    if isinstance(horaires, dict):
        data["horaires"] = horaires
    return db.update_settings(data)


def _csv_response(filename, columns, rows):
    output = io.StringIO()
    # separateur ';' : compatible Excel francais (cf. issue #6)
    writer = csv.DictWriter(output, fieldnames=columns, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/appointments/export", dependencies=[Depends(require_admin)])
def export_appointments():
    columns = ["id", "date", "heure", "nom", "telephone", "service", "statut", "created_at"]
    return _csv_response("rendez-vous.csv", columns, db.list_appointments())


@app.get("/api/messages/export", dependencies=[Depends(require_admin)])
def export_messages():
    columns = ["id", "nom", "telephone", "contenu", "traite", "created_at"]
    return _csv_response("messages.csv", columns, db.list_messages())
