#!/usr/bin/with-contenv bashio
set -e

export LOG_LEVEL="$(bashio::config 'log_level')"

exec python3 -m app.main
