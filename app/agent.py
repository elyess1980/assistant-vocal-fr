import re
import threading
import uuid
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher

from . import db, llm, parsing_fr as pf, tts

SESSIONS = {}
_sessions_lock = threading.Lock()

_BOOKING_RE = re.compile(
    r"\b(rendez vous|rdv|reserver|reservation|prendre un rendez|prendre rendez|un rendez|"
    r"fixer un rendez|planifier un rendez|booker)\b"
)
_MESSAGE_RE = re.compile(
    r"\b(laisser un message|prendre un message|un message pour|transmettre un message|"
    r"etre rappele|rappelez moi|pouvez vous me rappeler|peut on me rappeler|me rappeler|"
    r"je voudrais laisser un message)\b"
)
_TRANSFER_RE = re.compile(
    r"\b(parler a un humain|parler a quelqu un|parler a une personne|un conseiller|un humain|"
    r"transferer|transfert|mettre en relation|passez moi|passe moi|parler au docteur|"
    r"parler au medecin|parler a la secretaire|la secretaire|parler a quelqu un)\b"
)
_GOODBYE_RE = re.compile(
    r"\b(au revoir|bonne journee|bonne soiree|a bientot|raccrocher|terminer l appel|"
    r"fin de l appel|c est tout|merci au revoir|merci beaucoup au revoir|bon week end)\b"
)
_CANCEL_RDV_RE = re.compile(
    r"\b(annuler mon rendez|annuler un rendez|annuler le rendez|annulation de rendez|"
    r"deplacer mon rendez|modifier mon rendez|changer mon rendez)\b"
)
_GREETING_RE = re.compile(r"^(bonjour|bonsoir|salut|allo|bonjour monsieur|bonjour madame|s il vous plait)$")
_QUESTION_RE = re.compile(
    r"\b(ouvert|ouverte|ouverts|ferme|fermee|horaire|horaires|prix|tarif|tarifs|combien|"
    r"cout|adresse|ou etes vous|ou se trouve|est ce ouvert)\b"
)
_DECLINE_PHONE_RE = re.compile(r"\b(non|pas de|sans|aucun|je ne veux pas|je prefere pas|pas necessaire)\b")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _heure_fr(hhmm):
    try:
        h, m = hhmm.split(":")
        h, m = int(h), int(m)
    except Exception:
        return hhmm
    return f"{h}h{m:02d}" if m else f"{h}h"


def _heure_fr_long(hhmm):
    try:
        h, m = hhmm.split(":")
        h, m = int(h), int(m)
    except Exception:
        return hhmm
    if m == 0:
        return f"{h} heures"
    return f"{h} heures {m:02d}"


def _services(settings):
    return [s.strip() for s in (settings.get("services") or "").split(",") if s.strip()]


def _services_sentence(services):
    if not services:
        return "De quel service s'agit-il ?"
    if len(services) == 1:
        return f"Je peux vous proposer : {services[0]}."
    return "Je peux vous proposer : " + ", ".join(services[:-1]) + " ou " + services[-1] + "."


def _match_service(text, services):
    t = pf.norm(text)
    tokens = t.split()
    best = ""
    best_score = 0.0
    for s in services:
        ns = pf.norm(s)
        if not ns:
            continue
        words = [w for w in ns.split() if len(w) > 2]
        if ns in t or (words and all(w in t for w in words)):
            score = 10.0 + len(ns)
        else:
            score = 0.0
            ngrams = [tokens[i] + tokens[i + 1] for i in range(len(tokens) - 1)]
            ngrams += [tokens[i] + tokens[i + 1] + tokens[i + 2] for i in range(len(tokens) - 2)]
            pool = tokens + ngrams
            candidates = ([] if " " in ns else [ns]) + words
            for w in candidates:
                if len(w) < 4:
                    continue
                for tok in pool:
                    if len(tok) < 4:
                        continue
                    ratio = SequenceMatcher(None, w, tok).ratio()
                    if ratio > score:
                        score = ratio
        if score > best_score and score >= 0.78:
            best, best_score = s, score
    return best


