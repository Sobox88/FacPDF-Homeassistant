#!/usr/bin/with-contenv bashio
set -e

export HA_URL
export HA_TOKEN
export DATA_DIR="/data"

HA_URL=$(bashio::config 'ha_url')
HA_TOKEN=$(bashio::config 'ha_token')
if [ -z "$HA_TOKEN" ] && [ -n "${SUPERVISOR_TOKEN:-}" ]; then
  HA_TOKEN="$SUPERVISOR_TOKEN"
fi

mkdir -p /data/pdf /data/charts
exec uvicorn main:app --host 0.0.0.0 --port 8099
