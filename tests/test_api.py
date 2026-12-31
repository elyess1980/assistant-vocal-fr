import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import HTTPException

os.environ["ADMIN_API_KEY"] = "test-secret"
main = importlib.import_module("app.main")


def test_admin_api_key_accepts_matching_key():
    assert main.require_admin("test-secret") is None


def test_admin_api_key_rejects_wrong_key():
    with pytest.raises(HTTPException) as exc:
        main.require_admin("wrong")
    assert exc.value.status_code == 401


def test_settings_payload_limits():
    payload = main.SettingsIn(nom="Cabinet", duree_rdv=45)
    assert payload.nom == "Cabinet"
    assert payload.duree_rdv == 45
