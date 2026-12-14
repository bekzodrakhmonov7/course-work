#!/usr/bin/env bash
# One run of a question file on this Linux computer, by one command and without attendance (spec: complex questions,
# "The run as one command on Linux"): the shell counterpart of overnight.ps1, which stays as it is.
#
# The chain, in this order:
#   1. The evaluation installation is brought to the commit of this checkout: its images built, its database
#      migrated, its containers up and waited for (as `make upgrade` does, on the files of the installation's stack).
#   2. The run's wiki-wide settings and its two limits, relevance and checking, are set as a system administrator
#      (the harness's `settings`). A setting is named by its name, of the assistant or of indexing; a name or a value
#      the wiki refuses stops the run here.
#   3. Only with --rebuild: a rebuild of the search index is started as a system administrator, under the indexing
#      settings just set, and waited for with no time limit until its work is done in every hub (the harness's
#      `rebuild-search-index`, which prints how far it has come and stops the run where the rebuild of a version
#      failed, as the installation's database then holds it); then the expected quotes of the run's question file,
#      and of every file of --also-check, are checked against the passages as rebuilt (`expected-quotes --check`).
#      While a check fails nothing is asked: the run stops once every file is checked, and what the checks found is
#      in the log. With --rebuilt, the same but for the start: the rebuild an earlier run made is taken over
#      (`rebuild-search-index --taken-from`), where this checkout differs from the commit of that rebuild in the
#      evaluation folder alone, as after a question file was given the new cut of its evidence.
#   4. The local model is asked, answer memory emptied before every repetition, and its run folder told what is in
#      force, what was changed for the run (each named setting's value before and after, the rebuild and when its
#      work was done, the result of each check) and where each model ran (`ask`); then the passages are read
#      (`passages`), the sentences given rebuilt and checked against every record (`sentences-given`), and the
#      answers rated (`quotes`).
#   5. The same for the cloud model, when the run names one. Without one, nothing of a cloud provider is needed.
#   6. The summary of the quotes runs (`summary`).
# A step of 1, 2 or 3 that fails stops the run before any question is asked. A model whose asking failed is not
# rated; any later step that fails is logged and the next still runs. Without --rebuild and --rebuilt no rebuild of
# the search index is started, nothing is waited for and no check is made; the wiki's own tests are no part of a run.
# Everything printed goes to <runs>/run_<name>_<time>.log, whose last lines are the steps with how each ended; the
# command ends with 1 when a step failed. A run with --rebuild or --rebuilt keeps beside its log the file of what it
# set, rebuilt and checked, <runs>/in_force_<name>_<time>.json, also when it stopped before any question, so that
# what it changed is not lost with it and a run that follows can take its rebuild over.
#
#   evaluation/harness/run.sh --name B1 --load evaluation/runs/<load folder> \
#       --questions evaluation/questions/questions.toml --repetitions 3 --cloud-model anthropic/claude-sonnet-5-5 \
#       --relevance-limit 0.31 --checking-limit 0.62 --setting sentences_given=10 --setting neighbours_each_side=1 \
#       --compose-files "-f compose.production.yaml -f compose.gpu.yaml -f compose.demo.yaml"
#
#   --name NAME              the run's name: its ask runs are <NAME>local and <NAME>cloud, their quotes runs
#                            <NAME>local-quotes and <NAME>cloud-quotes; usable once per commit and day
#   --load FOLDER            the run folder of the load of the installation
#   --questions FILE         the question file
#   --relevance-limit N      the run's relevance limit, from 0 to 1
#   --checking-limit N       the run's checking limit, from 0 to 1
#   --setting NAME=VALUE     a wiki-wide setting of the run, of the assistant or of indexing, e.g. the neighbours
#                            to each side of a sentence given, neighbours_each_side=1; any number of them. The run
#                            folders keep what was then in force, and the rebuild of the sentences given asks with it
#   --rebuild                the search index is rebuilt once the settings are set, e.g. after
#                            --setting passage_overlap_tokens=0, and the expected quotes checked, before the asking
#   --rebuilt FILE           in place of --rebuild: the file an earlier run with a rebuild kept beside its log. No
#                            rebuild is started and that run's is taken over, for the second question file after one
#                            rebuild or a run repeated after its check failed; the expected quotes are checked. Not
#                            taken over once a file outside the evaluation folder differs from that run's commit
#   --also-check FILE        with --rebuild or --rebuilt: another question file whose expected quotes are checked
#                            before the asking, e.g. the other set's; any number of them
#   --repetitions N          how often the local model is asked each question (default 1)
#   --local-model MODEL      the local answering model (default "default": the installation's local default)
#   --cloud-model MODEL      the cloud answering model, <provider>/<model>; left out, only the local model is asked
#   --cloud-repetitions N    how often the cloud model is asked each question (default 1)
#   --ids A,B,C              only these questions, by id
#   --compose-files "..."    the files of the installation's stack, as docker compose is given them; or
#                            WIKI_EVAL_COMPOSE_FILES. Not guessed: other files would start another stack
#   --runs FOLDER            where run folders are made (default evaluation/runs)
#   --dry-run                prints the commands of the chain, as "> <command>", and runs none of them
#
# Before it: the installation is loaded (`load`), WIKI_EVAL_ADMIN_PASSWORD holds the password of its first system
# administrator, and the GPU is free of other programs.
set -u
cd "$(dirname "$0")/../.." || exit 2

