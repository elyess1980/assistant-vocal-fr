#!/bin/sh
# Envoie la parole enregistree du client a l'assistante et prepare la reponse.
# $1 = SID. Affiche 1 pour continuer la boucle, 0 pour raccrocher.
DIR="/var/lib/asterisk/sounds/assistant/$1"
APP_URL="${APP_URL:-http://app:8000}"
SID_APP=$(cat "$DIR/sid.txt" 2>/dev/null)
[ -n "$SID_APP" ] || { echo 0; exit 0; }
[ -s "$DIR/in.wav" ] || { echo 0; exit 0; }
curl -s -m 150 -F "session_id=$SID_APP" -F "file=@$DIR/in.wav;type=audio/wav" \
     "$APP_URL/api/voice" -o "$DIR/resp.json" || { echo 0; exit 0; }
if grep -q '"ended": *true' "$DIR/resp.json"; then
  echo 0
  exit 0
fi
sed -n 's/.*"audio_merged" *: *"\([^"]*\)".*/\1/p' "$DIR/resp.json" \
    | sed 's/^.*base64,//' | base64 -d > "$DIR/reply.wav"
[ -s "$DIR/reply.wav" ] && echo 1 || echo 0
