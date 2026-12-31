# Assistante Vocale FR — standard téléphonique IA 100 % local et gratuit

[![CI](https://github.com/elyess1980/assistant-vocal-fr/actions/workflows/ci.yml/badge.svg)](https://github.com/elyess1980/assistant-vocal-fr/actions/workflows/ci.yml)
[![Version](https://img.shields.io/github/v/release/elyess1980/assistant-vocal-fr)](https://github.com/elyess1980/assistant-vocal-fr/releases)
[![Licence](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

Une assistante vocale en français qui répond au téléphone (ici via un **appel de test dans le navigateur**) :
elle comprend la voix, répond avec une voix de synthèse naturelle, prend des **rendez-vous**, enregistre des **messages**, répond aux **questions fréquentes** à partir des informations de l'entreprise, et tout cela **sans aucune API payante** et **sans envoyer vos données sur Internet**.

![Interface web de l'assistante vocale](docs/images/interface.png)

> **English summary** — A fully local, 100 % free (no paid APIs) French voice assistant for small businesses: it answers the phone (browser-based test call), understands speech (faster-whisper), books **appointments**, records **messages** and answers **FAQ** strictly from your own business info (Ollama + Qwen 2.5), and replies with a natural French voice (Piper). Everything runs on your own machine with Docker — no data leaves your computer. Documentation is in French; PRs and issues in English are welcome.

## Ce qui est utilisé (tout est gratuit et open source)

| Brique | Rôle | Licence |
|---|---|---|
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (modèle `base`) | Transforme la voix du client en texte (reconnaissance vocale française) | MIT |
| [Ollama](https://ollama.com) + `qwen2.5:1.5b-instruct` | Comprend la demande et rédige les réponses aux questions | MIT / Apache-2.0 |
| [Piper](https://github.com/rhasspy/piper) + voix `fr_FR-siwis-medium` | Transforme les réponses en voix naturelle | MIT |
| [FastAPI](https://fastapi.tiangolo.com) + SQLite | Serveur web local, interface, base de données des rendez-vous / messages / appels | MIT / domaine public |

Aucun compte, aucune clé API, aucun abonnement : tout tourne sur votre ordinateur grâce à Docker.

## Prérequis

- Windows 10/11 avec **Docker Desktop** installé et démarré.
- ~8 Go de RAM (Docker Desktop peut être limité à 3 Go), 6 Go d'espace disque libre, ~2 Go de téléchargement la première fois.
- Connexion Internet **uniquement au premier lancement** (téléchargement des images et des modèles). Ensuite tout fonctionne hors ligne.

## Démarrage rapide

1. Double-cliquez sur **`lancer.bat`**.
2. Attendez le message « L'assistante est prête ! » (la première fois : 10 à 20 minutes selon la connexion).
3. Le navigateur s'ouvre sur **http://localhost:8080**. Si la page ne répond pas encore, patientez quelques minutes puis rechargez.

Pour tout arrêter : ouvrez un terminal dans ce dossier et tapez `docker compose down`.

> Sans Docker ? Le projet peut aussi tourner avec Python 3.12 et Ollama installés sur la machine (mêmes variables d'environnement : `OLLAMA_URL`, `OLLAMA_MODEL`, `WHISPER_MODEL`, `WHISPER_CACHE`, `PIPER_VOICE`, `DB_PATH`), puis `pip install -r requirements.txt` et `uvicorn app.main:app --port 8000`.

## Utilisation

### Onglet « Appel de test »

1. Cliquez sur **Démarrer un appel de test** : l'assistante décroche et se présente avec une voix.
2. **Par écrit** : tapez votre message puis Entrée.
3. **À la voix** : cliquez sur **🎤 Parler**, dites votre phrase, puis cliquez sur **⏹️ Arrêter et envoyer**. Le message est transcrit en français, traité, et la réponse est lue à voix haute (bouton « 🔊 Réécouter » disponible).
4. **Raccrocher** termine l'appel et l'enregistre dans l'historique.

Exemples de phrases à dire :

- « Bonjour, je voudrais un rendez-vous pour une consultation demain à 10 heures. »
- « Quels sont vos horaires ? »
- « Combien coûte un détartrage ? »
- « Je voudrais laisser un message pour le docteur. »
- « Je voudrais annuler mon rendez-vous. »

L'assistante gère un parcours complet :

- **Prise de rendez-vous** : type de prestation → date → heure (elle vérifie les horaires d'ouverture et les disponibilités, et propose un autre créneau si celui demandé est indisponible) → nom → téléphone → récapitulatif → confirmation.
- **Message** : nom, téléphone, contenu → enregistré pour l'entreprise.
- **Questions** : répond uniquement à partir du texte « Informations officielles » défini dans les paramètres (aucune invention).
- **Annulation** d'un rendez-vous existant (nom + date).
- **Transfert vers un humain** : simulé, l'appel est marqué « Transfert » dans l'historique.
- **Fin d'appel** : « au revoir », « merci, bonne journée », « raccrocher »…

### Autres onglets

- **📅 Rendez-vous** : liste des rendez-vous pris, avec annulation.
- **✉️ Messages** : messages laissés par les clients, à marquer « Traité ».
- **🕘 Appels** : historique des appels (date, résultat, résumé, conversation complète).
- **⚙️ Paramètres** : nom de l'entreprise, activité, adresse, téléphone, services proposés, durée d'un rendez-vous, horaires d'ouverture par jour et **informations officielles** (tarifs, équipe, adresse, consignes…). Les modifications sont prises en compte immédiatement pour les nouveaux appels.

## Fonctionnement interne

```
Navigateur (index.html + app.js)
   │  texte ───────────────► POST /api/chat  ─┐
   │  voix (webm/opus) ─────► POST /api/voice ─┤
   │                                          ▼
   │                               app/agent.py (machine à états française)
   │                                 ├─ app/parsing_fr.py (dates, heures, noms, téléphones)
   │                                 ├─ app/llm.py   → Ollama (qwen2.5:1.5b-instruct)
   │                                 ├─ app/tts.py   → Piper (fr_FR-siwis-medium)
   │                                 └─ app/db.py    → SQLite (rendez-vous, messages, appels)
   │  ◄── réponse + audio (data URI wav) + liste de créneaux
   └─ POST /api/voice : audio → app/stt.py (faster-whisper base) → texte → agent
```

- Les réponses de prise de rendez-vous, de messages et de transfert sont **déterministes** (rapides, fiables) ; le modèle de langage n'est utilisé que pour les questions libres (FAQ) et quelques reformulations, avec des garde-fous.
- Au démarrage, le serveur précharge tout (reconnaissance vocale, voix de synthèse, modèle de langage) : le badge « IA prête » ne s'affiche qu'une fois le préchauffage terminé.
- Les réponses longues sont synthétisées **phrase par phrase** et lues à la suite, sans longues pauses.
- Les questions fréquentes (horaires, adresse, téléphone, tarifs) sont répondues **instantanément, sans modèle de langage** ; les questions libres passent par Ollama.
- Les données (rendez-vous, messages, appels, paramètres) sont stockées dans un volume Docker `app_data` et survivent aux redémarrages.

### Performances constatées

Mesuré avec `tools/bench.py` sur un vieux PC (Intel Core i3, 2 cœurs, Docker limité à 3 Go de RAM, disque dur) :

| Étape | Durée |
|---|---|
| Nouvelle session (accueil + synthèse vocale) | ~2 s |
| Réponse d'agent (prise de RDV, sans IA) | ~4 s |
| Question fréquente (horaires, sans IA) | ~2 s |
| **Boucle vocale complète** (reconnaissance + agent + voix) | **~14 s** |
| Question libre (IA), après préchauffage | 12–35 s (1ʳᵉ question : 1–2 min sur ce type de PC) |

Pour mesurer sur votre propre machine : `python tools/bench.py` (ajoutez un fichier `.wav` pour mesurer aussi la boucle vocale).

## Développement (tests, lint, CI)

```bash
pip install -r requirements-dev.txt
ruff check app tools tests   # lint
pytest tests/                # tests du parsing français (dates, heures, téléphones, noms, oui/non)
```

- Les tests couvrent `app/parsing_fr.py` : dates naturelles (« demain », « après-demain », « le 15 janvier », « 15/01 », « dans 3 jours »), heures (« 14h30 », « midi et demi », « 9h et quart »), téléphones, noms, oui/non, ainsi que des garde-fous (un numéro de téléphone ne doit jamais être interprété comme une date).
- Chaque `git push` lance la CI GitHub Actions (lint + tests) sur Python 3.12.
- `tools/bench.py` mesure la durée réelle de chaque étape via HTTP.

### API HTTP

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/health` | État du serveur, du modèle IA et de la reconnaissance vocale |
| POST | `/api/session` | Démarrer un appel (retourne `session_id`, message d'accueil, audio) |
| POST | `/api/chat` | Envoyer un texte `{session_id, text}` |
| POST | `/api/voice` | Envoyer un fichier audio (`session_id`, `file`) → transcription + réponse |
| POST | `/api/end` | Raccrocher `{session_id}` |
| GET / DELETE | `/api/appointments[/{id}]` | Lister / annuler les rendez-vous |
| GET / POST | `/api/messages[/{id}/done]` | Lister / marquer traité |
| GET | `/api/calls` | Historique des appels |
| GET / PUT | `/api/settings` | Lire / modifier les paramètres de l'entreprise |
| GET | `/api/appointments/export` | Exporter les rendez-vous au format CSV |
| GET | `/api/messages/export` | Exporter les messages au format CSV |

Les routes de gestion (`/api/calls`, rendez-vous, messages et paramètres) peuvent être protégées avec `ADMIN_API_KEY` dans `.env`. Le navigateur demandera alors cette clé lors du premier accès administrateur.

## Réglages utiles

Variables du fichier `.env` (copier `.env.example` en `.env`) :

- `OLLAMA_MODEL` : modèle de langage (par défaut `qwen2.5:1.5b-instruct`, ~1 Go). Sur une machine plus puissante : `qwen2.5:3b-instruct` pour de meilleures réponses.
- `WHISPER_MODEL` : taille du modèle de reconnaissance vocale (`base` par défaut, rapide et léger ; `small` plus précis mais plus lent sur un vieux PC ; `tiny` si la mémoire est insuffisante). Après modification, relancez `docker compose up -d --build app`.

## Dépannage

- **La page ne s'ouvre pas** : attendez que le téléchargement du modèle soit fini (`docker compose logs -f ollama-pull` doit afficher `MODELE PRET`), puis rechargez http://localhost:8080.
- **Le badge reste sur « Modèle IA en cours de préparation »** : le modèle est encore en train de se télécharger, ou la machine manque de mémoire. Vérifiez avec `docker compose logs ollama`.
- **Le badge indique « Serveur hors ligne »** : Docker Desktop est arrêté ou l'application a planté (`docker compose logs app`).
- **Le micro ne fonctionne pas** : ouvrez bien http://localhost:8080 (pas l'adresse IP), autorisez le microphone dans le navigateur, et vérifiez qu'aucune autre application n'utilise le micro. Le navigateur Chrome ou Edge est recommandé.
- **Pas de son** : vérifiez le volume de l'ordinateur ; le bouton « 🔊 Réécouter » relit chaque réponse.
- **Erreur « Transcription impossible »** : le modèle Whisper est encore en cours de chargement au démarrage, réessayez après quelques secondes.
- **Mémoire insuffisante (OOM)** : dans `.env`, mettez `WHISPER_MODEL=tiny` puis `docker compose up -d --build app`.
- **Premier démarrage très lent** : le chargement des modèles sur un disque dur peut prendre plusieurs minutes ; attendez que le badge en haut de la page passe à « IA prête ».
- **Les questions libres restent bloquées ou durent plusieurs minutes** : le serveur Ollama peut s'être bloqué après une interruption pendant un chargement. Relancez-le : `docker compose restart ollama`, puis attendez à nouveau le badge « IA prête » (redémarrez aussi l'application : `docker compose restart app`).

## Limites de cette version

Le canal téléphonique réel (SIP / numéro de téléphone) n'est pas encore intégré d'office : cette version fournit le **cerveau** (voix → texte → IA → voix) et une interface d'appel de test. Un **socle d'intégration Asterisk** (configuration + passerelle) est fourni dans le dossier [`telephony/`](telephony/README.md) — il reste expérimental et nécessite un compte SIP chez un fournisseur (voir l'issue #1).

## Licence

MIT — voir [LICENSE](LICENSE). Vous pouvez utiliser, modifier et redistribuer ce projet librement, y compris pour un usage commercial.
