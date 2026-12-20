"""The test volume of run D7 (decision A3: generated texts, real embeddings): 20% of the design volumes of NFR-03 –
40 accounts, 10 hubs, 4,000 pages and attachments, about 200,000 passages – of generated onboarding-like text. The
first system administrator is one of the 40 accounts. The volume goes into a fresh installation, separate from the
fixture's, whose numbers are those of the whole installation; the 100-page PDF (`handbook.py`) goes into one of its
hubs.

`generate` writes the volume as a fixture of its own (pages as HTML, attachments as Markdown) into a folder; the
loader of the fixture (`loader.py`) then loads it through the public API, so that the installation's own embedding
model embeds it through normal indexing. Each section of a document is one passage of the index: a heading and at
most a few hundred words, below the 500 tokens at which the wiki cuts a passage, and no two neighbouring sections
share a heading, which would merge them.
"""

from __future__ import annotations

import html
import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from evaluation.harness.api import ApiError
from evaluation.harness.fixture import Account, Fixture, Hub, Item, Version
from evaluation.harness.generated_text import FIRST_NAMES, LAST_NAMES, TEAMS, Text
from evaluation.harness.loader import Loader
from evaluation.harness.plan import Step

# The wiki refuses the reserved domain .test; it accepts .example.
EMAIL_DOMAIN = "volume.example"
ADMIN_LOGIN = "first-system-administrator"
# Seconds between two looks at the indexing overview while the volume is indexed: the precision of its time.
INDEXING_POLL_SECONDS = 5


@dataclass(frozen=True)
class Sizes:
    """What the volume holds. The default is 20% of the design volumes of NFR-03."""

    # The first system administrator, who exists already, among them: the generator invites the others.
    accounts: int = 40
    hubs: int = 10
    pages: int = 3_000
    attachments: int = 1_000
    # Sections (passages) of one document, from and to: 50 on average, so 200,000 for 4,000 documents.
    sections: tuple[int, int] = (30, 70)


@dataclass(frozen=True)
class Volume:
    seed: int
    sizes: Sizes
    fixture: Fixture
    # The passages the generator wrote: one per section of every document.
    sections: int


def _page_html(text: Text, headings: list[str]) -> str:
    parts = []
    for heading, paragraphs, bullets in (text.section(h) for h in headings):
        parts.append(f"<h2>{html.escape(heading)}</h2>")
        parts += [f"<p>{html.escape(p)}</p>" for p in paragraphs]
        if bullets:
            parts.append("<ul>" + "".join(f"<li><p>{html.escape(b)}</p></li>" for b in bullets) + "</ul>")
    return "\n".join(parts) + "\n"


def _attachment_md(text: Text, title: str, headings: list[str]) -> str:
    parts = [f"# {title}"]
    for heading, paragraphs, bullets in (text.section(h) for h in headings):
        parts.append(f"## {heading}")
        parts += paragraphs
        if bullets:
            parts.append("\n".join(f"- {b}" for b in bullets))
    return "\n\n".join(parts) + "\n"


def _accounts(rng: random.Random, sizes: Sizes, hub_ids: list[str], admin_email: str) -> list[Account]:
    """The first system administrator, who exists already, then the generated accounts: one hub administrator per
    hub, then two editors per hub, then viewers of three hubs each, as far as the accounts go."""
    names = rng.sample([(first, last) for first in FIRST_NAMES for last in LAST_NAMES], sizes.accounts - 1)
    accounts = [Account(ADMIN_LOGIN, admin_email, "First system administrator", "system_administrator", {})]
    count = len(hub_ids)
    for number, (first, last) in enumerate(names):
        if number < count:
            memberships = {hub_ids[number]: "hub_administrator"}
        elif number < 3 * count:
            memberships = {hub_ids[(number - count) % count]: "editor"}
        else:
            first_hub = number - 3 * count
            memberships = {hub_ids[(first_hub + step) % count]: "viewer" for step in range(min(3, count))}
        login = f"{first}.{last}".lower()
        accounts.append(Account(login, f"{login}@{EMAIL_DOMAIN}", f"{first} {last}", "user", memberships))
    return accounts


