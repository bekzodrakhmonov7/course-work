#!/bin/bash
# Every 10 minutes: the states of the indexing work, the passages, the GPU, the runtime's models.
. "$(dirname "$0")/env.sh"
while true; do
  echo "$(date -u +%FT%TZ) work: $($PSQL "SELECT string_agg(state || '=' || n, ' ') FROM (SELECT state::text, count(*) n FROM indexing_work GROUP BY 1 ORDER BY 1) s") passages=$($PSQL "SELECT count(*) FROM page_chunks") gpu=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader) models: $($C exec -T ollama ollama ps | tail -n +2 | awk '{print $1, $5, $6, $7}' | tr '\n' ';')"
  sleep 600
done
