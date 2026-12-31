# Brancher une vraie ligne téléphonique (expérimental)

Ce dossier fournit un **socle d'intégration Asterisk** pour connecter l'assistante à un vrai numéro de téléphone. Il est **expérimental** : non testé avec une vraie ligne, et fonctionnant **tour par tour** (l'assistante parle, puis vous parlez), sans interruption en cours de route (« barge-in »). Une intégration complète temps réel (ARI) est décrite dans l'issue #1.

## Principe

```
Appel entrant (SIP) ──► Asterisk
                          ├─ 1. POST /api/session  ──► assistante ──► message d'accueil (wav) ──► Playback
                          └─ Boucle :
                               Record (votre voix, wav)
                               POST /api/voice (fichier wav)
                               Playback de la réponse (wav)
                               jusqu'au « au revoir » ou raccroché
```

## Prérequis

1. L'assistante tourne déjà (`lancer.bat`, badge « IA prête » sur http://localhost:8080).
2. Un **compte SIP** chez un fournisseur (ex. : OVH Telecom, Free Pro, un opérateur VoIP, ou un essai gratuit Twilio) qui vous donne : un domaine/hôte SIP, un identifiant et un mot de passe.
3. Le port 5060/UDP et une plage RTP (ici 10000–10009/UDP) doivent être redirigés vers la machine si elle est derrière une box (ou utilisez un serveur/VPS).

## Mise en route

1. Copiez les identifiants SIP dans `telephony/asterisk/pjsip.conf` (chercher les lignes `TODO`).
2. Lancez Asterisk à côté de l'assistante :

   ```bash
   cd telephony
   docker compose -f docker-compose.telephony.yml up -d
   docker exec -it assistant-vocal-asterisk asterisk -rvvvv   # suivre les appels en direct
   ```

3. Appelez votre numéro SIP : l'assistante décroche, se présente, et vous pouvez prendre un rendez-vous à la voix.

## Fichiers

| Fichier | Rôle |
|---|---|
| `docker-compose.telephony.yml` | Asterisk 20 sur le même réseau Docker que l'assistante |
| `asterisk/pjsip.conf` | Connexion au fournisseur SIP (`TODO` à compléter) |
| `asterisk/extensions.conf` | Plan de numérotation : la boucle décrocher → écouter → répondre |
| `asterisk/rtp.conf` | Plage de ports RTP réduite (10000–10009) pour simplifier la box |
| `bridge/session.sh` | Crée une session, récupère le message d'accueil en wav |
| `bridge/turn.sh` | Envoie la parole enregistrée à `/api/voice`, prépare la réponse |
| `bridge/end.sh` | Clôt la session (raccroché) |

## Limites connues (à ce stade)

- **Tour par tour** : pas de détection d'interruption quand l'assistante parle.
- Seule la **première phrase** de chaque réponse est lue au téléphone (le champ `audio` de l'API) — voir la réunion des morceaux `audio_parts` comme prochaine étape.
- La parole du client est limitée à ~30 s par tour (paramètre `Record`).
- Si l'image Asterisk ne contient pas `curl`, installez-le dans le conteneur (`apt-get update && apt-get install -y curl`) ou utilisez une image dérivée.
- L'audio téléphonique est en 8 kHz : la reconnaissance vocale reste correcte mais un peu moins précise qu'au micro du navigateur.
- Non testé avec un fournisseur réel : toute contribution/test remonté dans l'issue #1 est bienvenue.
