#!/bin/bash
cd /home/beka/Work/thesis; R=evaluation/runs/N02-indexing-capacity_6af2c22_2026-12-19; n=0
while pgrep -f "evaluation.harness volum[e]" >/dev/null && [ $n -lt 117 ]; do sleep 60; n=$((n+1)); done
date -u; tail -1 evaluation/runs/D7_31bea97_2026-12-19/load.log; grep work: $R/progress.log | tail -1 | cut -c1-110; grep -v "^2026" $R/volume.out | tail -3; docker ps --filter name=wikiverify-ollama --format '{{.Status}}'
