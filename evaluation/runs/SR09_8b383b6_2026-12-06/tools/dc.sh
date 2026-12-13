#!/bin/sh
# docker compose as project ear06 (X=a) or ear06b (X=b).
X="${X:-a}"; [ "$X" = a ] && P=ear06 || P=ear06b
cd "C:/Users/Admin/ear06/$X" || exit 1
exec docker compose -p "$P" --env-file production.env -f compose.production.yaml -f "C:/Users/Admin/ear06/override-$X.yaml" "$@"
