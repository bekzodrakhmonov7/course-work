"""The loader: carries out the plan (`plan.py`) against a fresh installation through the public API, and stops the
moment a state it needs is not reached.

It writes into the run folder:
  load.log             every step, with the time it started
  passwords.toml       the passwords it generated for the accounts it invited (never committed: runs/.gitignore)
  held_versions.json   every version the content scan held, with its fragments, written before it is approved
  state_check.txt      the state check's query, its raw output and what was wrong
  identifiers.json     the identifiers of the accounts, hubs, items and versions, and what was deleted and archived
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from evaluation.harness.api import Session, Wiki
from evaluation.harness.fixture import Fixture, Item
from evaluation.harness.mail import MailCatcher
from evaluation.harness.plan import Step
from evaluation.harness.state_check import DEFAULT_PSQL, QUERY, LoadedItem, query_passages, state_problems

# Seconds between two looks at how far indexing has come.
POLL_SECONDS = 15


class LoadRefused(RuntimeError):
    """The load stopped: the installation is not fresh, or a state the load needs was not reached."""


def refusal(fixture: Fixture, *, hub_names, emails) -> str | None:
    """Why an installation that holds these hubs and these accounts (or invitations) may not be loaded; None when it
    may. The first system administrator is the one account a fresh installation holds."""
    clashes = sorted({hub.name for hub in fixture.hubs} & set(hub_names))
    first = fixture.first_system_administrator.email.lower()
    held = {email.lower() for email in emails} - {first}
    clashes += sorted(account.email for account in fixture.accounts if account.email.lower() in held)
    if clashes:
        return f"The installation already holds {', '.join(clashes)}: the fixture is loaded once, into a fresh installation"
    return None


class Loader:
    def __init__(
        self,
        fixture: Fixture,
        *,
        run_folder: Path,
        wiki: Wiki | None,
        mail: MailCatcher | None,
        admin_password: str,
        layer: tuple[Item, ...] = (),
        psql: str = DEFAULT_PSQL,
        query: Callable[[str], tuple[str, dict[str, int]]] = query_passages,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = print,
    ) -> None:
        self.fixture = fixture
        self.layer = layer
        self.run_folder = Path(run_folder)
        self.wiki = wiki
        self.mail = mail
        self.admin_password = admin_password
        self.psql = psql
        self.query = query
        self.sleep = sleep
        self.say = say
        self.sessions: dict[str, Session] = {}
        self.user_ids: dict[str, str] = {}
        self.hub_ids: dict[str, str] = {}
        self.answering_models: dict[str, dict] = {}
        # Item id -> {"hub", "kind", "page_id", "attachment_id", "versions": {number: version id}}.
        self.loaded: dict[str, dict] = {}
        # Item id -> the number of its newest version, saved and not yet current.
        self.pending: dict[str, int] = {}
        self.deleted: list[str] = []
        self.archived: list[str] = []

    # The run --------------------------------------------------------------------------------------------------------

    def run(self, steps: list[Step]) -> None:
        try:
            for number, step in enumerate(steps, start=1):
                self._log(f"{number:>4}/{len(steps)} {step}")
                getattr(self, f"_{step.act}")(step)
        except Exception as stopped:
            self._log(f"STOPPED: {stopped}")
            raise
        finally:
            self._write_identifiers(None)

    def _log(self, line: str) -> None:
        line = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {line}"
        self.say(line)
        with (self.run_folder / "load.log").open("a", encoding="utf-8") as log:
            log.write(line + "\n")

    def _item(self, item_id: str) -> Item:
        for item in [*self.fixture.items, *self.layer]:
            if item.id == item_id:
                return item
        raise KeyError(item_id)

    def _hub_admin(self, hub: str) -> Session:
        return self.sessions[self.fixture.hub_administrator(hub).login]

    @property
    def _admin(self) -> Session:
        return self.sessions[self.fixture.first_system_administrator.login]

    # Accounts -------------------------------------------------------------------------------------------------------

    def _sign_in(self, step: Step) -> None:
        account = self.fixture.account(step.subject)
        self.sessions[account.login] = self.wiki.sign_in(account.email, self.admin_password)
        admin = self._admin
        hub_names = [hub["name"] for hub in admin.get("/admin/hubs")]
        emails = [user["email"] for user in admin.get("/users")] + [i["email"] for i in admin.get("/invitations")]
        reason = refusal(self.fixture, hub_names=hub_names, emails=emails)
        if reason:
            raise LoadRefused(reason)

    def _invite(self, step: Step) -> None:
        account = self.fixture.account(step.subject)
        role = "admin" if account.global_role == "system_administrator" else "user"
        self.sessions[step.by].post("/invitations", json={"email": account.email, "role": role})

    def _accept(self, step: Step) -> None:
        account = self.fixture.account(step.subject)
        token = self.mail.invitation_token(account.email)
        password = secrets.token_urlsafe(24)
        # Kept before it is used, so that an account whose acceptance went through is never without its password.
        with (self.run_folder / "passwords.toml").open("a", encoding="utf-8") as passwords:
            passwords.write(f'[{json.dumps(account.login)}]\nemail = {json.dumps(account.email)}\n'
                            f'password = {json.dumps(password)}\n\n')
        self.sessions[account.login] = self.wiki.accept_invitation(
            token, account.display_name, password, email=account.email
        )

    def _user_id(self, email: str) -> str:
        if email.lower() not in self.user_ids:
            self.user_ids.update({user["email"].lower(): user["id"] for user in self._admin.get("/users")})
        return self.user_ids[email.lower()]

    # Hubs -----------------------------------------------------------------------------------------------------------

    def _create_hub(self, step: Step) -> None:
        hub = self.fixture.hub(step.subject)
        created = self.sessions[step.by].post(
            "/hubs",
            json={
                "name": hub.name,
                "description": hub.description,
                "hub_administrator_id": self._user_id(self.fixture.account(step.detail).email),
                "policy": hub.policy,
            },
        )
        self.hub_ids[hub.id] = created["id"]

    def _add_member(self, step: Step) -> None:
        login, role = step.detail.split(":")
        self.sessions[step.by].post(
            f"/hubs/{self.hub_ids[step.subject]}/members",
            json={"email": self.fixture.account(login).email, "role": role},
        )

    def _set_answering_model(self, step: Step) -> None:
        if step.detail != "default":
            raise LoadRefused(f"{step.subject}: the loader sets only the local default answering model")
        models = self.sessions[step.by].patch(
            f"/hubs/{self.hub_ids[step.subject]}/models", json={"answering_model": "installation_default"}
        )
        chosen = models["answering_model"]
        where = {(m["provider"], m["name"]): m["location"] for m in models["models"]}
        location = where.get((chosen["provider"], chosen["name"]))
        if not chosen["installation_default"] or location != "on_premises":
            raise LoadRefused(f"{step.subject}: the answering model is {chosen}, not the local default")
        self.answering_models[step.subject] = chosen

    # Items ----------------------------------------------------------------------------------------------------------

    def record_save(self, item: Item, number: int, answer: dict) -> None:
        """What a save or an upload answered: the item's identifiers and the identifier of the version it wrote."""
        entry = self.loaded.setdefault(item.id, {"hub": item.hub, "kind": item.kind, "versions": {}})
        if item.kind == "page":
            entry["page_id"] = answer["id"]
        else:
            entry["attachment_id"] = answer["id"]
            entry["page_id"] = answer.get("page_id") or self.loaded[item.page]["page_id"]
        entry["versions"][number] = answer["index_status"]["version_id"]
        self.pending[item.id] = number

    def _check_before_saving(self, item: Item, number: int) -> None:
        """Each later version is saved only once the version before it is current (B1, Section 6, step 6)."""
        current = self._current_number(item)
        if current != number - 1:
            raise LoadRefused(f"{item.id}: v{number - 1} is not current (v{current} is), so v{number} is not saved")

    def _current_number(self, item: Item) -> int | None:
        entry, hub = self.loaded[item.id], self.hub_ids[item.hub]
        reader = self._hub_admin(item.hub)
        if item.kind == "page":
            return reader.get(f"/hubs/{hub}/pages/{entry['page_id']}")["current_version_number"]
        attachments = reader.get(f"/hubs/{hub}/pages/{entry['page_id']}/attachments")
        return next(a["current_version_number"] for a in attachments if a["id"] == entry["attachment_id"])

    def _save_page(self, step: Step) -> None:
        item = self._item(step.subject)
        content = item.versions[step.version - 1].file.read_text(encoding="utf-8")
        hub = self.hub_ids[item.hub]
        author = self.sessions[step.by]
        if step.version == 1:
            answer = author.post(f"/hubs/{hub}/pages", json={"title": item.title, "content": content})
        else:
            self._check_before_saving(item, step.version)
            answer = author.patch(f"/hubs/{hub}/pages/{self.loaded[item.id]['page_id']}", json={"content": content})
        self.record_save(item, step.version, answer)

    def _upload(self, step: Step) -> None:
        item = self._item(step.subject)
        if step.version > 1:
            self._check_before_saving(item, step.version)
        page_id = self.loaded[item.page]["page_id"]
        data = item.versions[step.version - 1].file.read_bytes()
        answer = self.sessions[step.by].post(
            f"/hubs/{self.hub_ids[item.hub]}/pages/{page_id}/attachments", files={"file": (item.file_name, data)}
        )
        self.record_save(item, step.version, answer)

    # Waiting for indexing and the held versions ---------------------------------------------------------------------

    def _statuses(self) -> dict[str, tuple[str, dict | None]]:
        """Each pending item's newest version: ("current" | "held" | "failed" | "waiting", its needs-attention entry)."""
        statuses = {}
        for hub in sorted({self.loaded[item_id]["hub"] for item_id in self.pending}):
            reader, hub_id = self._hub_admin(hub), self.hub_ids[hub]
            current = {page["id"]: page["current_version_number"] for page in reader.get(f"/hubs/{hub_id}/pages")}
            attention = {entry["version_id"]: entry for entry in reader.get(f"/hubs/{hub_id}/needs-attention")}
            pages_with_attachments = {
                self.loaded[i]["page_id"]
                for i in self.pending
                if self.loaded[i]["hub"] == hub and self.loaded[i]["kind"] == "attachment"
            }
            for page_id in sorted(pages_with_attachments):
                for attachment in reader.get(f"/hubs/{hub_id}/pages/{page_id}/attachments"):
                    current[attachment["id"]] = attachment["current_version_number"]
            for item_id, number in self.pending.items():
                entry = self.loaded[item_id]
                if entry["hub"] != hub:
                    continue
                version_id = entry["versions"][number]
                own_id = entry["page_id"] if entry["kind"] == "page" else entry["attachment_id"]
                if version_id in attention:
                    statuses[item_id] = (attention[version_id]["state"], attention[version_id])
                elif current.get(own_id) == number:
                    statuses[item_id] = ("current", None)
                else:
                    statuses[item_id] = ("waiting", None)
        return statuses

    def wait(self, phase: str) -> dict[str, tuple[str, dict | None]]:
        """Until every version saved since the last wait is current or held (B1, Section 6, step 4). A failed version
        stops the load."""
        hubs = {self.hub_ids[self.loaded[item_id]["hub"]] for item_id in self.pending}
        while True:
            overview = self._admin.get("/admin/indexing")
            waiting = sum(hub["waiting"] for hub in overview["hubs"] if hub["id"] in hubs)
            if not waiting:
                statuses = self._statuses()
                failed = {i: entry for i, (state, entry) in statuses.items() if state == "failed"}
                if failed:
                    raise LoadRefused(
                        "Indexing failed: " + "; ".join(f"{i} ({entry.get('reason')})" for i, entry in failed.items())
                    )
                left = [i for i, (state, _) in statuses.items() if state == "waiting"]
                if not left:
                    held = sorted(i for i, (state, _) in statuses.items() if state == "held")
                    self._log(f"     {phase}: {len(statuses) - len(held)} current, {len(held)} held")
                    return statuses
                self._log(f"     {phase}: {len(left)} not yet current")
            else:
                self._log(f"     {phase}: {waiting} version(s) waiting for indexing")
            self.sleep(POLL_SECONDS)

    def _wait(self, step: Step) -> None:
        self.wait(step.subject)

    def approve_held(self, phase: str) -> None:
        """The held versions are listed with their fragments in the run folder, then approved by their hub's hub
        administrator (B1, Section 6, step 5), until every version of the phase is current."""
        path = self.run_folder / "held_versions.json"
        listed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        while True:
            held = {i: entry for i, (state, entry) in self._statuses().items() if state == "held"}
            if not held:
                break
            listed += [
                {
                    "phase": phase,
                    "item": item_id,
                    "hub": self.loaded[item_id]["hub"],
                    "kind": self.loaded[item_id]["kind"],
                    "version": entry["version_number"],
                    "version_id": entry["version_id"],
                    "saved_by": (entry.get("saved_by") or {}).get("email"),
                    "saved_at": entry.get("saved_at"),
                    "fragments": entry["fragments"],
                }
                for item_id, entry in sorted(held.items())
            ]
            path.write_text(json.dumps(listed, indent=2, ensure_ascii=False), encoding="utf-8")
            for item_id, entry in sorted(held.items()):
                hub = self.loaded[item_id]["hub"]
                self._hub_admin(hub).post(f"/hubs/{self.hub_ids[hub]}/needs-attention/{entry['version_id']}/approve")
            self.wait(phase)
        if not path.exists():
            path.write_text("[]", encoding="utf-8")
        self.pending.clear()

    def _approve_held(self, step: Step) -> None:
        self.approve_held(step.subject)

    # After loading --------------------------------------------------------------------------------------------------

    def _delete_page(self, step: Step) -> None:
        item = self._item(step.subject)
        self.sessions[step.by].delete(f"/hubs/{self.hub_ids[item.hub]}/pages/{self.loaded[item.id]['page_id']}")
        self.deleted.append(item.id)

    def _archive_hub(self, step: Step) -> None:
        self.sessions[step.by].post(f"/admin/hubs/{self.hub_ids[step.subject]}/archive")
        self.archived.append(step.subject)

    def _state_check(self, step: Step) -> None:
        output, counts = self.query(self.psql)
        items = [
            LoadedItem(
                item_id,
                entry["versions"],
                note="deleted page" if item_id in self.deleted else "archived hub" if entry["hub"] in self.archived else "",
            )
            for item_id, entry in self.loaded.items()
        ]
        problems = state_problems(items, counts)
        with (self.run_folder / "state_check.txt").open("a", encoding="utf-8") as kept:
            kept.write(f"# {step.subject}, {datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}\n# {QUERY}\n{output}")
            kept.write(f"# problems: {len(problems)}\n" + "".join(f"#   {p}\n" for p in problems) + "\n")
        if problems:
            raise LoadRefused(f"The state check of the {step.subject} failed: " + "; ".join(problems))
        self._log(f"     state check of the {step.subject}: {len(items)} items, 0 problems")

    def _write_identifiers(self, step: Step | None) -> None:
        identifiers = {
            "accounts": {
                account.login: self.user_ids.get(account.email.lower()) for account in self.fixture.accounts
            },
            "hubs": self.hub_ids,
            "answering_models_during_load": self.answering_models,
            "items": self.loaded,
            "deleted_pages": self.deleted,
            "archived_hubs": self.archived,
        }
        (self.run_folder / "identifiers.json").write_text(json.dumps(identifiers, indent=2), encoding="utf-8")
