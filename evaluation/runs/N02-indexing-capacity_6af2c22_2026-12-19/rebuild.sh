#!/usr/bin/env bash
# nfr-environment.md blocks 0, 2, 3, 4b (content scan off), 5, 6 — the installation the D7 volume is loaded into.
. "$(dirname "$0")/env.sh"
set -v
date -u
# 2
docker ps --filter publish=443 --format '{{.Names}}'
$C --profile '*' down --remove-orphans
for v in postgres-data attachments caddy-data caddy-config tls-front log-shipper-state; do docker volume rm wikiverify_$v 2>/dev/null || true; done
docker volume ls -q --filter name=wikiverify_
rm -f "$CA"
# 3
make files
$C build
$C run --rm accounts
$C run --rm migrate
{ printf '%s\n%s\n' admin@kestrava.example 'Evaluation Administrator'; printf '%s\n%s\n' "$WIKI_EVAL_ADMIN_PASSWORD" "$WIKI_EVAL_ADMIN_PASSWORD"; } | $C run --rm -T admin
# 4b
sh disk-check.sh
WIKI_TEST_CONTENT_SCAN_OFF=true $CT up --build --detach --wait
$CT exec -T api env | grep '^WIKI_TEST_'
$CT exec -T worker env | grep '^WIKI_TEST_'
# 5
. "$(dirname "$0")/block5.sh"
# 6
until [ "$($PSQL "SELECT count(*) FROM indexing_work WHERE state IN ('queued', 'indexing')")" = 0 ]; do sleep 5; done
$PSQL "SELECT state, attempts, count(*) FROM indexing_work GROUP BY 1, 2"
$PSQL "SELECT 'users', count(*) FROM users UNION ALL SELECT 'hubs', count(*) FROM hubs UNION ALL SELECT 'pages', count(*) FROM pages UNION ALL SELECT 'attachments', count(*) FROM attachments UNION ALL SELECT 'passages', count(*) FROM page_chunks UNION ALL SELECT 'chat sessions', count(*) FROM chat_sessions UNION ALL SELECT 'question records', count(*) FROM question_records"
date -u
