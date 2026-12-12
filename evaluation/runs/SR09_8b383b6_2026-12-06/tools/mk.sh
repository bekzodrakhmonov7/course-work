#!/bin/sh
# make <args> in installation folder $X (a or b) of C:/Users/Admin/ear06, as compose project ear06 (a) or ear06b (b),
# run in a Linux container (docker:cli + make) against Docker Desktop.
X="${X:-a}"; [ "$X" = a ] && P=ear06 || P=ear06b
H="/run/desktop/mnt/host/c/Users/Admin/ear06"
export MSYS_NO_PATHCONV=1
exec docker run --rm -i -v /var/run/docker.sock:/var/run/docker.sock -v "C:/Users/Admin/ear06:$H" -w "$H/$X" ear04-make \
  make COMPOSE="docker compose -p $P --env-file production.env -f compose.production.yaml -f $H/override-$X.yaml" "$@"
