#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Użycie: $0 <user>@<adres-raspberry-pi> [katalog_docelowy]"
  echo "Przykład: $0 pi@raspberrypi.local"
  echo "Przykład: $0 pi@192.168.1.50 ~/apps/budget"
  exit 1
fi

TARGET="$1"
REMOTE_DIR="${2:-~/apps/budget}"
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> 1/5 Sprawdzanie połączenia SSH z ${TARGET}..."
ssh -o ConnectTimeout=10 "$TARGET" "echo 'Połączono z: '\$(hostname)' ('\$(uname -m)')'"

echo "==> 2/5 Sprawdzanie / instalacja Docker na Raspberry Pi..."
ssh "$TARGET" bash -s <<'REMOTE_DOCKER'
set -euo pipefail
if ! command -v docker >/dev/null 2>&1; then
  echo "Instaluję Docker (oficjalny skrypt get.docker.com)..."
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker "$USER"
  echo "Docker zainstalowany!"
fi
if ! docker compose version >/dev/null 2>&1; then
  echo "Instaluję docker-compose-plugin..."
  sudo apt-get update && sudo apt-get install -y docker-compose-plugin
fi
REMOTE_DOCKER

echo "==> 3/5 Tworzenie struktury katalogów ${REMOTE_DIR}/data/files/paragony..."
ssh "$TARGET" "mkdir -p ${REMOTE_DIR}/app ${REMOTE_DIR}/data/files/paragony"

echo "==> 4/5 Kopiowanie kodu aplikacji, bazy budget.db i plików źródłowych..."
# Bezpieczny spójny zrzut SQLite (WAL checkpoint) zanim prześlemy bazę na Pi
if [ -f "${LOCAL_DIR}/app/budget.db" ]; then
  python3 -c "import sqlite3; c=sqlite3.connect('${LOCAL_DIR}/app/budget.db'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.close()"
fi

rsync -avz --delete \
  --exclude 'backend/.venv' \
  --exclude 'backend/__pycache__' \
  --exclude 'frontend/node_modules' \
  --exclude 'frontend/dist' \
  --exclude '.biedronka_profile' \
  --exclude 'budget.db*' \
  "${LOCAL_DIR}/app/" "${TARGET}:${REMOTE_DIR}/app/"

scp "${LOCAL_DIR}/docker-compose.yml" "${TARGET}:${REMOTE_DIR}/docker-compose.yml"

# Baza SQLite z pełną historią (wyciągi, CSV, 273 paragony, zapisane sesje Lidl & Biedronka)
if [ -f "${LOCAL_DIR}/app/budget.db" ]; then
  scp "${LOCAL_DIR}/app/budget.db" "${TARGET}:${REMOTE_DIR}/data/budget.db"
fi

# Pliki źródłowe PDF/CSV oraz folder paragony/
rsync -avz "${LOCAL_DIR}/"*.pdf "${LOCAL_DIR}/"*.csv "${TARGET}:${REMOTE_DIR}/data/files/" 2>/dev/null || true
if [ -d "${LOCAL_DIR}/paragony" ]; then
  rsync -avz "${LOCAL_DIR}/paragony/" "${TARGET}:${REMOTE_DIR}/data/files/paragony/"
fi

echo "==> 5/5 Budowanie i uruchamianie kontenera Docker na Raspberry Pi..."
ssh "$TARGET" "cd ${REMOTE_DIR} && (docker compose up -d --build || sudo docker compose up -d --build)"

PI_IP="$(ssh "$TARGET" "hostname -I | awk '{print \$1}'")"
echo ""
echo "=========================================================="
echo "  GOTOWE! Aplikacja Budżet Domowy działa na Raspberry Pi:"
echo "  -> http://${PI_IP}:8000"
echo "  Katalog na Pi: ${REMOTE_DIR}"
echo "  Auto-synchronizacja Lidl & Biedronka: codziennie o 07:15"
echo "=========================================================="