def new_session():
    settings = db.get_settings()
    sid = uuid.uuid4().hex
    call_id = db.create_call()
    greeting = (
        f"Bonjour, vous êtes bien au {settings['nom']}. "
        "Je suis l'assistante vocale. Comment puis-je vous aider ?"
    )
    session = {
        "id": sid,
        "call_id": call_id,
        "_lock": threading.RLock(),
        "state": "idle",
        "draft": {},
        "pending": {},
        "history": [{"role": "assistant", "text": greeting, "time": _now()}],
        "ended": False,
        "issue": "en_cours",
        "resume": "Appel entrant",
        "created": _now(),
    }
    with _sessions_lock:
        SESSIONS[sid] = session
    db.update_call(call_id, session["history"], session["resume"], session["issue"])
    parts = tts.synth_data_uri_parts(greeting)
    return session, greeting, parts


def get_session(sid):
    with _sessions_lock:
        session = SESSIONS.get(sid)
        if session is None:
            return None
        try:
            created = datetime.strptime(session["created"], "%Y-%m-%d %H:%M:%S")
            if datetime.now() - created > timedelta(hours=6):
                SESSIONS.pop(sid, None)
                return None
        except (KeyError, ValueError, TypeError):
            pass
        return session


def end_session(sid):
    session = get_session(sid)
    if not session:
        return False
    with session["_lock"]:
        if not session["ended"]:
            session["ended"] = True
            if session["issue"] == "en_cours":
                session["issue"] = "termine"
        db.update_call(
            session["call_id"], session["history"], session["resume"], session["issue"], fin=_now()
        )
    return True


def _respond(session, reply, action="aucune", issue=None):
    session["history"].append({"role": "assistant", "text": reply, "time": _now()})
    if issue:
        session["issue"] = issue
    db.update_call(session["call_id"], session["history"], session["resume"], session["issue"])
    audio_parts = tts.synth_data_uri_parts(reply)
    merged_audio = tts.synth_merged_data_uri(reply)
    return {
        "reply": reply,
        "audio": audio_parts[0] if audio_parts else None,
        "audio_parts": audio_parts,
        "audio_merged": merged_audio,
        "action": action,
        "ended": session["ended"],
        "state": session["state"],
        "call_id": session["call_id"],
    }


def _hour_label(hhmm):
    try:
        h, m = hhmm.split(":")
        h, m = int(h), int(m)
    except Exception:
        return hhmm
    return f"{h}h{m:02d}" if m else f"{h}h"


def _horaires_sentence(horaires):
    order = [(1, "lundi"), (2, "mardi"), (3, "mercredi"), (4, "jeudi"),
             (5, "vendredi"), (6, "samedi"), (0, "dimanche")]

    def fmt(parts):
        if not parts:
            return None
        out = []
        for p in parts:
            try:
                a, b = p.split("-")
            except ValueError:
                continue
            out.append(f"de {_hour_label(a)} à {_hour_label(b)}")
        return " et ".join(out) if out else None

    groups = []
    for key, name in order:
        label = fmt(horaires.get(str(key)) or [])
        if groups and groups[-1][1] == label:
            groups[-1][0].append(name)
        else:
            groups.append(([name], label))

    open_clauses = []
    closed_names = []
    for names, label in groups:
        if label is None:
            closed_names.extend(names)
            continue
        if len(names) == 1:
            who = names[0]
        elif len(names) == 2:
            who = f"{names[0]} et {names[1]}"
        else:
            who = f"du {names[0]} au {names[-1]}"
        open_clauses.append(f"{who} {label}")

    parts = []
    if open_clauses:
        parts.append(", ".join(open_clauses))
    if closed_names:
        if len(closed_names) == 1:
            parts.append(f"fermé le {closed_names[0]}")
        else:
            parts.append("fermé le " + ", le ".join(closed_names[:-1]) + f" et le {closed_names[-1]}")
    return "; ".join(parts)


