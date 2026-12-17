# 01: Branch, base tag and the recipe of the verification installation

**Status:** ready-for-agent
**Blocked by:** none
**Decides:** nothing; every other ticket depends on it

## What to do

1. Create branch `verification` from `complex-questions` (HEAD at the time of writing: f3b755e). The untracked
   files of the checkout stay as they are.
2. Stop the author's installation without losing anything: `docker compose -p wiki stop`. Write down which
   containers were running (`evaluation/verification/author-installation.txt`) so that ticket 10 starts the same.
3. Work out and prove, by doing it once, the recipe of a **fresh installation of Compose project `wikiverify`**
   from this checkout: own volumes (`wikiverify_*`), the demonstration's mail catcher, GPU as `GPU=runtime`, the
   same `providers.toml` and `secrets/` as the author's installation, the local models available without touching
   `wiki_ollama-models` (copy the volume's content into `wikiverify_ollama-models` once; the wipe step of the recipe
   keeps that volume). The Makefile fixes the project name in `compose.production.yaml`; pass `-p wikiverify` in
   the Compose command and do not edit the compose files.
4. Write the recipe to `evaluation/verification/environment.md` as commands that can be pasted:
   - **fresh**: wipe (`wikiverify_postgres-data`, `wikiverify_attachments` and whatever else holds state, never
     the models), set up, migrate, first system administrator (password from `secrets/eval_admin_password`), up,
     wait until healthy, root certificate for the harness (`--ca-file`);
   - the same as the **test build**, with each of the four settings for tests only (`compose.test.yaml`);
   - **load** of the fixture with the harness (with and without `--with-injection-layer`, content scan on / off);
   - the values every suite needs: the Compose command string, the project name, API and site addresses, the mail
     catcher's address, the `--psql` command, the daily token limit raised (see `evaluation/README.md`, "Runs");
   - stop, start, logs.
5. Run the unit tests of the harness suites (`evaluation/harness/tests/test_{injection,policy,pcap,records,limits,suites,loader,plan,state_check}.py`)
   and the checks of the set (`evaluation/README.md`, "Checking the set"): each must pass before anything is
   measured. A failing harness test is fixed here.
6. Leave **V0** up: a fresh normal-build installation with the fixture loaded, content scan off during the load
   (said in the report), then on. Tickets 02 and 03 only read it.
7. Commit, then tag the commit `verification-base`.

## Done when

- [ ] `verification` exists, tagged `verification-base`
- [ ] `environment.md` holds the recipe, and V0 was built by following it word for word
- [ ] harness suite tests and set checks pass
- [ ] report `evaluation/runs/V01-environment_<commit>_<date>/report.md` (no criteria table; the commands, the
      versions of Docker, Compose, the images and the models, and every obstacle met)
