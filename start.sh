#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$DIR/app/backend"
FRONTEND_DIR="$DIR/app/frontend"

if [ ! -d "$FRONTEND_DIR/dist" ]; then
  echo "Budowanie frontendu..."
  (cd "$FRONTEND_DIR" && npm run build)
fi

PORT="${PORT:-8000}"
echo ""
echo "==================================================="
echo "  Budżet Domowy uruchomiony lokalnie:"
echo "  -> http://127.0.0.1:${PORT}"
echo "  Baza danych: ${DIR}/app/budget.db"
echo "  Dane źródłowe: ${DIR}"
echo "==================================================="
echo ""

cd "$BACKEND_DIR"
exec uv run uvicorn main:app --host 127.0.0.1 --port "$PORT"