def _quick_answer(t, settings):
    if re.search(
        r"\b(horaire|horaires|ouvert|ouverte|ouverts|ferme|fermee|fermees|"
        r"quelle heure|jusqu a quelle heure|a quelle heure ouvrez)\b", t
    ):
        hor = _horaires_sentence(settings["horaires"])
        if hor:
            return f"Nos horaires d'ouverture : {hor}."
    if re.search(r"\b(adresse|ou etes vous|ou se trouve|ou est situe|ou etes localises)\b", t):
        if settings.get("adresse"):
            return f"Nous sommes situés au {settings['adresse']}."
    if re.search(r"\b(telephone|numero de telephone|vous joindre|vous appeler)\b", t):
        if settings.get("telephone"):
            return f"Vous pouvez nous joindre au {settings['telephone']}."
    if re.search(r"\b(prix|tarif|tarifs|combien|coute|coutent|ca coute)\b", t):
        infos = settings.get("informations") or ""
        prices = []
        for m in re.finditer(r"([A-Za-zÀ-ÿ'’ -]{3,40}?)\s+(\d+(?:[.,]\d+)?)\s*(?:euros?|€)", infos):
            label = re.split(r"[:\n;,.!?]", m.group(1).strip(" .,:;-\n"))[-1].strip()
            if label:
                prices.append((label, m.group(2).replace(",", ".")))
        if prices:
            svc = _match_service(t, [p[0] for p in prices])
            for label, price in prices:
                if label == svc:
                    return f"Le tarif pour {label.lower()} est de {price} euros."
    return ""


def _faq(session, text, settings):
    quick = _quick_answer(pf.norm(text), settings)
    if quick:
        session["resume"] = f"Question : {text[:120]}"
        return _respond(session, quick, "question", issue="question")
    infos = settings.get("informations", "")
    today_fr = pf.date_fr(date.today().isoformat())
    system = (
        f"Assistante vocale de {settings['nom']} ({settings['activite']}), {settings['adresse']}. "
        f"Téléphone : {settings['telephone']}. Date du jour : {today_fr}.\n"
        "Réponds en français, à l'oral, en une ou deux phrases courtes. "
        "Utilise uniquement les informations ci-dessous ; si l'information n'y est pas, dis-le et propose "
        "de prendre un message ou de transférer vers un conseiller. "
        "N'invente jamais d'horaire, de prix, de nom ni de disponibilité.\n"
        "INFORMATIONS OFFICIELLES :\n" + infos
    )
    messages = [{"role": "system", "content": system}]
    for item in session["history"][-5:-1]:
        messages.append({"role": item["role"], "content": item["text"]})
    messages.append({"role": "user", "content": text})
    try:
        reply = llm.chat(messages, max_tokens=150)
    except llm.LLMError:
        reply = (
            "Je n'ai pas pu vérifier cette information pour le moment. "
            "Souhaitez-vous que je prenne un message ou que je prépare un rendez-vous ?"
        )
    session["resume"] = f"Question : {text[:120]}"
    return _respond(session, reply, "question", issue="question")


def _handle_idle(session, text):
    t = pf.norm(text)
    settings = db.get_settings()

    if _GOODBYE_RE.search(t):
        session["ended"] = True
        return _respond(
            session,
            "Merci de votre appel et bonne journée !",
            "fin",
            issue="termine",
        )
    if _CANCEL_RDV_RE.search(t):
        session["state"] = "msg_offer"
        return _respond(
            session,
            f"Pour annuler ou modifier un rendez-vous, merci de contacter le {settings['telephone']} "
            "ou de me laisser un message. Souhaitez-vous que je prenne un message ?",
            "aucune",
        )
    if _TRANSFER_RE.search(t):
        session["resume"] = "Demande de transfert vers un conseiller"
        return _respond(
            session,
            "Bien sûr, je vous mets en relation avec un conseiller. "
            "(Dans cette démo sans ligne téléphonique, le transfert est simulé : votre demande est notée.)",
            "transfert",
            issue="transfert",
        )
    if _BOOKING_RE.search(t):
        return _start_rdv(session, text)
    if _MESSAGE_RE.search(t):
        return _start_message(session, text)
    if _GREETING_RE.match(t):
        return _respond(
            session,
            "Bonjour ! Je peux répondre à vos questions, prendre un rendez-vous ou prendre un message. "
            "Que puis-je faire pour vous ?",
            "accueil",
        )
    return _faq(session, text, settings)


