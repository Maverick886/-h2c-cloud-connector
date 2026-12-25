#!/usr/bin/with-contenv bashio
set -e

export LOG_LEVEL="$(bashio::config 'log_level')"
export BAMBU_ACCESS_TOKEN="$(bashio::config 'bambu_access_token')"
export BAMBU_REGION="$(bashio::config 'bambu_region')"
export LOW_STOCK_GRAMS="$(bashio::config 'low_stock_grams')"
export NOTIFY_SERVICE="$(bashio::config 'notify_service')"
exec python3 -m app.main
