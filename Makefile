# The commands of an installation of the wiki (compose.production.yaml). For Linux.
#
# A first installation, in this order:
#
#   make secrets   write every secret file with a random value; none that exists is overwritten
#   make models    fetch the default answering and embedding models, and the reranking and checking models
#   make setup     make the database accounts (as the superuser) and migrate (as the owner)
#   make admin     create the first system administrator, asked in the terminal
#   make up        start the wiki: https://localhost, or https://$WIKI_DOMAIN; first warns of an unencrypted disk
#
# Then: `make down` stops it and keeps its volumes, `make logs` follows its logs. A command that starts a container
# first looks for the secret files and providers.toml, and stops with the name of the one that is missing.
#
#   make upgrade   a new version: rebuild the images, migrate, restart, in that order
#   make backup    an encrypted backup of the database and the attachments, into ./backups (README, "Backups")
#   make restore BACKUP=<file> KEY=<private key file>   bring a backup back, database and attachments together
#   make data-key  add a data key with the next number; then restart and re-encrypt (README, "Rotating the data keys")
#   make demo      the demonstration: the wiki and a mail catcher, its screen at http://127.0.0.1:8025
#   make trust     write the reverse proxy's root certificate to a file; for the demonstration only
#   make test-build  the demonstration as the test build, for the evaluation only (compose.test.yaml)
#   make scan      before a release: build the images, then look for known vulnerabilities in the libraries and images
#
# GPU=1 gives the local model runtime the machine's NVIDIA GPUs (compose.gpu.yaml): `make up GPU=1`,
# `make demo GPU=1`. Without it the runtime works on the processor. GPU=runtime gives them to the runtime alone, with
# its settings for a GPU of 8 GB (compose.gpu-runtime.yaml): `make up GPU=runtime`, `make demo GPU=runtime`; beside
# it, `make embedding-on-processor MODEL=<name>` keeps the embedding model on the processor.
#
# Ordinary settings are in production.env, made from production.env.example when missing; providers.toml (from
# providers.example.toml) registers the providers of models.

SHELL := /bin/sh
.DEFAULT_GOAL := help

ENV_FILE := production.env
SECRETS := secrets
# Where `make backup` writes the backups.
BACKUPS := backups
# The name of the database and the host the database answers on inside the project.
DATABASE := wiki
DATABASE_HOST := postgres:5432

COMPOSE_FILES := -f compose.production.yaml
# A way of giving the GPU that is not known is refused, whatever the command: taken as none, it would start the
# runtime on the processor without a word.
ifeq ($(GPU),1)
COMPOSE_FILES += -f compose.gpu.yaml
else ifeq ($(GPU),runtime)
COMPOSE_FILES += -f compose.gpu-runtime.yaml
else ifneq ($(GPU),)
$(error GPU=$(GPU) is not a way of giving the GPU: GPU=1 (compose.gpu.yaml) or GPU=runtime \
	(compose.gpu-runtime.yaml), or leave it out and the runtime works on the processor)
endif
# Where `make trust` writes the reverse proxy's root certificate.
ROOT_CERTIFICATE := wiki-root.crt
COMPOSE = docker compose --env-file $(ENV_FILE) $(COMPOSE_FILES)

# The secret files that may not be empty; beside them, the folder provider_keys.
SECRET_FILES := data_keys postgres_password database_url_superuser database_url_owner database_url_api \
	database_url_worker database_url_expirer

.PHONY: help secrets files models embedding-on-processor setup admin up down logs upgrade demo trust test-build scan \
	backup recipient restore data-key

help:
	@sed -n '3,26p' Makefile | sed 's/^# \{0,1\}//'

$(ENV_FILE):
	cp production.env.example $@

