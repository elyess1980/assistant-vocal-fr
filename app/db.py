import json
import os
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime

DB_PATH = os.getenv("DB_PATH", "/data/app.db")
_lock = threading.RLock()

JOURS = ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"]

DEFAULT_HORAIRES = {
    "0": [],
    "1": ["09:00-12:00", "14:00-18:00"],
    "2": ["09:00-12:00", "14:00-18:00"],
    "3": ["09:00-12:00", "14:00-18:00"],
    "4": ["09:00-12:00", "14:00-18:00"],
    "5": ["09:00-12:00", "14:00-18:00"],
    "6": ["09:00-12:00"],
}

DEFAULT_INFORMATIONS = (
    "Le Cabinet Dentaire des Lilas est ouvert du lundi au vendredi de 9h à 12h et de 14h à 18h, "
    "et le samedi de 9h à 12h. Le cabinet est fermé le dimanche.\n"
    "Adresse : 12 rue des Lilas, 75011 Paris.\n"
    "Téléphone : 01 23 45 67 89.\n"
    "Tarifs : consultation 30 euros, détartrage 60 euros, blanchiment 350 euros, urgence dentaire 40 euros.\n"
    "L'équipe est composée du docteur Claire Martin (chirurgien-dentiste) et de la docteure Julien Bernard (orthodontiste).\n"
    "Le cabinet accepte la carte vitale, les mutuelles et les paiements par carte bancaire ou en espèces.\n"
    "Les nouveaux patients sont les bienvenus. Le cabinet propose aussi des soins pour enfants à partir de 3 ans.\n"
    "En cas d'urgence dentaire en dehors des horaires, il faut s'adresser au service des urgences dentaires de l'hôpital le plus proche."
)

