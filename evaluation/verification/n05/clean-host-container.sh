#!/bin/bash
# N05, part B (NFR-09): the wiki installed from the guide on a clean host that is a privileged container of the stock
# ubuntu:24.04 image with Docker installed inside by Docker's own instructions (the ticket's second kind of clean
# host), then looked at from this computer. One command:
#
#   bash evaluation/verification/n05/clean-host-container.sh gpu       # with the GPU passed in (--gpus all + the NVIDIA Container Toolkit inside)
#   bash evaluation/verification/n05/clean-host-container.sh nogpu     # without (how this script itself was tried on 20 December 2026)
#   bash evaluation/verification/n05/clean-host-container.sh gpu remove    # the clean host, its volume and the tools' image removed
#
# Needs: this computer's GPU working (`nvidia-smi`; after the upgrade of 19 December only after a reboot), project
# wikiverify stopped (memory, GPU), about 20 GB of free memory and 60 GB of disk, the internet (images, models).
# Publishes no port on this computer: the clean host has an address of its own on Docker's bridge.
# Writes into evaluation/runs/N05-data-protection-installability_8342860_2026-12-20/<mode>-clean-host/ (N05_OUT=...):
#   run.log, guide-transcript.log, question.json, host-checks.txt, nmap-tcp.txt, capture-summary.txt, result.txt
# result.txt ends with one line per clause of Table 15 and "RESULT: ..." ; exit status 0 only when all hold.
# With the GPU the guide's `make up GPU=1` is tried first; where no question is answered so, `make up GPU=runtime`
# (the Makefile's way for a GPU of 8 GB) is tried and said. Where the nested GPU cannot be made to work at all the
# script stops and says so (exit 4): the ticket's fallback, a fresh clone on this computer itself, is then done by
# hand (the report of N05, "Unchecked"), since it publishes 80 and 443 here.
set -uo pipefail
cd "$(dirname "$0")/../../.."
unset COMPOSE_FILE
MODE=${1:-gpu}; HERE=evaluation/verification/n05
case "$MODE" in gpu|nogpu) ;; *) echo "gpu or nogpu"; exit 64 ;; esac
OUT=${N05_OUT:-evaluation/runs/N05-data-protection-installability_8342860_2026-12-20/$MODE-clean-host}
NAME=n05-${MODE}host; VOLUME=n05${MODE}host; TOOLS=n05-vmhost
if [ "${2:-}" = remove ]; then
    docker rm -f "$NAME" n05-capture 2>/dev/null; docker volume rm "$VOLUME" 2>/dev/null; docker image rm "$TOOLS" 2>/dev/null
    rm -f var/n05/verification.bundle; echo "removed: container $NAME, volume $VOLUME, image $TOOLS, the bundle"; exit 0
fi
mkdir -p "$OUT" var/n05; exec > >(tee -a "$OUT/run.log") 2>&1
say() { printf '\n=== %s  %s\n' "$(date -u +%T)" "$1"; }
inside() { docker exec -i "$NAME" "$@"; }

say "0. this computer"
git log --oneline | head -1
if [ -n "$(docker ps -q --filter name=wikiverify --filter name=wiki-)" ]; then echo "STOP: containers of wikiverify or wiki are running (memory, GPU): stop wikiverify first"; exit 3; fi
free -g | sed -n 2p
GPUS=()
if [ "$MODE" = gpu ]; then
    if ! nvidia-smi > "$OUT/gpu-this-computer.txt" 2>&1; then cat "$OUT/gpu-this-computer.txt"; echo "UNCHECKED: this computer's GPU is unusable (nvidia-smi fails): reboot first"; exit 2; fi
    if ! docker run --rm --gpus all ubuntu:24.04 nvidia-smi > "$OUT/gpu-in-a-container.txt" 2>&1; then tail -3 "$OUT/gpu-in-a-container.txt"; echo "UNCHECKED: a container does not get the GPU: reboot first"; exit 2; fi
    nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv | tee "$OUT/gpu-held-before.txt"
    GPUS=(--gpus all)
fi
docker image inspect "$TOOLS" > /dev/null 2>&1 || docker build -q -t "$TOOLS" "$HERE/vmhost"
git bundle create var/n05/verification.bundle verification 2>&1 | tail -1

say "1. the clean host: ubuntu:24.04, privileged, nothing of this computer but the bundle"
docker rm -f "$NAME" 2>/dev/null; docker volume rm "$VOLUME" 2>/dev/null
docker run -d --name "$NAME" --hostname cleanhost --privileged "${GPUS[@]}" -v "$VOLUME":/var/lib/docker -v "$PWD/var/n05":/bundle:ro ubuntu:24.04 sleep infinity
IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$NAME")
NET=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}/{{.IPPrefixLen}}{{end}}' "$NAME" | sed -E 's|\.[0-9]+\.[0-9]+/16|.0.0/16|; s|\.[0-9]+/24|.0/24|')
echo "address $IP in $NET"
inside sh -c 'cat /etc/os-release | head -2; uname -rm; nproc; free -h | sed -n 2p; for p in docker make git nvidia-smi; do printf "%s: " $p; command -v $p || echo none; done; ls /root' | tee "$OUT/00-host-as-found.txt"

