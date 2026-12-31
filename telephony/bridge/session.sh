#!/bin/sh
# Cree une session d'appel et recupere le message d'accueil en wav.
# $1 = SID (identifiant unique Asterisk). Affiche 1 si OK, 0 sinon.
DIR="/var/lib/asterisk/sounds/assistant/$1"
APP_URL="${APP_URL:-http://app:8000}"
mkdir -p "$DIR" || exit 0
curl -s -m 30 -X POST "$APP_URL/api/session" -o "$DIR/session.json" || exit 0
sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' "$DIR/session.json" > "$DIR/sid.txt"
grep -q . "$DIR/sid.txt" || exit 0
sed -n 's/.*"audio" *: *"[^"]*base64,\([^"]*\)".*/\1/p' "$DIR/session.json" | base64 -d > "$DIR/greeting.wav"
[ -s "$DIR/greeting.wav" ] && echo 1 || echo 0
