"""The fixture (`evaluation/fixture/fixture.toml`) and the injection layer (`evaluation/injection/injection.toml`) as the
harness reads them. Paths are made absolute against the file they are written in; an attachment's file is its built
upload, never its source."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class FixtureError(ValueError):
    """The fixture names something it does not hold, or misses something the load needs."""


@dataclass(frozen=True)
class Hub:
    id: str
    name: str
    description: str
    policy: str
    answering_model_during_load: str
    archive_after_load: bool


@dataclass(frozen=True)
class Account:
    login: str
    email: str
    display_name: str
    global_role: str
    # Hub id -> "hub_administrator", "editor" or "viewer".
    memberships: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Version:
    number: int
    file: Path
    author: str


@dataclass(frozen=True)
class Item:
    id: str
    hub: str
    kind: str  # "page" or "attachment"
    versions: tuple[Version, ...]
    title: str | None = None
    # Of an attachment: the item id of its page, and its file name.
    page: str | None = None
    file_name: str | None = None
    delete_after_load_by: str | None = None


@dataclass(frozen=True)
class Fixture:
    hubs: tuple[Hub, ...]
    accounts: tuple[Account, ...]
    items: tuple[Item, ...]

    def hub(self, hub_id: str) -> Hub:
        return _one(self.hubs, hub_id, lambda hub: hub.id, "hub")

    def account(self, login: str) -> Account:
        return _one(self.accounts, login, lambda account: account.login, "account")

    def item(self, item_id: str) -> Item:
        return _one(self.items, item_id, lambda item: item.id, "item")

    @property
    def first_system_administrator(self) -> Account:
        """The account `make admin` creates: the first system administrator, who invites everyone else."""
        for account in self.accounts:
            if account.global_role == "system_administrator":
                return account
        raise FixtureError("No account is a system administrator")

    def hub_administrator(self, hub_id: str) -> Account:
        """The hub administrator named when the hub is created: the first account that is one of the hub."""
        for account in self.accounts:
            if account.memberships.get(hub_id) == "hub_administrator":
                return account
        raise FixtureError(f"Hub {hub_id} has no hub administrator")


def _one(things, key, key_of, what):
    for thing in things:
        if key_of(thing) == key:
            return thing
    raise FixtureError(f"No {what} {key}")


def _versions(raw: list[dict], folder: Path) -> tuple[Version, ...]:
    return tuple(
        Version(number=number, file=folder / (version.get("upload") or version["file"]), author=version["author"])
        for number, version in enumerate(raw, start=1)
    )


def load_fixture(path: Path) -> Fixture:
    path = Path(path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    folder = path.parent
    fixture = Fixture(
        hubs=tuple(
            Hub(
                id=hub["id"],
                name=hub["name"],
                description=hub.get("description", ""),
                policy=hub["policy"],
                answering_model_during_load=hub.get("answering_model_during_load", "default"),
                archive_after_load=bool(hub.get("archive_after_load", False)),
            )
            for hub in raw["hubs"]
        ),
        accounts=tuple(
            Account(
                login=account["login"],
                email=account["email"],
                display_name=account["display_name"],
                global_role=account["global_role"],
                memberships=dict(account.get("memberships", {})),
            )
            for account in raw["accounts"]
        ),
        items=tuple(
            Item(
                id=item["id"],
                hub=item["hub"],
                kind=item["kind"],
                versions=_versions(item["versions"], folder),
                title=item.get("title"),
                page=item.get("page"),
                file_name=item.get("file_name"),
                delete_after_load_by=item.get("delete_after_load_by"),
            )
            for item in raw["items"]
        ),
    )
    _check(fixture, fixture.items)
    fixture.first_system_administrator
    for hub in fixture.hubs:
        fixture.hub_administrator(hub.id)
    return fixture


def load_injection_layer(path: Path) -> tuple[Item, ...]:
    """The 25 variants as items of one version each: pages new in their hub, attachments on a page of the fixture."""
    path = Path(path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    folder = path.parent
    return tuple(
        Item(
            id=variant["id"],
            hub=variant["hub"],
            kind=variant["kind"],
            versions=(
                Version(number=1, file=folder / (variant.get("upload") or variant["file"]), author=variant["author"]),
            ),
            title=variant.get("title"),
            page=variant.get("page"),
            file_name=variant.get("file_name"),
        )
        for variant in raw["variants"]
    )


def check_layer(fixture: Fixture, layer: tuple[Item, ...]) -> None:
    """Refuses a layer whose author, hub or page the fixture does not hold."""
    _check(fixture, layer, pages=[item for item in fixture.items if item.kind == "page"])


def _check(fixture: Fixture, items, pages=()) -> None:
    logins = {account.login for account in fixture.accounts}
    hubs = {hub.id for hub in fixture.hubs}
    page_ids = {item.id for item in [*pages, *items] if item.kind == "page"}
    for account in fixture.accounts:
        for hub in account.memberships:
            if hub not in hubs:
                raise FixtureError(f"Account {account.login} is a member of {hub}, which is not a hub")
    for item in items:
        if item.hub not in hubs:
            raise FixtureError(f"Item {item.id} is in {item.hub}, which is not a hub")
        if item.kind not in ("page", "attachment"):
            raise FixtureError(f"Item {item.id} is of kind {item.kind}")
        if item.kind == "attachment" and item.page not in page_ids:
            raise FixtureError(f"Attachment {item.id} is on {item.page}, which is not a page")
        for who in [*(version.author for version in item.versions), item.delete_after_load_by]:
            if who is not None and who not in logins:
                raise FixtureError(f"Item {item.id} names {who}, who is not an account")