def _start_rdv(session, text):
    settings = db.get_settings()
    draft = {
        "nom": "",
        "telephone": "",
        "service": "",
        "date": "",
        "heure": "",
        "tel_done": False,
    }
    session["draft"] = draft
    session["pending"] = {}
    services = _services(settings)
    svc = _match_service(text, services)
    if svc:
        draft["service"] = svc
    elif len(services) == 1:
        draft["service"] = services[0]
    elif not services:
        draft["service"] = settings.get("activite") or "Rendez-vous"

    d = pf.parse_date(text, date.today())
    if d:
        if db.is_open_day(d.isoformat(), settings):
            draft["date"] = d.isoformat()
        else:
            session["closed_note"] = d.isoformat()
    h = pf.parse_time(text)
    if h:
        draft["heure"] = h
    nom = pf.extract_name(text)
    if nom:
        draft["nom"] = nom
    tel = pf.extract_phone(text)
    if tel:
        draft["telephone"] = tel
        draft["tel_done"] = True
    return _advance_rdv(session)


def _advance_rdv(session):
    settings = db.get_settings()
    draft = session["draft"]
    parts = []

    closed = session.pop("closed_note", None)
    if closed:
        nxt = db.next_open_days(closed, count=2)
        if nxt:
            parts.append(
                f"Le {pf.date_fr_court(closed)} le cabinet est fermé. "
                f"Le prochain jour d'ouverture est {pf.date_fr_court(nxt[0])}."
            )

    if not draft["service"]:
        session["state"] = "rdv_service"
        parts.append("Pour quel motif souhaitez-vous ce rendez-vous ? " + _services_sentence(_services(settings)))
        return _respond(session, " ".join(parts))

    if not draft["date"]:
        session["state"] = "rdv_date"
        parts.append(
            "Pour quel jour souhaitez-vous ce rendez-vous ? "
            "Par exemple : demain, lundi, ou le 15 janvier."
        )
        return _respond(session, " ".join(parts))

    if not draft["heure"]:
        session["state"] = "rdv_heure"
        parts.append(f"À quelle heure souhaitez-vous être reçu le {pf.date_fr_court(draft['date'])} ?")
        return _respond(session, " ".join(parts))

    duree = int(settings["duree_rdv"])
    date_iso, heure = draft["date"], draft["heure"]
    valid = db.slot_valid(date_iso, heure, duree)
    free = db.free_slots(date_iso, duree, settings)
    if not valid or heure not in free:
        return _offer_slots(session, date_iso)

    if not draft["nom"]:
        session["state"] = "rdv_nom"
        return _respond(session, "À quel nom, s'il vous plaît ?")

    if not draft["telephone"] and not draft.get("tel_done"):
        session["state"] = "rdv_tel"
        return _respond(
            session,
            "Quel est votre numéro de téléphone pour que nous puissions vous joindre ? "
            "Si vous préférez ne pas le donner, dites-le-moi.",
        )

    session["state"] = "rdv_confirm"
    reply = (
        f"Je récapitule : rendez-vous {draft['service'].lower()} le {pf.date_fr(date_iso)} "
        f"à {_heure_fr_long(heure)} au nom de {draft['nom']}. C'est bien cela ?"
    )
    return _respond(session, reply, "rdv_confirmation")


def _offer_slots(session, date_iso, reason=""):
    settings = db.get_settings()
    duree = int(settings["duree_rdv"])
    used_date = date_iso
    slots = db.free_slots(date_iso, duree, settings)
    if not slots:
        for nd in db.next_open_days(date_iso, count=4):
            if nd <= date_iso:
                continue
            s2 = db.free_slots(nd, duree, settings)
            if s2:
                used_date = nd
                slots = s2
                break
    slots = slots[:4]
    session["pending"] = {"date": used_date, "slots": slots}
    session["state"] = "rdv_choix"
    session["draft"]["date"] = used_date
    session["draft"]["heure"] = ""
    session["draft"]["nom"] = session["draft"].get("nom", "")
    parts = []
    if reason:
        parts.append(reason)
    if used_date != date_iso:
        parts.append(f"Il n'y a plus de créneau le {pf.date_fr_court(date_iso)}.")
    if not slots:
        session["state"] = "rdv_date"
        session["draft"]["date"] = ""
        parts.append("Je n'ai plus de créneau disponible dans les prochains jours. Souhaitez-vous une autre date ?")
        return _respond(session, " ".join(parts))
    hour_list = ", ".join(_heure_fr(s) for s in slots)
    parts.append(f"Je peux vous proposer le {pf.date_fr_court(used_date)} à : {hour_list}. Quelle heure vous convient ?")
    return _respond(session, " ".join(parts), "rdv_creneaux")


