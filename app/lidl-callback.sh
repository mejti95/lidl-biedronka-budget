#!/usr/bin/env bash
set -euo pipefail

URI="${1:-}"
PORT="${PORT:-8000}"
API_URL="http://127.0.0.1:${PORT}/api/connectors/lidl/pkce/complete"

if [ -z "$URI" ]; then
  exit 1
fi

RESP="$(python3 - "$URI" "$API_URL" <<'PY'
import json, sys, urllib.request, urllib.error

uri, api_url = sys.argv[1], sys.argv[2]
payload = json.dumps({"callback_url": uri}).encode("utf-8")
req = urllib.request.Request(
    api_url,
    data=payload,
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=20) as resp:
        print("OK:" + resp.read().decode("utf-8", errors="replace"))
except urllib.error.HTTPError as e:
    body = e.read().decode("utf-8", errors="replace")
    print(f"ERR:{e.code}:{body}")
except Exception as e:
    print(f"ERR:0:{e}")
PY
)"

if [[ "$RESP" == OK:* ]]; then
  command -v notify-send >/dev/null && notify-send "Budżet Domowy — Lidl Plus" "Połączono z Lidl Plus! Wróć do aplikacji i kliknij Synchronizuj paragony." || true
else
  ERR_MSG="${RESP#ERR:}"
  command -v notify-send >/dev/null && notify-send -u critical "Budżet Domowy — Błąd Lidl Plus" "$ERR_MSG" || true
fi