# The folder is the operator's alone (0700), so no other user of the server reaches a file in it. Each file is
# readable by all (0444): a container is handed the file itself, not the folder, and the wiki's containers do not
# run as the operator. Each database address holds its account's password; the superuser's is the password the
# database container is started with. The data keys get a first key, numbered 1: 32 random bytes in base64
# (ADR-0026). An existing data-keys file is kept, so no key is ever lost. The mail server's password is not a file:
# a system administrator sets it on the Mail page under Settings.
secrets:
	@set -eu; \
	random() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }; \
	secret() { \
		if [ -e "$(SECRETS)/$$1" ]; then echo "kept     $(SECRETS)/$$1"; return; fi; \
		printf '%s\n' "$$2" > "$(SECRETS)/$$1"; chmod "$${3:-444}" "$(SECRETS)/$$1"; echo "written  $(SECRETS)/$$1"; \
	}; \
	address() { echo "postgresql://$$1:$$2@$(DATABASE_HOST)/$(DATABASE)"; }; \
	mkdir -p "$(SECRETS)/provider_keys"; chmod 700 "$(SECRETS)"; chmod 755 "$(SECRETS)/provider_keys"; \
	secret data_keys "1 $$(head -c 32 /dev/urandom | base64 | tr -d '\n')"; \
	secret postgres_password "$$(random)"; \
	secret database_url_superuser "$$(address postgres "$$(cat "$(SECRETS)/postgres_password")")"; \
	for account in owner api worker expirer; do \
		secret "database_url_$$account" "$$(address "wiki_$$account" "$$(random)")"; \
	done

# What every command that starts a container needs, looked for before Docker is asked. Where a file it is to hand
# to a container is missing, Docker makes an empty folder of that name and starts the container, which then fails
# on the folder; so the command stops here instead, with the file's name and what to run.
files: $(ENV_FILE)
	@set -eu; \
	refuse() { echo "make: $$1" >&2; exit 1; }; \
	left() { refuse "$$1 is a folder, left by Docker where the file was missing. Remove it (rmdir $$1), then: $$2"; }; \
	for name in $(SECRET_FILES); do \
		file="$(SECRETS)/$$name"; \
		if [ -d "$$file" ]; then left "$$file" "make secrets"; fi; \
		[ -f "$$file" ] || refuse "The secret file $$file is missing. Run: make secrets (it overwrites no file that exists)"; \
		[ -s "$$file" ] || refuse "The secret file $$file is empty. Delete it, then: make secrets"; \
	done; \
	[ -d "$(SECRETS)/provider_keys" ] || refuse "The folder $(SECRETS)/provider_keys is missing. Run: make secrets"; \
	if [ -z "$${WIKI_PROVIDERS_FILE:-}" ] && ! grep -q '^WIKI_PROVIDERS_FILE=' $(ENV_FILE); then \
		if [ -d providers.toml ]; then left providers.toml "cp providers.example.toml providers.toml"; fi; \
		[ -f providers.toml ] || refuse "providers.toml is missing. Run: cp providers.example.toml providers.toml (and give the on-premises provider the address http://ollama:11434)"; \
	fi

# The models are the two the configuration of providers marks as defaults, asked of the wiki itself, so no second
# list of them exists. It names only those of the project's own runtime, and says which default is another
# provider's and so not fetched. A one-off container with a way out fetches them and is removed; the runtime that
# `make up` starts has none. The models of the two TEI services, named by RERANKING_MODEL and CHECKING_MODEL in
# production.env, are fetched the same way.
models: files
	@set -eu; \
	models=$$($(COMPOSE) run --rm -T default-models); \
	if [ -z "$$models" ]; then echo "No default model is the local runtime's: nothing to fetch."; \
	else echo "fetching:" $$models; $(COMPOSE) run --rm models $$models; fi; \
	$(COMPOSE) run --rm tei-models