def _extract_slot_choice(text, pending):
    slots = pending.get("slots", [])
    if not slots:
        return None
    h = pf.parse_time(text)
    if h and h in slots:
        return h
    t = pf.norm(text)
    idx = None
    if re.search(r"\b(premier|premiere|1|un)\b", t):
        idx = 0
    elif re.search(r"\b(deuxieme|second|seconde|2|deux)\b", t):
        idx = 1
    elif re.search(r"\b(troisieme|3|trois)\b", t):
        idx = 2
    elif re.search(r"\b(quatrieme|dernier|derniere|4|quatre)\b", t):
        idx = 3
    if idx is not None and idx < len(slots):
        return slots[idx]
    return None


def _handle_rdv(session, text):
    state = session["state"]
    draft = session["draft"]
    settings = db.get_settings()
    t = pf.norm(text)

    if state in ("rdv_service", "rdv_date", "rdv_heure") and _QUESTION_RE.search(t) and "?" in text:
        return _faq(session, text, settings)

    if state == "rdv_confirm":
        if pf.parse_yes(text) and not pf.parse_no(text):
            res = db.add_appointment(
                draft["nom"], draft["telephone"], draft["service"], draft["date"], draft["heure"]
            )
            if res["ok"]:
                date_iso, heure = draft["date"], draft["heure"]
                session["state"] = "idle"
                session["draft"] = {}
                session["pending"] = {}
                session["resume"] = (
                    f"RDV {draft['service']} le {date_iso} à {heure} au nom de {draft['nom']}"
                )
                reply = (
                    f"C'est noté. Votre rendez-vous {draft['service'].lower()} est enregistré "
                    f"le {pf.date_fr(date_iso)} à {_heure_fr_long(heure)} au nom de {draft['nom']}. "
                    "Merci et bonne journée !"
                )
                return _respond(session, reply, "rdv", issue="rdv")
            draft["heure"] = ""
            session["state"] = "rdv_collect"
            return _offer_slots(session, draft["date"], "Ce créneau vient d'être pris.")
        if pf.parse_no(text):
            session["state"] = "rdv_modif"
            return _respond(
                session,
                "Pas de souci. Que souhaitez-vous modifier : la date, l'heure, le motif ou le nom ?",
            )
        return _respond(
            session,
            "Répondez-moi simplement par oui ou par non : "
            f"rendez-vous {draft['service'].lower()} le {pf.date_fr(draft['date'])} "
            f"à {_heure_fr_long(draft['heure'])} au nom de {draft['nom']}. C'est bien cela ?",
            "rdv_confirmation",
        )

    if state == "rdv_modif":
        changed = False
        if re.search(r"\b(heure|horaire)\b", t):
            draft["heure"] = ""
            changed = True
        if re.search(r"\b(date|jour|demain|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b", t):
            d = pf.parse_date(text, date.today())
            if d:
                if db.is_open_day(d.isoformat(), settings):
                    draft["date"] = d.isoformat()
                else:
                    session["closed_note"] = d.isoformat()
                draft["heure"] = ""
                changed = True
        if re.search(r"\b(nom|prenom)\b", t) and not draft.get("nom"):
            draft["nom"] = ""
            changed = True
        if re.search(r"\b(motif|service|raison)\b", t):
            draft["service"] = ""
            changed = True
        h = pf.parse_time(text)
        if h:
            draft["heure"] = h
            changed = True
        d = pf.parse_date(text, date.today())
        if d and not ("date" in t or "jour" in t):
            if db.is_open_day(d.isoformat(), settings):
                draft["date"] = d.isoformat()
            else:
                session["closed_note"] = d.isoformat()
            draft["heure"] = draft.get("heure", "")
            changed = True
        if re.search(r"\b(nom|prenom)\b", t) or "au nom de" in t or "je m appelle" in t:
            nom = pf.extract_name(text)
            if nom:
                draft["nom"] = nom
                changed = True
            elif "nom" in t or "prenom" in t:
                draft["nom"] = ""
                changed = True
        if draft.get("nom") is None or draft.get("nom") == "":
            pass
        session["state"] = "rdv_collect"
        if not changed:
            return _respond(
                session,
                "Dites-moi ce que vous voulez changer : la date, l'heure, le motif ou le nom.",
            )
        return _advance_rdv(session)

    if state == "rdv_choix":
        pending = session.get("pending") or {}
        d = pf.parse_date(text, date.today())
        if d and pf.parse_time(text) is None:
            if db.is_open_day(d.isoformat(), settings):
                draft["date"] = d.isoformat()
                draft["heure"] = ""
                session["state"] = "rdv_collect"
                return _advance_rdv(session)
            session["closed_note"] = d.isoformat()
            draft["date"] = ""
            session["state"] = "rdv_collect"
            return _advance_rdv(session)
        chosen = _extract_slot_choice(text, pending)
        if chosen:
            draft["date"] = pending["date"]
            draft["heure"] = chosen
            session["pending"] = {}
            session["state"] = "rdv_collect"
            return _advance_rdv(session)
        h = pf.parse_time(text)
        if h and pending.get("date"):
            draft["date"] = pending["date"]
            draft["heure"] = h
            session["pending"] = {}
            session["state"] = "rdv_collect"
            return _advance_rdv(session)
        slots = pending.get("slots", [])
        if slots:
            return _respond(
                session,
                "Je n'ai pas compris. Choisissez une heure parmi : "
                + ", ".join(_heure_fr(s) for s in slots)
                + ".",
                "rdv_creneaux",
            )
        session["state"] = "rdv_date"
        return _respond(session, "Pour quel jour souhaitez-vous ce rendez-vous ?")

    if state == "rdv_service":
        svc = _match_service(text, _services(settings))
        if svc:
            draft["service"] = svc
        else:
            label = pf.clean_name(text)
            if not label:
                return _respond(
                    session,
                    "Pour quel motif souhaitez-vous ce rendez-vous ? " + _services_sentence(_services(settings)),
                )
            draft["service"] = label[:40]
        d = pf.parse_date(text, date.today())
        if d:
            if db.is_open_day(d.isoformat(), settings):
                draft["date"] = d.isoformat()
            else:
                session["closed_note"] = d.isoformat()
        h = pf.parse_time(text)
        if h:
            draft["heure"] = h
        session["state"] = "rdv_collect"
        return _advance_rdv(session)

    if state == "rdv_date":
        d = pf.parse_date(text, date.today())
        if not d:
            h = pf.parse_time(text)
            if h:
                draft["heure"] = h
                return _respond(
                    session,
                    "D'accord, mais pour quel jour ? Par exemple : demain, lundi, ou le 15 janvier.",
                )
            return _respond(
                session,
                "Je n'ai pas compris la date. Dites par exemple : demain, lundi, ou le 15 janvier.",
            )
        if not db.is_open_day(d.isoformat(), settings):
            session["closed_note"] = d.isoformat()
            draft["date"] = ""
        else:
            draft["date"] = d.isoformat()
        h = pf.parse_time(text)
        if h:
            draft["heure"] = h
        session["state"] = "rdv_collect"
        return _advance_rdv(session)

    if state == "rdv_heure":
        h = pf.parse_time(text)
        if not h:
            return _respond(
                session,
                "Je n'ai pas compris l'heure. Dites par exemple : 10 heures, ou 14 heures 30.",
            )
        draft["heure"] = h
        d = pf.parse_date(text, date.today())
        if d and db.is_open_day(d.isoformat(), settings):
            draft["date"] = d.isoformat()
        session["state"] = "rdv_collect"
        return _advance_rdv(session)

    if state == "rdv_nom":
        nom = pf.extract_name(text) or pf.clean_name(text)
        if not nom or len(nom) < 2:
            return _respond(session, "Je n'ai pas bien compris le nom. Pouvez-vous le répéter ?")
        draft["nom"] = nom
        tel = pf.extract_phone(text)
        if tel:
            draft["telephone"] = tel
            draft["tel_done"] = True
        d = pf.parse_date(text, date.today())
        if d and not draft["date"] and db.is_open_day(d.isoformat(), settings):
            draft["date"] = d.isoformat()
        h = pf.parse_time(text)
        if h and not draft["heure"]:
            draft["heure"] = h
        session["state"] = "rdv_collect"
        return _advance_rdv(session)

    if state == "rdv_tel":
        tel = pf.extract_phone(text)
        if tel:
            draft["telephone"] = tel
            draft["tel_done"] = True
        elif _DECLINE_PHONE_RE.search(t):
            draft["telephone"] = ""
            draft["tel_done"] = True
        else:
            return _respond(
                session,
                "Je n'ai pas compris le numéro. Dites-le par exemple : 06 12 34 56 78. "
                "Ou dites 'sans numéro' si vous préférez.",
            )
        session["state"] = "rdv_collect"
        return _advance_rdv(session)

    session["state"] = "idle"
    return _respond(session, "Pouvez-vous reformuler votre demande ?")


