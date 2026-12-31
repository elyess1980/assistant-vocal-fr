#!/bin/sh
# Clot la session d'appel cote application. $1 = SID.
DIR="/var/lib/asterisk/sounds/assistant/$1"
APP_URL="${APP_URL:-http://app:8000}"
SID_APP=$(cat "$DIR/sid.txt" 2>/dev/null)
[ -n "$SID_APP" ] && curl -s -m 15 -X POST -H "Content-Type: application/json" \
     -d "{\"session_id\":\"$SID_APP\"}" "$APP_URL/api/end" -o /dev/null
rm -rf "$DIR"
echo 1