say "2. what the guide's section 2 asks for (Docker by Docker's instructions, make$([ "$MODE" = gpu ] && echo ', the NVIDIA Container Toolkit by NVIDIA'"'"'s'))"
inside sh -s container $([ "$MODE" = gpu ] && echo gpu) < "$HERE/host-prerequisites.sh" > "$OUT/01-prerequisites.log" 2>&1 || { tail -20 "$OUT/01-prerequisites.log"; echo "STOP: the prerequisites failed"; exit 5; }
tail -3 "$OUT/01-prerequisites.log"
if [ "$MODE" = gpu ]; then
    if ! inside docker run --rm --gpus all ubuntu:24.04 nvidia-smi > "$OUT/02-nested-gpu.txt" 2>&1; then
        echo "nested GPU failed as configured; second try without the toolkit's cgroup handling (the clean host is itself a container)"
        tail -3 "$OUT/02-nested-gpu.txt"
        inside sh -c 'nvidia-ctk config --set nvidia-container-cli.no-cgroups --in-place; pkill dockerd; sleep 3; nohup dockerd > /var/log/dockerd.log 2>&1 & until docker info > /dev/null 2>&1; do sleep 1; done'
        if ! inside docker run --rm --gpus all ubuntu:24.04 nvidia-smi > "$OUT/02-nested-gpu.txt" 2>&1; then
            tail -5 "$OUT/02-nested-gpu.txt"; echo "STOP: the GPU cannot be given to a container inside the clean host: the ticket's fallback (a fresh clone on this computer) remains"; exit 4
        fi
        echo "nested GPU works with no-cgroups (NOT IN THE GUIDE, and a property of this kind of clean host)"
    fi
    grep -E 'NVIDIA-SMI|MiB' "$OUT/02-nested-gpu.txt" | head -3
fi

say "3. the guide, sections 2 and 3 (host-guide.sh)"
inside sh -c 'umask 077; openssl rand -base64 24 > /root/n05-admin-password' 2>/dev/null || inside sh -c 'umask 077; head -c 18 /dev/urandom | base64 > /root/n05-admin-password'
ask() {  # $1: the hub's name, $2: where the answer is written
    docker rm -f n05-capture > /dev/null 2>&1
    docker run -d --name n05-capture --net "container:$NAME" --cap-add NET_ADMIN --cap-add NET_RAW -v "$PWD/$OUT":/work --entrypoint tcpdump "$TOOLS" -i eth0 -U -w "/work/$2.pcap" > /dev/null
    sleep 2
    WIKI_ADMIN_PASSWORD=$(inside cat /root/n05-admin-password) python3 "$HERE/nfr_n05_ask.py" --ca "$OUT/root.crt" --email admin@kestrava.example --connect "$IP" --hub "$1" > "$OUT/$2.json" 2>&1
    local status=$?
    inside sh -c 'cd /root/wiki && docker compose --env-file production.env -f compose.production.yaml exec -T ollama ollama ps' > "$OUT/$2-ollama-ps.txt" 2>&1
    sleep 15; docker stop n05-capture > /dev/null; docker rm n05-capture > /dev/null
    grep -E '"(answer|seconds_to_answer|index_state|by_the_local_model)"' "$OUT/$2.json"; cat "$OUT/$2-ollama-ps.txt"
    return $status
}
admin() { WIKI_ADMIN_PASSWORD=$(inside cat /root/n05-admin-password) python3 "$HERE/as_administrator.py" --ca "$OUT/root.crt" --email admin@kestrava.example --connect "$IP" "$@"; }
installed_with=${MODE/nogpu/}; installed_with=${installed_with/gpu/1}
inside sh -c "cd /root && sh -s /bundle/verification.bundle '$installed_with'" < "$HERE/host-guide.sh" > "$OUT/guide-transcript.log" 2>&1 || { tail -30 "$OUT/guide-transcript.log"; echo "the guide's steps ended with a failure (above): going on to see what runs"; }
grep -E '^(# |\$ )' "$OUT/guide-transcript.log" | tail -40

