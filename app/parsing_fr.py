import re
import unicodedata
from datetime import date, timedelta

MOIS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
}

JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

MOIS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]
JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def norm(text):
    s = unicodedata.normalize("NFD", text or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def date_fr(date_iso):
    d = date.fromisoformat(date_iso)
    return f"{JOURS_FR[d.weekday()]} {d.day} {MOIS_FR[d.month - 1]}"


def date_fr_court(date_iso):
    d = date.fromisoformat(date_iso)
    return f"{JOURS_FR[d.weekday()]} {d.day}/{d.month}"


_WORD_NUMS = {
    "zero": 0, "une": 1, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
    "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16,
    "dix sept": 17, "dix huit": 18, "dix neuf": 19, "vingt": 20,
    "vingt et une": 21, "vingt et un": 21, "vingt deux": 22, "vingt trois": 23,
}
_WORD_NUM_ALT = "|".join(sorted((re.escape(k) for k in _WORD_NUMS), key=len, reverse=True))

_MIN_WORDS = {
    "cinq": 5, "dix": 10, "quinze": 15, "vingt": 20, "vingt cinq": 25,
    "trente": 30, "trente cinq": 35, "quarante": 40, "quarante cinq": 45, "cinquante": 50,
}
_MIN_ALT = "|".join(sorted((re.escape(k) for k in _MIN_WORDS), key=len, reverse=True))

_YES = [
    "oui", "ouais", "ouai", "d accord", "daccord", "accord", "c est bon", "cest bon",
    "parfait", "tres bien", "ca me va", "ca marche", "confirme", "je confirme", "valide",
    "exact", "ok", "okay", "oui c est ca", "c est exact", "tout a fait", "bien sur",
]
_NO = [
    "non", "non merci", "pas du tout", "ca ne va pas", "ce n est pas bon", "pas bon",
    "annule", "annuler", "autre", "changer", "je veux changer", "pas ce", "negatif",
    "malheureusement non", "pas maintenant",
]


def _has_phrase(text, phrase):
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def parse_yes(text):
    t = norm(text)
    return any(_has_phrase(t, p) for p in _YES)


def parse_no(text):
    t = norm(text)
    return any(_has_phrase(t, p) for p in _NO)


def _safe_date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(text, today=None):
    today = today or date.today()
    raw = (text or "").strip()
    t = norm(text)
    if not t and not raw:
        return None

    # Dates numeriques (15/01, 15.01, 15/01/2027) : sur le texte brut,
    # car norm() supprime les separateurs. Le "lookahead" final evite de
    # confondre un numero de telephone (06.12.34.56.78) avec une date.
    m = re.search(r"\b(\d{1,2})\s*[/.]\s*(\d{1,2})(?!\d)(?:\s*[/.]\s*(\d{2,4}))?(?!\s*[./]\s*\d)", raw)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = today.year
        if m.group(3):
            year = int(m.group(3))
            if year < 100:
                year += 2000
        d = _safe_date(year, month, day)
        if d and not m.group(3) and d < today:
            d2 = _safe_date(year + 1, month, day)
            if d2:
                d = d2
        if d:
            return d

    m = re.search(r"\b(\d{1,2})(?:er)?\s+(janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\b", t)
    if m:
        d = _safe_date(today.year, MOIS[m.group(2)], int(m.group(1)))
        if d:
            if d < today:
                d2 = _safe_date(today.year + 1, MOIS[m.group(2)], int(m.group(1)))
                if d2:
                    d = d2
            return d

    if "apres demain" in t:
        return today + timedelta(days=2)
    if "aujourd hui" in t or "aujourdhui" in t:
        return today
    if "demain" in t:
        return today + timedelta(days=1)
    m = re.search(r"\bdans\s+(\d+|une|un|deux|trois|quatre|cinq|six|sept)\s+jours?\b", t)
    if m:
        v = m.group(1)
        n = int(v) if v.isdigit() else _WORD_NUMS.get(v, 1)
        return today + timedelta(days=n)
    if re.search(r"\bdans\s+une\s+semaine\b", t):
        return today + timedelta(days=7)

    for i, name in enumerate(JOURS_SEMAINE):
        if re.search(r"\b" + name + r"\b", t):
            delta = (i - today.weekday()) % 7
            if delta == 0 and ("prochain" in t):
                delta = 7
            return today + timedelta(days=delta)

    m = re.search(r"\b(?:le|pour le|au)\s+(\d{1,2})(?:er)?\b", t)
    if m:
        day = int(m.group(1))
        y, mo = today.year, today.month
        d = _safe_date(y, mo, day)
        if not d or d < today:
            mo += 1
            if mo > 12:
                mo = 1
                y += 1
            d = _safe_date(y, mo, day)
        if d:
            return d
    return None


def _extract_time_from(norm_text, start_index, hour):
    if hour < 0 or hour > 23:
        return None
    ctx = norm_text[start_index:]
    minutes = 0
    m = re.match(r"\s*(\d{2})\b", ctx)
    if m:
        minutes = int(m.group(1))
    else:
        m = re.match(r"\s*(" + _MIN_ALT + r")\b", ctx)
        if m:
            minutes = _MIN_WORDS[m.group(1)]
    if "moins le quart" in ctx[:40]:
        minutes -= 15
    elif "et quart" in ctx[:40]:
        minutes += 15
    elif "et demie" in ctx[:40] or "et demi" in ctx[:40]:
        minutes += 30
    if minutes >= 60:
        hour += minutes // 60
        minutes = minutes % 60
    if minutes < 0:
        hour -= 1
        minutes += 60
    if 1 <= hour <= 7:
        hour += 12
    if hour > 23:
        return None
    return f"{hour:02d}:{minutes:02d}"


def parse_time(text):
    raw = (text or "").strip()
    t = norm(text)
    if not t:
        return None

    # Heure numerique avec deux-points (14:30) : sur le texte brut,
    # car norm() supprime les ":".
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", raw)
    if m:
        hour, minutes = int(m.group(1)), int(m.group(2))
        if 1 <= hour <= 7:
            hour += 12
        if 0 <= hour <= 23 and 0 <= minutes <= 59:
            return f"{hour:02d}:{minutes:02d}"

    if re.search(r"\bmidi et demie?\b", t):
        return "12:30"
    if re.search(r"\bmidi\b", t):
        return "12:00"
    if re.search(r"\bminuit\b", t):
        return "00:00"

    m = re.search(r"\b(\d{1,2})\s*h(?:\s*(\d{2}))?\b", t)
    if m:
        hour = int(m.group(1))
        if m.group(2):
            minutes = int(m.group(2))
            if 1 <= hour <= 7:
                hour += 12
            if 0 <= hour <= 23 and 0 <= minutes <= 59:
                return f"{hour:02d}:{minutes:02d}"
        else:
            res = _extract_time_from(t, m.end(), hour)
            if res:
                return res

    m = re.search(r"\b(\d{1,2})\s*heures?\b", t)
    if m:
        res = _extract_time_from(t, m.end(), int(m.group(1)))
        if res:
            return res

    m = re.search(r"\b(" + _WORD_NUM_ALT + r")\s*(?:h|heures?)\b", t)
    if m:
        res = _extract_time_from(t, m.end(), _WORD_NUMS[m.group(1)])
        if res:
            return res
    return None


def extract_phone(text):
    m = re.search(r"(?:\+33|0)\s?[1-9](?:[\s.-]?\d{2}){4}", text or "")
    if not m:
        m = re.search(r"\b\d{10}\b", text or "")
    if not m:
        return ""
    raw = m.group(0)
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+33"):
        digits = "0" + digits[2:]
    if len(digits) == 10:
        return " ".join(digits[i:i + 2] for i in range(0, 10, 2))
    return raw.strip()


def extract_name(text):
    patterns = [
        r"au nom de\s+([A-Za-zÀ-ÿ' -]{2,40})",
        r"je m'?appelle\s+([A-Za-zÀ-ÿ' -]{2,40})",
        r"je me nomme\s+([A-Za-zÀ-ÿ' -]{2,40})",
        r"mon nom est\s+([A-Za-zÀ-ÿ' -]{2,40})",
        r"c'?est\s+([A-Za-zÀ-ÿ' -]{2,40})\s+(?:qui|au téléphone|à l'appareil)",
    ]
    for pat in patterns:
        m = re.search(pat, text or "", flags=re.IGNORECASE)
        if m:
            return _clean_name(m.group(1))
    return ""


def _clean_name(value):
    v = re.sub(r"\s+", " ", (value or "").strip(" .,;:-"))
    v = re.split(r"\b(?:pour|demain|aujourd|apres|svp|merci|mon numero|telephone|a quelle heure)\b", v, maxsplit=1, flags=re.IGNORECASE)[0].strip()
    return v[:50].title()


def clean_name(value):
    return _clean_name(value)
