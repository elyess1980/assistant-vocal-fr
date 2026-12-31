import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import parsing_fr as pf

TODAY = date(2026, 12, 30)  # un mercredi


# ---------------------------------------------------------------- norm
def test_norm_retire_accents_et_ponctuation():
    assert pf.norm("Après-Demain") == "apres demain"
    assert pf.norm("Ça coûte 60 €") == "ca coute 60"
    assert pf.norm("") == ""


# ---------------------------------------------------------------- dates
DATE_CASES = [
    ("demain", date(2026, 12, 31)),
    ("après-demain", date(2027, 1, 1)),
    ("aujourd'hui", date(2026, 12, 30)),
    ("lundi", date(2027, 1, 4)),
    ("samedi", date(2027, 1, 2)),
    ("dimanche", date(2027, 1, 3)),
    ("le 15 janvier", date(2027, 1, 15)),
    ("15/01", date(2027, 1, 15)),
    ("15.01", date(2027, 1, 15)),
    ("dans 3 jours", date(2027, 1, 2)),
    ("dans une semaine", date(2027, 1, 6)),
    ("le 5", date(2027, 1, 5)),
    ("rendez-vous demain à 10 heures", date(2026, 12, 31)),
    ("un rendez-vous pour un détartrage le 20 janvier", date(2027, 1, 20)),
]

NO_DATE_CASES = ["bonjour", "je voudrais un rendez-vous", "10 heures", ""]


def test_parse_date():
    for text, expected in DATE_CASES:
        assert pf.parse_date(text, TODAY) == expected, text


def test_parse_date_aucune_date():
    for text in NO_DATE_CASES:
        assert pf.parse_date(text, TODAY) is None, text


# ---------------------------------------------------------------- heures
TIME_CASES = [
    ("10 heures", "10:00"),
    ("10h", "10:00"),
    ("10h30", "10:30"),
    ("10 h 30", "10:30"),
    ("11 heures 30", "11:30"),
    ("14h30", "14:30"),
    ("15h", "15:00"),
    ("14:30", "14:30"),
    ("midi", "12:00"),
    ("midi et demi", "12:30"),
    ("midi et demie", "12:30"),
    ("9h et quart", "09:15"),
    ("14h et demie", "14:30"),
    ("dix heures", "10:00"),
    ("quinze heures", "15:00"),
    ("vingt heures", "20:00"),
    ("sept heures et demie", "19:30"),
    ("demain à 14h30", "14:30"),
    ("à 10 heures", "10:00"),
]

NO_TIME_CASES = ["bonjour", "demain", "je voudrais détartrage", ""]


def test_parse_time():
    for text, expected in TIME_CASES:
        assert pf.parse_time(text) == expected, text


def test_parse_time_aucune_heure():
    for text in NO_TIME_CASES:
        assert pf.parse_time(text) is None, text


# ---------------------------------------------------------------- téléphones
PHONE_CASES = [
    ("06 12 34 56 78", "06 12 34 56 78"),
    ("0612345678", "06 12 34 56 78"),
    ("06.12.34.56.78", "06 12 34 56 78"),
    ("07 98 76 54 32", "07 98 76 54 32"),
    ("+33 6 12 34 56 78", "06 12 34 56 78"),
    ("+33612345678", "06 12 34 56 78"),
    ("mon numéro est 06 12 34 56 78", "06 12 34 56 78"),
]

NO_PHONE_CASES = ["bonjour", "sans numéro", "06 12 34 56 7", "123", ""]


def test_extract_phone():
    for text, expected in PHONE_CASES:
        assert pf.extract_phone(text) == expected, text


def test_extract_phone_aucun_numero():
    for text in NO_PHONE_CASES:
        assert pf.extract_phone(text) == "", text


# ---------------------------------------------------------------- noms
NAME_CASES = [
    ("au nom de Jean Dupont", "Jean Dupont"),
    ("je m'appelle Marie Curie", "Marie Curie"),
    ("je me nomme Paul Martin", "Paul Martin"),
    ("mon nom est Sophie Bernard", "Sophie Bernard"),
    ("c'est Jean Dupont qui appelle", "Jean Dupont"),
    ("au nom de Jean Dupont demain", "Jean Dupont"),
    ("Je m'appelle Marie Curie, mon numéro est 06 12 34 56 78", "Marie Curie"),
]

NO_NAME_CASES = ["bonjour", "je voudrais un rendez-vous", "oui", ""]


def test_extract_name():
    for text, expected in NAME_CASES:
        assert pf.extract_name(text) == expected, text


def test_extract_name_aucun_nom():
    for text in NO_NAME_CASES:
        assert pf.extract_name(text) == "", text


# ---------------------------------------------------------------- oui / non
YES_CASES = ["oui", "ouais", "d'accord", "parfait", "très bien", "ça me va", "ok", "exact"]
NO_CASES = ["non", "non merci", "pas du tout", "autre chose", "pas maintenant"]


def test_parse_yes():
    for text in YES_CASES:
        assert pf.parse_yes(text) is True, text


def test_parse_yes_negatifs():
    for text in NO_CASES:
        assert pf.parse_yes(text) is False, text


def test_parse_no():
    for text in NO_CASES:
        assert pf.parse_no(text) is True, text


def test_parse_no_negatifs():
    for text in YES_CASES:
        assert pf.parse_no(text) is False, text
