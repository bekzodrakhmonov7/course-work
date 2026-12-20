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
#   make scan      on every change: build the images, then look for known vulnerabilities in the libraries and images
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
# The name alone: the one the database's certificate is made for, and every connection checks (ADR-0029).
DATABASE_NAME_IN_THE_PROJECT := $(firstword $(subst :, ,$(DATABASE_HOST)))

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
# Where production.env names a log destination, the log shipper is started and stopped with the wiki (README,
# "Sending the logs away"); where it names none, nothing is sent.
LOG_DESTINATION := $(shell sed -n 's/^WIKI_LOG_DESTINATION_HOST=//p' $(ENV_FILE) 2>/dev/null | tr -d ' "' | tail -n 1)
ifneq ($(LOG_DESTINATION),)
COMPOSE += --profile logs
endif

# The secret files that may not be empty; beside them, the folder provider_keys.
SECRET_FILES := data_keys postgres_password database_url_superuser database_url_owner database_url_api \
	database_url_worker database_url_expirer postgres_certificate postgres_key

# The internal authority's certificate and, for each service the containers reach over HTTP, its certificate and
# key (internal-certificates.sh, docs/adr/0030). They may not be empty either. The authority's key, internal_ca.key,
# stays beside them and is handed to no container.
INTERNAL_CERTIFICATES := internal_ca.crt $(foreach service,api web ollama reranking checking,\
	internal_$(service).crt internal_$(service).key)
SECRET_FILES += $(INTERNAL_CERTIFICATES)

.PHONY: internal-certificates
.PHONY: help secrets files models embedding-on-processor setup admin up down logs upgrade demo trust test-build scan \
	backup recipient restore data-key database-certificate

help:
	@sed -n '3,26p' Makefile | sed 's/^# \{0,1\}//'

$(ENV_FILE):
	cp production.env.example $@

# The folder is the operator's alone (0700), so no other user of the server reaches a file in it. Each file is
# readable by all (0444): a container is handed the file itself, not the folder, and the wiki's containers do not
# run as the operator. Each database address holds its account's password; the superuser's is the password the
# database container is started with. The data keys get a first key, numbered 1: 32 random bytes in base64
# (ADR-0026). An existing data-keys file is kept, so no key is ever lost. The mail server's password is not a file:
# a system administrator sets it on the Mail page under Settings. Last, the database's certificate and its private
# key (database-certificate.sh, ADR-0029): every connection to the database is over TLS, the certificate checked. An
# address says nothing of TLS: each container that connects is told by compose.production.yaml to verify.
secrets:
	@set -eu; \
	random() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }; \
	secret() { \
		if [ -e "$(SECRETS)/$$1" ]; then echo "kept     $(SECRETS)/$$1"; return; fi; \
		printf '%s\n' "$$2" > "$(SECRETS)/$$1"; chmod "$${3:-444}" "$(SECRETS)/$$1"; echo "written  $(SECRETS)/$$1"; \
	}; \
	address() { echo "postgresql://$$1:$$2@$(DATABASE_HOST)/$(DATABASE)"; }; \
	mkdir -p "$(SECRETS)/provider_keys"; chmod 700 "$(SECRETS)"; chmod 755 "$(SECRETS)/provider_keys"; \
	mkdir -p "$(SECRETS)/log_destination"; chmod 755 "$(SECRETS)/log_destination"; \
	secret data_keys "1 $$(head -c 32 /dev/urandom | base64 | tr -d '\n')"; \
	secret postgres_password "$$(random)"; \
	secret database_url_superuser "$$(address postgres "$$(cat "$(SECRETS)/postgres_password")")"; \
	for account in owner api worker expirer; do \
		secret "database_url_$$account" "$$(address "wiki_$$account" "$$(random)")"; \
	done; \
	sh database-certificate.sh "$(SECRETS)" "$(DATABASE_NAME_IN_THE_PROJECT)"

# The database's certificate and key alone, which an installation from before them lacks: `make upgrade` writes
# them, and no other secret. A pair that exists is kept.
database-certificate:
	@sh database-certificate.sh "$(SECRETS)" "$(DATABASE_NAME_IN_THE_PROJECT)"

# The installation's internal authority and the certificates it issues, by which the containers check one another
# over TLS (docs/adr/0030). Written with the other secret files, and by `make upgrade` for an installation made
# before them; none that exists is overwritten. It needs the openssl command.
internal-certificates:
	@sh internal-certificates.sh "$(SECRETS)"