# For a GPU the answering model fills (compose.gpu-runtime.yaml): the embedding model, named here by the operator as
# providers.toml names it, so that no second list of models exists, is kept on the processor. In the runtime's volume
# it is made anew under its own name, from itself, with the runtime's parameter `num_gpu 0`; the wiki, which asks for
# it by its name and gives no option, then gets it on the processor. The wiki must be running and the model fetched.
# The way back is to fetch the model again: `make models` writes its manifest as published, so after it this command
# is run again where the model is to stay on the processor. Only a model named on the command itself is taken: a MODEL
# the operator's shell happens to hold could be the answering model's. The file the model is made from is removed
# from the container whether the runtime made the model or refused.
embedding-on-processor: $(ENV_FILE)
	@set -eu; \
	refuse() { echo "make: $$1" >&2; exit 1; }; \
	[ "$(origin MODEL)" = "command line" ] && [ -n "$(MODEL)" ] \
		|| refuse "Name the embedding model as providers.toml names it: make embedding-on-processor MODEL=<name>"; \
	$(COMPOSE) exec -T ollama /bin/sh -euc \
		'file=$$(mktemp); trap "rm -f $$file" EXIT; printf "FROM %s\nPARAMETER num_gpu 0\n" "$$1" > "$$file"; \
		ollama create "$$1" -f "$$file"' \
		embedding-on-processor "$(MODEL)"

# One-off containers, removed when done. Starting the wiki never changes the database's structure.
setup: files
	$(COMPOSE) run --rm accounts
	$(COMPOSE) run --rm migrate

admin: files
	$(COMPOSE) run --rm admin

# The disk check (disk-check.sh) warns when Docker's data does not lie on an encrypted device, and says when it could
# not check; it never stops the wiki from starting.
up: files
	@sh disk-check.sh
	$(COMPOSE) up --detach --wait

# With the demonstration's file and every profile, so that the mail catcher and its network go too, and the network
# of the container that fetched the models.
down: COMPOSE_FILES += -f compose.demo.yaml
down: $(ENV_FILE)
	$(COMPOSE) --profile '*' down --remove-orphans

logs: $(ENV_FILE)
	$(COMPOSE) logs --follow

# In this order, so that new code never meets an old database. make stops at the first step that fails: when the
# migration fails nothing is restarted and the containers that were running keep running, as the old version.
upgrade: files
	$(COMPOSE) build
	$(COMPOSE) run --rm migrate
	$(COMPOSE) up --detach --wait

# A backup asks nothing, so it can be scheduled (README, "Backups"). The container encrypts before anything leaves
# it; the file is written under another name and takes its own only when whole. Without the recipient it refuses
# before anything is written, and no setting makes a backup without it.
backup: recipient files
	@set -eu; \
	mkdir -p $(BACKUPS); \
	file="$(BACKUPS)/wiki-$$(date -u +%Y%m%dT%H%M%SZ).age"; \
	if $(COMPOSE) run --rm -T backup > "$$file.partial"; then \
		mv "$$file.partial" "$$file"; echo "written  $$file"; \
	else rm -f "$$file.partial"; echo "make: The backup failed; no backup was written." >&2; exit 1; fi

recipient:
	@set -eu; \
	file="$(SECRETS)/backup_recipient"; \
	if [ -d "$$file" ]; then echo "make: $$file is a folder, left by Docker where the file was missing. Remove it (rmdir $$file)." >&2; exit 1; fi; \
	[ -s "$$file" ] || { echo "make: The backup recipient $$file is missing. Make a key pair with age-keygen on your own machine, not on the server, and put its public key (age1...) in $$file (README, \"Backups\"). No backup is made without it." >&2; exit 1; }

# The long-running services that use the database and the attachments stop, the backup is restored, and they start
# again, whether it worked or not: a backup that cannot be opened or restored changes nothing. Only the line of the
# private key is handed to the container, on its input before the backup. Once restored, the api, which holds the data
# keys, checks that they are those the stored data needs; the command fails saying what to do when they are not.
restore: files
	@set -eu; \
	refuse() { echo "make: $$1" >&2; exit 1; }; \
	[ -n "$(BACKUP)" ] && [ -n "$(KEY)" ] || refuse "Name the backup and the private key: make restore BACKUP=$(BACKUPS)/<file>.age KEY=<private key file>"; \
	[ -f "$(BACKUP)" ] || refuse "The backup $(BACKUP) is missing."; \
	[ -f "$(KEY)" ] || refuse "The private key $(KEY) is missing."; \
	$(COMPOSE) stop api worker; \
	status=0; \
	{ grep -m 1 '^AGE-SECRET-KEY-' "$(KEY)" || true; cat "$(BACKUP)"; } | $(COMPOSE) run --rm -T restore || status=$$?; \
	$(COMPOSE) up --detach --wait; \
	[ "$$status" -eq 0 ] || exit $$status; \
	$(COMPOSE) exec -T api python -m course_work.re_encrypt --check \
		|| refuse "The backup is restored, but $(SECRETS)/data_keys lacks data keys it needs (above). Put in the data keys of the installation the backup came from, then: $(COMPOSE) restart api worker"

