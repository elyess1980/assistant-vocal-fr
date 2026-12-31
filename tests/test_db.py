import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db


def setup_module():
    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    handle.close()
    os.environ["DB_PATH"] = handle.name
    db.DB_PATH = handle.name
    db.init_db()


def teardown_module():
    path = os.environ.get("DB_PATH")
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def test_settings_defaults_and_update():
    settings = db.get_settings()
    assert settings["nom"]
    settings = db.update_settings({"duree_rdv": 999, "horaires": {"1": ["bad", "09:00-12:00"]}})
    assert settings["duree_rdv"] == 240
    assert settings["horaires"]["1"] == ["09:00-12:00"]


def test_confirmed_appointment_slot_is_unique():
    db.update_settings({
        "horaires": {"1": ["09:00-12:00"]},
        "duree_rdv": 30,
    })
    first = db.add_appointment("Alice", "0612345678", "Consultation", "2027-01-04", "09:00")
    assert first["ok"]
    second = db.add_appointment("Bob", "0687654321", "Consultation", "2027-01-04", "09:00")
    assert not second["ok"]
    assert second["error"] == "deja_pris"