secrets: internal-certificates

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
	[ -d "$(SECRETS)/log_destination" ] || refuse "The folder $(SECRETS)/log_destination is missing. Run: make secrets"; \
	if [ -n "$(LOG_DESTINATION)" ]; then for name in ca.crt client.crt client.key; do \
		[ -s "$(SECRETS)/log_destination/$$name" ] || refuse "$(ENV_FILE) names the log destination $(LOG_DESTINATION), but $(SECRETS)/log_destination/$$name is missing or empty (README, \"Sending the logs away\")"; \
	done; fi; \
	if [ -z "$${WIKI_PROVIDERS_FILE:-}" ] && ! grep -q '^WIKI_PROVIDERS_FILE=' $(ENV_FILE); then \
		if [ -d providers.toml ]; then left providers.toml "cp providers.example.toml providers.toml"; fi; \
		[ -f providers.toml ] || refuse "providers.toml is missing. Run: cp providers.example.toml providers.toml (and give the on-premises provider the address https://ollama)"; \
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
# migration fails nothing is restarted and the containers that were running keep running, as the old version. The
# migration's container starts the database it depends on anew where the file changed what the database is started
# with: so it is at the upgrade to TLS-only connections (ADR-0029), which the old version's containers, still
# running, cannot make, until the last step starts them as the new version. An installation
# made before the internal certificates is first given them.
upgrade: database-certificate internal-certificates files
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

# Known vulnerabilities (SR-16), on every change (.github/workflows/scan.yaml) and before every release, by scanners
# at fixed versions, each in a container: Trivy on the libraries as uv.lock and frontend/package-lock.json fix them
# and on every image an installation runs, the wiki's own built anew with nothing kept from an earlier build, so that
# they hold the fixes Debian has published since; pip-audit on the Python libraries and npm audit
# on the JavaScript ones, of every severity. Every target is scanned; a finding makes the status other than 0: in an
# image, one of high or critical severity that a fixed version exists for; in a library, any. One without a fix
# cannot be closed, only waited out: an image's is passed over until its fix is out and stops the scan from that day,
# a library's is written down. So is one in a third-party image whose latest release still carries it. The findings
# written down, each with its reason and a date it expires on, 14 days ahead at most: .trivyignore.yaml for Trivy,
# .pip-audit-ignore for pip-audit; an entry past its date counts no more. Trivy keeps its database of
# vulnerabilities in the volume trivy-cache.
TRIVY := docker run --rm -v trivy-cache:/root/.cache -v "$(CURDIR)/.trivyignore.yaml:/ignore.yaml:ro"
TRIVY_IMAGE := aquasec/trivy:0.77.0
TRIVY_RULES := --quiet --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --ignorefile /ignore.yaml --exit-code 1
PIP_AUDIT_IMAGE := ghcr.io/astral-sh/uv:0.13.17-python3.13-trixie-slim
PIP_AUDIT := uvx pip-audit==2.10.1 --disable-pip --no-deps --progress-spinner off
NPM_AUDIT_IMAGE := node:24.24.0-bookworm-slim
scan: COMPOSE_FILES += -f compose.demo.yaml
scan: $(ENV_FILE)
	$(COMPOSE) build --no-cache
	@set -eu; found=0; \
	echo "scanning the libraries"; \
	$(TRIVY) -v "$(CURDIR)/pyproject.toml:/src/pyproject.toml:ro" -v "$(CURDIR)/uv.lock:/src/uv.lock:ro" \
		-v "$(CURDIR)/frontend/package.json:/src/frontend/package.json:ro" \
		-v "$(CURDIR)/frontend/package-lock.json:/src/frontend/package-lock.json:ro" \
		$(TRIVY_IMAGE) fs $(TRIVY_RULES) /src || found=1; \
	echo "scanning the Python libraries"; \
	written_down=$$(awk -v today="$$(date +%F)" '!/^#/ && NF && $$2 >= today { printf "--ignore-vuln %s ", $$1 }' \
		.pip-audit-ignore); \
	docker run --rm -v "$(CURDIR)/pyproject.toml:/src/pyproject.toml:ro" -v "$(CURDIR)/uv.lock:/src/uv.lock:ro" \
		-w /src $(PIP_AUDIT_IMAGE) sh -c "uv export --quiet --frozen --all-groups --all-extras --no-hashes \
		--no-emit-project -o /tmp/requirements.txt && $(PIP_AUDIT) -r /tmp/requirements.txt $$written_down" || found=1; \
	echo "scanning the JavaScript libraries"; \
	docker run --rm -v "$(CURDIR)/frontend/package.json:/src/package.json:ro" \
		-v "$(CURDIR)/frontend/package-lock.json:/src/package-lock.json:ro" \
		-w /src $(NPM_AUDIT_IMAGE) npm audit || found=1; \
	for image in $$($(COMPOSE) --profile '*' config --images | sort -u); do \
		echo "scanning $$image"; \
		$(TRIVY) -v /var/run/docker.sock:/var/run/docker.sock $(TRIVY_IMAGE) image $(TRIVY_RULES) "$$image" || found=1; \
	done; \
	exit $$found
