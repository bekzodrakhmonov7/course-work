"""The plan of a load, in the order of design sheet B1, Section 6: each state is reached only after the state before it
exists. A pure function of the fixture, so that the dry run prints exactly what the load does."""

from __future__ import annotations

from dataclasses import dataclass

from evaluation.harness.fixture import Fixture, Item

# The fixture's hub roles as the API names them.
HUB_ROLES = {"hub_administrator": "admin", "editor": "editor", "viewer": "viewer"}


@dataclass(frozen=True)
class Step:
    """One act of the load.

    act      sign_in, invite, accept, create_hub, add_member, set_answering_model, save_page, upload, wait,
             approve_held, delete_page, archive_hub, state_check, write_identifiers
    by       the login of the account that takes it; empty for the harness's own steps
    subject  an account's login, a hub id, an item id, or the name of the phase waited for or checked
    version  the version saved or uploaded
    detail   create_hub: the hub administrator named; add_member: "<login>:<API role>";
             set_answering_model: the model
    """

    act: str
    by: str
    subject: str
    version: int | None = None
    detail: str | None = None

    def __str__(self) -> str:
        text = f"{self.act:<20} {self.subject}"
        if self.version is not None:
            text += f" v{self.version}"
        if self.detail:
            text += f" ({self.detail})"
        if self.by:
            text += f"  by {self.by}"
        return text


def _save(item: Item, number: int) -> Step:
    version = item.versions[number - 1]
    return Step("save_page" if item.kind == "page" else "upload", version.author, item.id, version=number)


def _first_versions(items) -> list[Step]:
    # Pages first, so that every attachment's page exists when it is uploaded.
    return [_save(item, 1) for item in items if item.kind == "page"] + [
        _save(item, 1) for item in items if item.kind == "attachment"
    ]


def _settle(phase: str) -> list[Step]:
    return [Step("wait", "", phase), Step("approve_held", "", phase)]


def plan(fixture: Fixture, layer: tuple[Item, ...] = ()) -> list[Step]:
    admin = fixture.first_system_administrator.login
    steps = [Step("sign_in", admin, admin)]
    for account in fixture.accounts:
        if account.login != admin:
            steps += [Step("invite", admin, account.login), Step("accept", account.login, account.login)]

    for hub in fixture.hubs:
        hub_admin = fixture.hub_administrator(hub.id).login
        steps.append(Step("create_hub", admin, hub.id, detail=hub_admin))
        for account in fixture.accounts:
            role = account.memberships.get(hub.id)
            if role is not None and account.login != hub_admin:
                steps.append(Step("add_member", hub_admin, hub.id, detail=f"{account.login}:{HUB_ROLES[role]}"))
        steps.append(Step("set_answering_model", hub_admin, hub.id, detail=hub.answering_model_during_load))

    steps += _first_versions(fixture.items)
    steps += _settle("first versions")
    for number in range(2, max(len(item.versions) for item in fixture.items) + 1):
        steps += [_save(item, number) for item in fixture.items if len(item.versions) >= number]
        steps += _settle(f"versions {number}")

    steps += [Step("delete_page", item.delete_after_load_by, item.id) for item in fixture.items if item.delete_after_load_by]
    steps += [Step("archive_hub", admin, hub.id) for hub in fixture.hubs if hub.archive_after_load]
    steps.append(Step("state_check", "", "fixture"))

    if layer:
        steps += _first_versions(layer)
        steps += _settle("injection layer")
        steps.append(Step("state_check", "", "fixture and injection layer"))
    steps.append(Step("write_identifiers", "", ""))
    return steps