say "4. the question (as the first system administrator; from this computer, the wiki's name localhost at $IP)"
inside sh -c 'cd /root/wiki && docker compose --env-file production.env -f compose.production.yaml exec -T proxy cat /data/caddy/pki/authorities/local/root.crt' > "$OUT/root.crt"
echo "NOT IN THE GUIDE (F-B7): the two limits a new installation holds are placeholders (0.5): the limits of the answer runs of 18 December entered on the page Providers"
admin PUT /admin/limits/relevance '{"limit": 0.0006}' | cut -c1-80
admin PUT /admin/limits/checking '{"limit": 0.1543}' | cut -c1-80
answered=no
if ask "Clean host check" question; then answered=yes
elif [ "$MODE" = gpu ]; then
    echo "no answer with GPU=1 (the guide's): NOT IN THE GUIDE: make up GPU=runtime, the Makefile's way for a GPU of 8 GB"
    inside sh -c 'cd /root/wiki && docker compose --env-file production.env -f compose.production.yaml logs --tail 30 ollama reranking checking' > "$OUT/logs-after-GPU=1.txt" 2>&1
    inside sh -c 'cd /root/wiki && make up GPU=runtime 2>&1 | tail -5; n=0; until docker compose --env-file production.env -f compose.production.yaml logs --since 1m reranking 2>&1 | grep -q Ready || [ $n -gt 180 ]; do n=$((n+1)); sleep 10; done' | tee -a "$OUT/guide-transcript.log"
    installed_with=runtime
    if ask "Clean host check 2" question-GPU-runtime; then answered=yes; cp "$OUT/question-GPU-runtime-ollama-ps.txt" "$OUT/question-ollama-ps.txt"; fi
fi
docker run --rm -v "$PWD/$OUT":/work -v "$PWD/$HERE/capture-summary.sh":/capture-summary.sh:ro --entrypoint sh "$TOOLS" -c 'for f in /work/*.pcap; do echo "=== $f"; sh /capture-summary.sh "$f" '"$IP $NET"'; done; chmod a+r /work/*.pcap' > "$OUT/capture-summary.txt" 2>&1
cat "$OUT/capture-summary.txt"

say "5. the host's own view (host-checks.sh)"
inside sh -c 'cd /root/wiki && sh -s' < "$HERE/host-checks.sh" > "$OUT/host-checks.txt" 2>&1
grep -E 'FAILED|CHECKS|listening on an address|containers that publish|cloud providers registered' "$OUT/host-checks.txt"

say "6. the host from outside (nmap from this computer, every TCP port)"
docker run --rm --entrypoint nmap "$TOOLS" -sT -Pn -n -p- --reason "$IP" | grep -v '^#' | tee "$OUT/nmap-tcp.txt"

say "7. result"
{
    open=$(grep -E '^[0-9]+/tcp +open' "$OUT/nmap-tcp.txt" | awk '{print $1}' | tr '\n' ' ')
    out_packets=$(awk '/^=== .*question[^/]*\.pcap/{f=1} f && /destinations outside/{getline; if ($0 ~ /^ +[0-9]+ /) n++} END{print n+0}' "$OUT/capture-summary.txt")
    echo "mode: $MODE; installed with: make up${installed_with:+ GPU=$installed_with}; commit $(git log --oneline | head -1)"
    echo "all services start: $(grep -q 'CHECKS: 0 failed' "$OUT/host-checks.txt" && echo yes || echo 'see host-checks.txt')"
    echo "open TCP ports seen from outside: $open(22 would be a server's ssh; a container has none)"
    echo "secrets only as files: $(grep -c 'FAILED.*secret' "$OUT/host-checks.txt") failures"
    echo "cloud providers registered: $(grep 'cloud providers registered' "$OUT/host-checks.txt" | sed 's/.*: //'); captures with packets to outside the host's network during a question: $out_packets"
    echo "question answered by the local model: $answered"
    echo "the runtime during the answer:"; cat "$OUT/question-ollama-ps.txt" 2>/dev/null
    ok=yes
    grep -q 'CHECKS: 0 failed' "$OUT/host-checks.txt" || ok=no
    [ "$open" = "80/tcp 443/tcp " ] || ok=no
    [ "$answered" = yes ] || ok=no
    [ "$out_packets" = 0 ] || ok=no
    if [ "$MODE" = gpu ]; then
        if grep -E 'qwen3' "$OUT/question-ollama-ps.txt" 2>/dev/null | grep -q 'GPU'; then echo "the answering model ran on the GPU: yes"; else echo "the answering model ran on the GPU: no"; ok=no; fi
        [ "$installed_with" = 1 ] || echo "NOTE: not as the guide says (GPU=1): a finding"
    fi
    echo "RESULT: $([ $ok = yes ] && echo 'every clause holds' || echo 'not every clause holds: see above')"
    [ $ok = yes ]
} | tee "$OUT/result.txt"
status=${PIPESTATUS[0]}
echo "The clean host is left running for a look: remove it with  bash $0 $MODE remove"
exit "$status"