NAME='' LOAD='' QUESTIONS='' RELEVANCE='' CHECKING='' IDS=''
REPETITIONS=1 LOCAL_MODEL=default CLOUD_MODEL='' CLOUD_REPETITIONS=1
STACK=${WIKI_EVAL_COMPOSE_FILES:-} RUNS=evaluation/runs DRY_RUN='' REBUILD='' REBUILT=''
SETTINGS=()
ALSO_CHECKED=()

refuse() {
    echo "run.sh: $1" >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case $1 in
        --dry-run) DRY_RUN=1; shift; continue ;;
        --rebuild) REBUILD=1; shift; continue ;;
        -h | --help) sed -n '2,/^set -u$/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
        --*) [ $# -ge 2 ] || refuse "$1 needs a value" ;;
        *) refuse "$1 is not an option of a run" ;;
    esac
    case $1 in
        --name) NAME=$2 ;;
        --load) LOAD=$2 ;;
        --questions) QUESTIONS=$2 ;;
        --relevance-limit) RELEVANCE=$2 ;;
        --checking-limit) CHECKING=$2 ;;
        --setting) SETTINGS+=(--setting "$2") ;;
        --rebuilt) REBUILT=$2 ;;
        --also-check) ALSO_CHECKED+=("$2") ;;
        --repetitions) REPETITIONS=$2 ;;
        --local-model) LOCAL_MODEL=$2 ;;
        --cloud-model) CLOUD_MODEL=$2 ;;
        --cloud-repetitions) CLOUD_REPETITIONS=$2 ;;
        --ids) IDS=$2 ;;
        --compose-files) STACK=$2 ;;
        --runs) RUNS=$2 ;;
        *) refuse "$1 is not an option of a run" ;;
    esac
    shift 2
done