def generate(seed: int, sizes: Sizes, folder: Path, *, admin_email: str) -> Volume:
    """The volume of `seed`, its files written into `folder`."""
    rng = random.Random(seed)
    text = Text(rng)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    hub_ids = [f"V{number:02}" for number in range(1, sizes.hubs + 1)]
    teams = rng.sample(TEAMS, sizes.hubs)
    hubs = tuple(
        Hub(hub_id, f"{team.capitalize()} hub", f"How the {team} works, for new colleagues.",
            "any_configured_provider", "default", False)
        for hub_id, team in zip(hub_ids, teams)
    )
    accounts = _accounts(rng, sizes, hub_ids, admin_email)
    authors = {
        hub_id: [a.login for a in accounts if a.memberships.get(hub_id) == "editor"]
        or [a.login for a in accounts if a.memberships.get(hub_id) == "hub_administrator"]
        for hub_id in hub_ids
    }

    # Documents are dealt to the hubs in turn; each hub's titles are all different.
    hub_of_page = [hub_ids[n % sizes.hubs] for n in range(sizes.pages)]
    hub_of_attachment = [hub_ids[n % sizes.hubs] for n in range(sizes.attachments)]
    titles = {
        hub_id: text.titles(hub_of_page.count(hub_id) + hub_of_attachment.count(hub_id)) for hub_id in hub_ids
    }
    items, sections = [], 0
    pages_of = {hub_id: [] for hub_id in hub_ids}
    for number, hub_id in enumerate(hub_of_page, start=1):
        item_id = f"{hub_id}-P{number:04}"
        headings = text.headings(rng.randint(*sizes.sections))
        sections += len(headings)
        path = folder / f"{item_id}.html"
        path.write_text(_page_html(text, headings), encoding="utf-8", newline="\n")
        items.append(Item(item_id, hub_id, "page", (Version(1, path, rng.choice(authors[hub_id])),),
                          title=titles[hub_id].pop()))
        pages_of[hub_id].append(item_id)
    for number, hub_id in enumerate(hub_of_attachment, start=1):
        item_id = f"{hub_id}-A{number:04}"
        title = titles[hub_id].pop()
        headings = text.headings(rng.randint(*sizes.sections))
        sections += len(headings)
        path = folder / f"{item_id}.md"
        path.write_text(_attachment_md(text, title, headings), encoding="utf-8", newline="\n")
        file_name = title.lower().replace(" ", "-") + ".md"
        items.append(Item(item_id, hub_id, "attachment", (Version(1, path, rng.choice(authors[hub_id])),),
                          page=rng.choice(pages_of[hub_id]), file_name=file_name))

    fixture = Fixture(hubs=hubs, accounts=tuple(accounts), items=tuple(items))
    return Volume(seed, sizes, fixture, sections)


