#!/bin/sh
# N05, part B: guides/operator-guide.md, sections 2 and 3, typed in a clean host, with the steps the guide does not
# give and the installation of 20 December 2026 needed (each marked NOT IN THE GUIDE, with the finding's number of
# the N05 report). Run in the host, in the home folder, by a user who may use Docker:
#   sh host-guide.sh <bundle of the repository> [GPU]      GPU: empty (processor), 1 (as the guide says) or runtime
# The first system administrator's password is read from ~/n05-admin-password. Every command is printed before it runs.
set -eu
BUNDLE=$1; GPU=${2:-}
C="docker compose --env-file production.env -f compose.production.yaml"
run() { printf '\n$ %s\n' "$1"; sh -c "$1"; }

echo "# 2. Before you start: the check"
run 'docker --version && docker compose version && make --version | head -1'
run 'nproc'
run 'free -h'
run 'sudo ss -ltnp | grep -E ":(80|443)\s" || echo "(nothing: 80 and 443 are free)"'

echo "# 3. First installation"
run "git clone -b verification $BUNDLE wiki"      # the guide: git clone <repository-url> wiki; here the bundle of the branch
cd wiki
run 'git log --oneline | head -1'
run 'make'
echo "# 3.1 Settings"
run 'cp production.env.example production.env'
run 'cp providers.example.toml providers.toml'
run 'cat >> production.env <<EOF

WIKI_SMTP_HOST=smtp.example.org
WIKI_SMTP_PORT=587
WIKI_SMTP_TLS=starttls
WIKI_SMTP_USERNAME=wiki@example.org
WIKI_MAIL_FROM=Company Wiki <wiki@example.org>

OLLAMA_CPUS=8
EOF'
echo "# NOT IN THE GUIDE (F-B2, F-B6): the guide says http://ollama:11434 and names no other address"
run "sed -i 's|^address = \"http://127.0.0.1:11434\"|address = \"https://ollama\"|; s|^address = \"http://127.0.0.1:8081\"|address = \"https://reranking\"|; s|^address = \"http://127.0.0.1:8082\"|address = \"https://checking\"|' providers.toml"
run "grep -n '^address' providers.toml"
echo "# NOT IN THE GUIDE (F-B4): with the defaults (4g, 2g) the reranking and checking services are killed for memory, again and again"
run 'printf "RERANKING_MEMORY=12g\nCHECKING_MEMORY=4g\n" >> production.env'
echo "# 3.2 Secrets"
run 'make secrets'
run "printf '%s' 'the-mail-password' > secrets/smtp_password"
echo "# 3.3 Models"
FILTER='grep -a -v -e Extracting -e Downloading -e Waiting -e "Pulling fs" -e Verifying -e "Download complete" -e "Pull complete" -e pulling | cut -c1-300'
printf '\n$ make models\n'
if ! make models > /tmp/make-models.log 2>&1; then
    sh -c "$FILTER" < /tmp/make-models.log
    echo "# NOT IN THE GUIDE (F-B1): the first make models on a server without the wiki's image fails (the build's output is taken for the list of models); typed again"
    run "make models 2>&1 | $FILTER"
else
    sh -c "$FILTER" < /tmp/make-models.log
fi
echo "# 3.4 Database"
run 'make setup 2>&1 | tail -3 | cut -c1-200'
echo "# 3.5 First system administrator (the four answers typed: here read from the input)"
run '{ printf "%s\n%s\n" admin@kestrava.example "Clean Host Administrator"; cat ~/n05-admin-password ~/n05-admin-password; } | make admin 2>&1 | tail -2'
echo "# 3.6 HTTPS certificate: the default, nothing to do"
echo "# 3.7 Start"
if [ -n "$GPU" ]; then run "make up GPU=$GPU 2>&1 | tail -15 | cut -c1-200"; else run 'make up 2>&1 | tail -15 | cut -c1-200'; fi
run "$C ps -a"
echo "# NOT IN THE GUIDE (F-B5): make up ends while the reranking model still warms up (about five minutes on two processors); a question before that fails"
printf '\n$ (wait until the reranking service says Ready, at most 30 minutes)\n'
n=0; until $C logs reranking 2>&1 | grep -q 'Ready'; do n=$((n + 1)); [ "$n" -lt 180 ] || { echo "not ready after 30 minutes"; break; }; sleep 10; done
run 'docker inspect -f "{{.Name}} restarts={{.RestartCount}} oom={{.State.OOMKilled}} {{.State.Status}}" $(docker ps -aq)'
[ -z "$GPU" ] || run "$C exec -T ollama nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv || true"
echo "# the guide's steps are done"