def _start_message(session, text):
    draft = {"nom": "", "telephone": "", "contenu": "", "tel_done": False}
    session["draft"] = draft
    nom = pf.extract_name(text)
    if nom:
        draft["nom"] = nom
    tel = pf.extract_phone(text)
    if tel:
        draft["telephone"] = tel
        draft["tel_done"] = True
    return _advance_msg(session)


def _advance_msg(session):
    draft = session["draft"]
    if not draft["nom"]:
        session["state"] = "msg_nom"
        return _respond(session, "Bien sûr. Quel est votre nom ?")
    if not draft["telephone"] and not draft.get("tel_done"):
        session["state"] = "msg_tel"
        return _respond(
            session,
            "Quel est votre numéro de téléphone pour que l'équipe puisse vous rappeler ? "
            "Si vous préférez ne pas le donner, dites-le-moi.",
        )
    if not draft["contenu"]:
        session["state"] = "msg_contenu"
        return _respond(session, "Quel message souhaitez-vous transmettre ?")
    db.add_message(draft["nom"], draft["telephone"], draft["contenu"])
    session["state"] = "idle"
    session["resume"] = f"Message de {draft['nom']} : {draft['contenu'][:100]}"
    session["draft"] = {}
    return _respond(
        session,
        "C'est noté, votre message a bien été transmis à l'équipe. "
        "Puis-je vous aider pour autre chose ?",
        "message",
        issue="message",
    )