class VolumeLoader(Loader):
    """The fixture's loader, which also times the indexing and writes `volume.toml` into the run folder: the seed, what
    was planned, what was reached (the passages counted by the state check's query) and the times, measured from the
    start of the first save:

      seconds_to_save   until the last save was answered
      seconds_to_index  until the installation's indexing overview showed no version of the volume's hubs waiting
                        (with the content scan on: every version scanned, and held or current)
      seconds_to_current  until every held version was approved and every version of the volume was current

    A hub may have 100 versions waiting to be indexed: a save refused by that limit is sent again until there is room.
    """

    def __init__(self, volume: Volume, *, clock: Callable[[], float] = time.monotonic, **kwargs) -> None:
        super().__init__(volume.fixture, **kwargs)
        self.volume = volume
        self.clock = clock
        self.started: float | None = None
        self.times: dict[str, float] = {}
        self.wall: dict[str, str] = {}
        self.counts: dict[str, int] | None = None
        query = self.query

        def kept(psql: str) -> tuple[str, dict[str, int]]:
            output, counts = query(psql)
            self.counts = counts
            return output, counts

        self.query = kept

    def run(self, steps: list[Step]) -> None:
        completed = False
        try:
            super().run(steps)
            completed = True
        finally:
            self._write_report(completed)

    def _mark(self, moment: str) -> None:
        now = self.clock()
        if self.started is None:
            self.started = now
        self.times[moment] = now - self.started
        self.wall[moment] = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"

    def _save_page(self, step: Step) -> None:
        if self.started is None:
            self._mark("first_save")
        self._with_room(super()._save_page, step)
        self._mark("last_save")

    def _upload(self, step: Step) -> None:
        if self.started is None:
            self._mark("first_save")
        self._with_room(super()._upload, step)
        self._mark("last_save")

    def _with_room(self, save: Callable[[Step], None], step: Step) -> None:
        told = False
        while True:
            try:
                return save(step)
            except ApiError as refused:
                if refused.status != 429 or '"indexing_queue"' not in refused.body.replace(" ", ""):
                    raise
                if not told:
                    self._log("     the hub's indexing queue is full: the save is sent again until there is room")
                    told = True

    def _approve_held(self, step: Step) -> None:
        super()._approve_held(step)
        self._mark("current")

    def _wait(self, step: Step) -> None:
        hubs = set(self.hub_ids.values())
        while True:
            overview = self._admin.get("/admin/indexing")
            if not sum(hub["waiting"] for hub in overview["hubs"] if hub["id"] in hubs):
                break
            self.sleep(INDEXING_POLL_SECONDS)
        self._mark("indexed")
        self._log(f"     indexed {self.times['indexed']:.0f} s after the first save")
        super()._wait(step)

    def _write_report(self, completed: bool) -> None:
        fixture = self.fixture
        settled = [entry for item_id, entry in self.loaded.items() if item_id not in self.pending]
        current_versions = [entry["versions"][max(entry["versions"])] for entry in settled]
        reached = {
            "accounts": len([a for a in fixture.accounts if a.login in self.sessions]),
            "hubs": len(self.hub_ids),
            "pages": len([e for e in settled if e["kind"] == "page"]),
            "attachments": len([e for e in settled if e["kind"] == "attachment"]),
        }
        if self.counts is not None:
            reached["passages"] = sum(self.counts.get(v, 0) for v in current_versions)
            reached["passages_in_installation"] = sum(self.counts.values())
        planned = {
            "accounts": len(fixture.accounts),
            "hubs": len(fixture.hubs),
            "pages": len([i for i in fixture.items if i.kind == "page"]),
            "attachments": len([i for i in fixture.items if i.kind == "attachment"]),
            "passages": self.volume.sections,
        }
        lines = [
            f"seed = {self.volume.seed}",
            f"completed = {str(completed).lower()}",
            "",
            "[planned]",
            *(f"{key} = {value}" for key, value in planned.items()),
            "",
            "# passages: the state check's count of the passages of the volume's current versions",
            "[reached]",
            *(f"{key} = {value}" for key, value in reached.items()),
            "",
            "# seconds from the start of the first save",
            "[indexing]",
        ]
        names = {"last_save": "seconds_to_save", "indexed": "seconds_to_index", "current": "seconds_to_current"}
        lines += [f"{names[key]} = {round(value, 1)}" for key, value in self.times.items() if key in names]
        lines += [f"{key}_at = {json.dumps(value)}" for key, value in self.wall.items()]
        (self.run_folder / "volume.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def add_commands(commands, *, root: Path, evaluation: Path, commit, run_folder) -> None:
    """The commands `volume` and `handbook` of the harness (run D7); `commit` and `run_folder` are the harness's."""
    from functools import partial

    from evaluation.harness.cli import add_connection
    from evaluation.harness.state_check import DEFAULT_PSQL


    volume = commands.add_parser("volume", help="fill a fresh installation, separate from the fixture's, with the test volume (run D7)",
        description="Fills a fresh installation, separate from the one the fixture is loaded into, with the test "
        "volume of run D7; the 100-page PDF (`handbook`) is then uploaded into one of the volume's hubs.",
    )
    volume.add_argument("--run", help="the run's name, e.g. D7; names the run folder")
    volume.add_argument("--seed", type=int, required=True, help="the seed the volume is generated from")
    volume.add_argument("--dry-run", action="store_true", help="generate the volume, print its sizes and stop")
    add_connection(volume, root)
    volume.add_argument("--mail", default="http://127.0.0.1:8025", help="the mail catcher (default %(default)s)")
    volume.add_argument("--psql", default=DEFAULT_PSQL, help="the command the state check's query is given to")
    volume.add_argument(
        "--admin-email", help="the installation's first system administrator (default: the fixture's)"
    )
    volume.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    volume.add_argument("--runs", default=str(evaluation / "runs"), help="where run folders are made")
    volume.set_defaults(command_function=partial(_volume_command, commit=commit, run_folder=run_folder))

    handbook = commands.add_parser("handbook", help="write the 100-page text PDF of run D7")
    handbook.add_argument("--out", required=True, help="the PDF file to write")
    handbook.set_defaults(command_function=_handbook_command)


def _volume_command(args, *, commit, run_folder) -> int:
    import sys
    import tempfile

    from evaluation.harness.cli import admin_password, wiki_of
    from evaluation.harness.fixture import load_fixture
    from evaluation.harness.loader import LoadRefused
    from evaluation.harness.mail import MailCatcher
    from evaluation.harness.plan import plan

    admin_email = args.admin_email or load_fixture(Path(args.fixture)).first_system_administrator.email
    with tempfile.TemporaryDirectory(prefix="wiki-volume-") as folder:
        volume = generate(args.seed, Sizes(), Path(folder), admin_email=admin_email)
        steps = plan(volume.fixture)
        if args.dry_run:
            fixture = volume.fixture
            print(f"seed {volume.seed}: {len(fixture.accounts)} accounts, {len(fixture.hubs)} hubs, "
                  f"{len([i for i in fixture.items if i.kind == 'page'])} pages, "
                  f"{len([i for i in fixture.items if i.kind == 'attachment'])} attachments, "
                  f"{volume.sections} passages; {len(steps)} steps")
            return 0
        if not args.run:
            print("--run is needed unless --dry-run", file=sys.stderr)
            return 2
        password = admin_password(admin_email)
        started, at_commit = datetime.now(UTC), commit()
        run = run_folder(Path(args.runs), args.run, at_commit, started)
        written = {"run": args.run, "commit": at_commit, "started": f"{started:%Y-%m-%dT%H:%M:%SZ}",
                   "url": args.url, "seed": args.seed}
        (run / "load.toml").write_text(
            "".join(f"{key} = {json.dumps(value)}\n" for key, value in written.items()), encoding="utf-8"
        )
        loader = VolumeLoader(
            volume,
            run_folder=run,
            wiki=wiki_of(args),
            mail=MailCatcher(args.mail),
            admin_password=password,
            psql=args.psql,
        )
        try:
            loader.run(steps)
        except LoadRefused as refused:
            print(f"The load stopped: {refused}", file=sys.stderr)
            return 1
    print(f"Loaded. Outputs: {run}")
    return 0


def _handbook_command(args) -> int:
    from evaluation.harness.handbook import build_handbook

    out = Path(args.out)
    out.write_bytes(build_handbook())
    print(f"Written: {out}")
    return 0
