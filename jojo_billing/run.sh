#!/usr/bin/with-contenv bashio
export DATA_DIR="/data"
bashio::log.info "Demarrage de Jojo Domo Billing"
cd /app
exec python3 -m uvicorn main:app --host 0.0.0.0 --port 8099
