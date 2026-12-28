#!/bin/bash
# App Service runs this at every start: the database first, then the worker beside the site.
set -euo pipefail
cd "$(dirname "$0")/.."
PGSSLROOTCERT=$(python -m certifi) # the authorities that may vouch for the database server
export PGSSLROOTCERT PYTHONUNBUFFERED=1

echo "== Updating the database"
python -m scripts.prepare
# App Service gives every setting twice. The site and the worker get neither.
unset JOBWEB_OWNER_DATABASE_URL APPSETTING_JOBWEB_OWNER_DATABASE_URL

while true; do
    python -m app.worker || true
    echo "The worker stopped. It starts again in 5 seconds."
    sleep 5
done &

# No proxy headers: ratelimit.py reads visitors' addresses itself. No access log: it would keep them.
# --timeout-keep-alive: longer than the 4 minutes of Azure's own proxy, which else sends requests to a closed line.
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-proxy-headers --no-access-log \
    --timeout-keep-alive 250