[ -n "$NAME" ] || refuse "--name is needed: the run's name"
[ -n "$LOAD" ] || refuse "--load is needed: the run folder of the load"
[ -n "$QUESTIONS" ] || refuse "--questions is needed: the question file"
[ -n "$RELEVANCE" ] || refuse "--relevance-limit is needed: every run names and enters its own two limits"
[ -n "$CHECKING" ] || refuse "--checking-limit is needed: every run names and enters its own two limits"
[ -n "$STACK" ] || refuse "--compose-files (or WIKI_EVAL_COMPOSE_FILES) is needed: the files of the installation's \
stack, e.g. \"-f compose.production.yaml -f compose.gpu.yaml -f compose.demo.yaml\""
[ -z "$REBUILD" ] || [ -z "$REBUILT" ] || refuse "--rebuild and --rebuilt cannot both be given: a rebuild is \
started for the run, or the one an earlier run made is taken over"
[ ${#ALSO_CHECKED[@]} -eq 0 ] || [ -n "$REBUILD$REBUILT" ] || refuse "--also-check goes with --rebuild or --rebuilt: \
a run without a rebuild of the search index checks no expected quotes"
[ -n "$DRY_RUN" ] || [ -n "${WIKI_EVAL_ADMIN_PASSWORD:-}" ] || refuse "WIKI_EVAL_ADMIN_PASSWORD is needed: the \
password of the first system administrator, who sets the run's settings and limits; nobody is there to be asked"

read -r -a STACK_FILES <<< "$STACK"
COMPOSE=(docker compose --env-file production.env "${STACK_FILES[@]}")
# With the group of the entry point's own imports, which a plain `uv sync` removes: else the run would stop at its
# settings, the installation already rebuilt.
HARNESS=(uv run --group evaluation python -m evaluation.harness)
ONLY=()
[ -z "$IDS" ] || ONLY=(--ids "$IDS")
STAMP=$(date +%Y-%m-%d_%H%M)
LOG="$RUNS/run_${NAME}_${STAMP}.log"
STEPS=()
RATED=()
FAILED=0

# What is in force once the settings and limits are set, handed from `settings` to every `ask` of the run, which
# keeps it in its run folder; and a file older than every run folder this run makes. A dry run writes neither. A run
# with a rebuild keeps the file beside its log: where it stops before any question, no run folder holds what it set
# and rebuilt.
KEPT=''
if [ -n "$DRY_RUN" ]; then
    IN_FORCE='<in-force>' STARTED=''
else
    mkdir -p "$RUNS" || refuse "$RUNS cannot be made"
    STARTED=$(mktemp)
    if [ -n "$REBUILD$REBUILT" ]; then
        KEPT=1 IN_FORCE="$RUNS/in_force_${NAME}_${STAMP}.json"
        trap 'rm -f "$STARTED"' EXIT
    else
        IN_FORCE=$(mktemp)
        trap 'rm -f "$IN_FORCE" "$STARTED"' EXIT
    fi
fi

say() {
    printf '%s\n' "$1"
    [ -n "$DRY_RUN" ] || printf '%s\n' "$1" >> "$LOG"
}

# One step: its command run with its output logged, or in a dry run only printed; how it ended is kept for the
# summary. It gives back the command's own exit code.
step() {
    local title=$1 began=$SECONDS code=0 ended='OK       '
    shift
    say ""
    say "=== $title  ($(date +%H:%M:%S))"
    if [ -n "$DRY_RUN" ]; then
        say "> $*"
    else
        "$@" < /dev/null 2>&1 | tee -a "$LOG"
        code=${PIPESTATUS[0]}
    fi
    if [ "$code" -ne 0 ]; then
        ended="FAILED($code)"
        FAILED=1
    fi
    STEPS+=("$ended $title  ($(((SECONDS - began) / 60)) min)")
    say "=== ${STEPS[${#STEPS[@]} - 1]}"
    return "$code"
}

# The run folder this run made for a run's name, <name>_<commit>_<date>; in a dry run, "<name>".
run_folder() {
    if [ -n "$DRY_RUN" ]; then
        printf '<%s>\n' "$1"
    else
        find "$RUNS" -maxdepth 1 -type d -name "$1_*" -newer "$STARTED" | sort | tail -n 1
    fi
}

finish() {
    say ""
    say "===== SUMMARY ($(date '+%Y-%m-%d %H:%M:%S')) ====="
    if [ -n "$KEPT" ] && [ -s "$IN_FORCE" ]; then
        say "What the run set and rebuilt, for a run that follows it (--rebuilt): $IN_FORCE"
    fi
    for line in "${STEPS[@]}"; do say "$line"; done
    exit "$FAILED"
}

# One model: asked, then its passages read while the installation is as it was, its sentences given rebuilt, its
# answers rated. The suite of quotes is run even when the passages were not read: it refuses the run itself where it
# needs them.
model() {
    local run="$NAME$1" asked quotes
    step "ask $run ($2, x$3)" "${HARNESS[@]}" ask --run "$run" --load "$LOAD" --questions "$QUESTIONS" \
        --model "$2" --repetitions "$3" ${ONLY[@]+"${ONLY[@]}"} --runs "$RUNS" --in-force "$IN_FORCE" || return 0
    asked=$(run_folder "$run")
    step "passages $run" "${HARNESS[@]}" passages --folder "$asked"
    step "sentences-given $run" "${HARNESS[@]}" sentences-given --folder "$asked"
    step "quotes $run-quotes" "${HARNESS[@]}" quotes --run "$run-quotes" --asked "$asked" --runs "$RUNS"
    quotes=$(run_folder "$run-quotes")
    [ -z "$quotes" ] || RATED+=("$quotes")
}

say "Run $NAME, commit $(git rev-parse --short HEAD), started $(date '+%Y-%m-%d %H:%M:%S'), dry run=${DRY_RUN:-0}"
say "$(git status --porcelain -- . ':!evaluation/runs')"

# 1. The installation at the commit of the run, in the order of `make upgrade`: new code never meets an old database.
step "installation: images built" "${COMPOSE[@]}" build || finish
step "installation: database migrated" "${COMPOSE[@]}" run --rm migrate || finish
step "installation: up and waited for" "${COMPOSE[@]}" up --detach --wait || finish

# 2. The settings and the limits of the run.
step "settings and limits" "${HARNESS[@]}" settings --relevance-limit "$RELEVANCE" --checking-limit "$CHECKING" \
    ${SETTINGS[@]+"${SETTINGS[@]}"} --out "$IN_FORCE" || finish

# 3. Asked to, the search index rebuilt under those settings, or the rebuild an earlier run made taken over, and the
#    expected quotes checked against its passages; the file of what is in force is told of all of it, for the run
#    folders. Every question file is checked before the run stops at a check that failed.
checked() {
    step "expected quotes of $1 checked against the passages as rebuilt" \
        "${HARNESS[@]}" expected-quotes --load "$LOAD" --questions "$2" --check --in-force "$IN_FORCE"
}
if [ -n "$REBUILD" ]; then
    step "search index: rebuild started, and waited for until its work is done in every hub" \
        "${HARNESS[@]}" rebuild-search-index --in-force "$IN_FORCE" || finish
elif [ -n "$REBUILT" ]; then
    step "search index: the rebuild an earlier run made taken over, none started" \
        "${HARNESS[@]}" rebuild-search-index --in-force "$IN_FORCE" --taken-from "$REBUILT" || finish
fi
if [ -n "$REBUILD$REBUILT" ]; then
    checked "the question file" "$QUESTIONS"
    for also in ${ALSO_CHECKED[@]+"${ALSO_CHECKED[@]}"}; do
        checked "$also" "$also"
    done
    [ "$FAILED" -eq 0 ] || finish
fi

# 4. and 5. Each model of the run.
model local "$LOCAL_MODEL" "$REPETITIONS"
[ -z "$CLOUD_MODEL" ] || model cloud "$CLOUD_MODEL" "$CLOUD_REPETITIONS"

# 6. The summary of every quotes run of the run.
if [ ${#RATED[@]} -gt 0 ]; then
    step "summary" "${HARNESS[@]}" summary "${RATED[@]}" --out "$RUNS/summary_${NAME}_${STAMP}.md"
fi
finish