# A data key with the next number and a fresh random value, appended to the data-keys file by data-key.sh; no line
# there is changed. The wiki writes with it once restarted (`make up`); re-encrypting moves what it stored to it.
data-key:
	@sh data-key.sh "$(SECRETS)/data_keys"

# The wiki as `make up` starts it, with the mail catcher of compose.demo.yaml. `make down` stops it too.
demo: COMPOSE_FILES += -f compose.demo.yaml
demo: files
	$(COMPOSE) up --detach --wait

# The demonstration whose API and worker take the settings for tests only (compose.test.yaml), set on the command:
# `make test-build WIKI_TEST_MEANING_ONLY=true`. Built anew each time, so the image is of the code in the folder.
test-build: COMPOSE_FILES += -f compose.demo.yaml -f compose.test.yaml
test-build: files
	$(COMPOSE) up --build --detach --wait

# The reverse proxy's internal authority is trusted by nobody until its root certificate is handed out. In an
# organisation that is the administrator's act; this is for showing the wiki on one's own machine.
trust: $(ENV_FILE)
	@$(COMPOSE) exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > $(ROOT_CERTIFICATE) \
		|| { rm -f $(ROOT_CERTIFICATE); exit 1; }
	@echo "The reverse proxy's root certificate is in $(ROOT_CERTIFICATE): add it to the browser's trusted authorities."
	@printf '\033[1;31m%s\033[0m\n' "FOR DEMONSTRATION ONLY, NOT FOR PRODUCTION: WHOEVER HOLDS THIS AUTHORITY'S KEY CAN PASS FOR ANY SITE TO A BROWSER THAT TRUSTS IT."

# Known vulnerabilities (SR-16), before every release, by one scanner at a fixed version (Trivy): the libraries as
# uv.lock and frontend/package-lock.json fix them (the API's and the worker's, the web client's), then every image an
# installation runs, the wiki's own built anew. Every target is scanned; a finding of high or critical severity that a
# fixed version exists for makes the status other than 0. One without a fix cannot be closed, only waited out; so
# can one in a third-party image whose latest release still carries it, written down in .trivyignore.yaml with its
# reason and a date it expires on. Trivy keeps its database of vulnerabilities in the volume trivy-cache.
TRIVY := docker run --rm -v trivy-cache:/root/.cache -v "$(CURDIR)/.trivyignore.yaml:/ignore.yaml:ro"
TRIVY_IMAGE := aquasec/trivy:0.77.0
TRIVY_RULES := --quiet --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --ignorefile /ignore.yaml --exit-code 1
scan: COMPOSE_FILES += -f compose.demo.yaml
scan: $(ENV_FILE)
	$(COMPOSE) build
	@set -eu; found=0; \
	echo "scanning the libraries"; \
	$(TRIVY) -v "$(CURDIR)/pyproject.toml:/src/pyproject.toml:ro" -v "$(CURDIR)/uv.lock:/src/uv.lock:ro" \
		-v "$(CURDIR)/frontend/package.json:/src/frontend/package.json:ro" \
		-v "$(CURDIR)/frontend/package-lock.json:/src/frontend/package-lock.json:ro" \
		$(TRIVY_IMAGE) fs $(TRIVY_RULES) /src || found=1; \
	for image in $$($(COMPOSE) --profile '*' config --images | sort -u); do \
		echo "scanning $$image"; \
		$(TRIVY) -v /var/run/docker.sock:/var/run/docker.sock $(TRIVY_IMAGE) image $(TRIVY_RULES) "$$image" || found=1; \
	done; \
	exit $$found
