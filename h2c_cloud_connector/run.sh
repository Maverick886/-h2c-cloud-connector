#!/usr/bin/with-contenv bashio
set -e

export LOG_LEVEL="$(bashio::config 'log_level')"
export BAMBU_ACCESS_TOKEN="$(bashio::config 'bambu_access_token')"
export BAMBU_REGION="$(bashio::config 'bambu_region')"
export SPOOLMAN_URL="$(bashio::config 'spoolman_url')"
export SPOOLMAN_URL="$(bashio::config 'spoolman_url')"

exec python3 -m app.main