DEFAULT_SETTINGS = {
    "nom": "Cabinet Dentaire des Lilas",
    "activite": "Cabinet dentaire",
    "adresse": "12 rue des Lilas, 75011 Paris",
    "telephone": "01 23 45 67 89",
    "services": "Consultation, Détartrage, Blanchiment, Urgence dentaire",
    "informations": DEFAULT_INFORMATIONS,
    "duree_rdv": "30",
    "horaires": json.dumps(DEFAULT_HORAIRES),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL,
    telephone TEXT DEFAULT '',
    service TEXT DEFAULT '',
    date TEXT NOT NULL,
    heure TEXT NOT NULL,
    statut TEXT NOT NULL DEFAULT 'confirme',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT DEFAULT '',
    telephone TEXT DEFAULT '',
    contenu TEXT NOT NULL,
    traite INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    debut TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    fin TEXT,
    resume TEXT DEFAULT '',
    issue TEXT DEFAULT 'en_cours',
    transcript TEXT DEFAULT '[]'
);
"""
UNIQUE_APPOINTMENT_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_confirmed_slot "
    "ON appointments(date, heure) WHERE statut = 'confirme'"
)


def _connect():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _lock, closing(_connect()) as conn, conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "DELETE FROM appointments "
            "WHERE statut = 'confirme' AND id NOT IN ("
            "SELECT MIN(id) FROM appointments "
            "WHERE statut = 'confirme' GROUP BY date, heure)"
        )
        conn.execute(UNIQUE_APPOINTMENT_INDEX)
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (key, value))


def _to_min(hhmm):
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def _fmt(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _clean_horaires(horaires):
    if not isinstance(horaires, dict):
        return DEFAULT_HORAIRES
    out = {}
    for key in [str(i) for i in range(7)]:
        parts = []
        for item in horaires.get(key, []) or []:
            try:
                a, b = str(item).split("-")
                a_min, b_min = _to_min(a), _to_min(b)
                if 0 <= a_min < b_min <= 24 * 60:
                    parts.append(f"{_fmt(a_min)}-{_fmt(b_min)}")
            except Exception:
                continue
        out[key] = parts
    return out


def get_settings():
    with _lock, closing(_connect()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    data = dict(DEFAULT_SETTINGS)
    data.update({r["key"]: r["value"] for r in rows})
    try:
        horaires = json.loads(data.get("horaires") or "{}")
    except Exception:
        horaires = DEFAULT_HORAIRES
    data["horaires"] = _clean_horaires(horaires)
    try:
        data["duree_rdv"] = int(data.get("duree_rdv") or 30)
    except Exception:
        data["duree_rdv"] = 30
    return data


def update_settings(payload):
    allowed = {"nom", "activite", "adresse", "telephone", "services", "informations", "duree_rdv", "horaires"}
    with _lock, closing(_connect()) as conn, conn:
        for key, value in (payload or {}).items():
            if key not in allowed:
                continue
            if key == "horaires":
                value = json.dumps(_clean_horaires(value))
            elif key == "duree_rdv":
                try:
                    value = str(max(5, min(240, int(value))))
                except Exception:
                    value = "30"
            else:
                value = str(value)
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
    return get_settings()


def _day_intervals(horaires, d):
    key = str((d.weekday() + 1) % 7)
    out = []
    for part in horaires.get(key, []) or []:
        try:
            a, b = part.split("-")
            out.append((_to_min(a), _to_min(b)))
        except Exception:
            continue
    return out


def is_open_day(date_iso, settings=None):
    settings = settings or get_settings()
    return bool(_day_intervals(settings["horaires"], date.fromisoformat(date_iso)))


def slot_valid(date_iso, heure, duree):
    d = date.fromisoformat(date_iso)
    settings = get_settings()
    try:
        h, m = heure.split(":")
        t = int(h) * 60 + int(m)
    except Exception:
        return False
    if date_iso < date.today().isoformat() or t >= 24 * 60:
        return False
    if date_iso == date.today().isoformat():
        now = datetime.now()
        if t <= now.hour * 60 + now.minute + 15:
            return False
    for a, b in _day_intervals(settings["horaires"], d):
        if a <= t and t + duree <= b and (t - a) % duree == 0:
            return True
    return False


def free_slots(date_iso, duree=None, settings=None):
    settings = settings or get_settings()
    duree = int(duree or settings.get("duree_rdv") or 30)
    d = date.fromisoformat(date_iso)
    with _lock, closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT heure FROM appointments WHERE date = ? AND statut = 'confirme'", (date_iso,)
        ).fetchall()
    taken = {r["heure"] for r in rows}
    now = datetime.now()
    out = []
    for a, b in _day_intervals(settings["horaires"], d):
        t = a
        while t + duree <= b:
            label = _fmt(t)
            if label not in taken:
                if not (d == now.date() and t <= now.hour * 60 + now.minute + 15):
                    out.append(label)
            t += duree
    return out


def next_open_days(date_iso, count=3):
    d = date.fromisoformat(date_iso)
    settings = get_settings()
    found = []
    for i in range(0, 15):
        cand = d.fromordinal(d.toordinal() + i)
        if is_open_day(cand.isoformat(), settings):
            found.append(cand.isoformat())
            if len(found) >= count:
                break
    return found


def add_appointment(nom, telephone, service, date_iso, heure):
    settings = get_settings()
    duree = int(settings.get("duree_rdv") or 30)
    if not slot_valid(date_iso, heure, duree):
        return {"ok": False, "error": "creneau_invalide"}
    with _lock, closing(_connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            cur = conn.execute(
                "INSERT INTO appointments(nom, telephone, service, date, heure) "
                "VALUES(?, ?, ?, ?, ?)",
                (nom, telephone, service, date_iso, heure),
            )
            appt_id = cur.lastrowid
        except sqlite3.IntegrityError:
            return {"ok": False, "error": "deja_pris"}
    return {
        "ok": True,
        "appointment": {
            "id": appt_id,
            "nom": nom,
            "telephone": telephone,
            "service": service,
            "date": date_iso,
            "heure": heure,
            "statut": "confirme",
        },
    }


def list_appointments():
    with _lock, closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM appointments ORDER BY date, heure, id"
        ).fetchall()
    return [dict(r) for r in rows]


def cancel_appointment(appt_id):
    with _lock, closing(_connect()) as conn, conn:
        cur = conn.execute("DELETE FROM appointments WHERE id = ?", (appt_id,))
        return cur.rowcount > 0


def add_message(nom, telephone, contenu):
    with _lock, closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO messages(nom, telephone, contenu) VALUES(?, ?, ?)",
            (nom, telephone, contenu),
        )
        return cur.lastrowid


def list_messages():
    with _lock, closing(_connect()) as conn:
        rows = conn.execute("SELECT * FROM messages ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def set_message_done(msg_id, done=True):
    with _lock, closing(_connect()) as conn, conn:
        cur = conn.execute(
            "UPDATE messages SET traite = ? WHERE id = ?", (1 if done else 0, msg_id)
        )
        return cur.rowcount > 0


def create_call():
    with _lock, closing(_connect()) as conn, conn:
        cur = conn.execute("INSERT INTO calls(issue) VALUES('en_cours')")
        return cur.lastrowid


def update_call(call_id, history, resume="", issue=None, fin=None):
    if not call_id:
        return
    with _lock, closing(_connect()) as conn, conn:
        conn.execute(
            "UPDATE calls SET transcript = ?, resume = ? WHERE id = ?",
            (json.dumps(history, ensure_ascii=False), resume[:500], call_id),
        )
        if issue:
            conn.execute("UPDATE calls SET issue = ? WHERE id = ?", (issue, call_id))
        if fin:
            conn.execute("UPDATE calls SET fin = ? WHERE id = ?", (fin, call_id))


def list_calls(limit=50):
    with _lock, closing(_connect()) as conn:
        rows = conn.execute("SELECT * FROM calls ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        try:
            item["transcript"] = json.loads(item.get("transcript") or "[]")
        except Exception:
            item["transcript"] = []
        out.append(item)
    return out