def _handle_msg(session, text):
    state = session["state"]
    draft = session["draft"]
    t = pf.norm(text)

    if state == "msg_nom":
        nom = pf.extract_name(text) or pf.clean_name(text)
        if not nom or len(nom) < 2:
            return _respond(session, "Je n'ai pas bien compris le nom. Pouvez-vous le répéter ?")
        draft["nom"] = nom
        tel = pf.extract_phone(text)
        if tel:
            draft["telephone"] = tel
            draft["tel_done"] = True
        session["state"] = "msg_collect"
        return _advance_msg(session)

    if state == "msg_tel":
        tel = pf.extract_phone(text)
        if tel:
            draft["telephone"] = tel
            draft["tel_done"] = True
        elif _DECLINE_PHONE_RE.search(t):
            draft["telephone"] = ""
            draft["tel_done"] = True
        else:
            return _respond(
                session,
                "Je n'ai pas compris le numéro. Dites-le par exemple : 06 12 34 56 78. "
                "Ou dites 'sans numéro' si vous préférez.",
            )
        session["state"] = "msg_collect"
        return _advance_msg(session)

    if state == "msg_contenu":
        contenu = re.sub(r"\s+", " ", (text or "").strip())
        if not contenu:
            return _respond(session, "Quel message souhaitez-vous transmettre ?")
        draft["contenu"] = contenu[:500]
        session["state"] = "msg_collect"
        return _advance_msg(session)

    session["state"] = "idle"
    return _respond(session, "Pouvez-vous reformuler votre message ?")


def handle_text(sid, text):
    session = get_session(sid)
    if not session:
        return None
    with session["_lock"]:
        text = (text or "").strip()
        if not text:
            return _respond(session, "Je n'ai pas bien entendu, pouvez-vous répéter ?")
        session["history"].append({"role": "user", "text": text, "time": _now()})
        state = session["state"]
        if state.startswith("rdv_"):
            result = _handle_rdv(session, text)
        elif state == "msg_offer":
            if pf.parse_yes(text):
                result = _start_message(session, "")
            elif pf.parse_no(text):
                session["state"] = "idle"
                result = _respond(session, "Très bien. Puis-je vous aider pour autre chose ?")
            else:
                session["state"] = "idle"
                result = _handle_idle(session, text)
        elif state.startswith("msg_"):
            result = _handle_msg(session, text)
        else:
            result = _handle_idle(session, text)
        if result.get("ended"):
            db.update_call(
                session["call_id"], session["history"], session["resume"], session["issue"], fin=_now()
            )
        return result
