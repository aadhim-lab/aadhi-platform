#!/bin/sh
# Loads Aadhi's workflows and starts n8n. Runs inside the container at every start, so an update of the files is enough.
set -eu
: "${AADHI_N8N_TOKEN:?}"
umask 077
if [ ! -f /home/node/.n8n/aadhi-first-start ]; then
  # n8n makes its database and encryption keys when it starts for the first time, and imports need both.
  n8n start &
  first=$!
  tries=0
  until wget -qO- http://127.0.0.1:5678/healthz/readiness >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -gt 180 ] || ! kill -0 "$first"; then echo "n8n did not start" >&2; exit 1; fi
    sleep 1
  done
  kill "$first"
  wait "$first" || true
  touch /home/node/.n8n/aadhi-first-start
fi
cat > /tmp/key.json <<JSON
[{"id":"aadhiInboundKey1","name":"Aadhi","type":"httpHeaderAuth","data":{"name":"Authorization","value":"Bearer ${AADHI_N8N_TOKEN}"}}]
JSON
n8n import:credentials --input=/tmp/key.json
rm -f /tmp/key.json
n8n import:workflow --separate --input=/workflows
for file in /workflows/*.json; do
  n8n publish:workflow --id="$(sed -n 's/^  "id": "\(.*\)",$/\1/p' "$file")"
done
exec n8n start
