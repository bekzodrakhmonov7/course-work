"""Every route under a hub asks hub access: a signed-in user who is not a member is refused by each.

The routes are taken from the application itself, so a route added later is walked too.
It guards what the module of hub access cannot: a route that forgot to ask (ADR 0015).
"""

import enum
import uuid
from uuid import UUID

import pytest
from fastapi import params
from fastapi.routing import APIRoute
from pydantic import BaseModel

from course_work.schemas import HubMembershipAssign
from course_work.security import create_access_token
from tests.api import add_system_administrator, add_user, signed_in
from tests.hubs import create_hub

# Bodies the plain filling below cannot make valid: a rule across fields.
_BODIES: dict[type[BaseModel], dict] = {
    HubMembershipAssign: {"email": "someone@example.com", "role": "viewer"},
}


def _a_value_of(annotation) -> object:
    """A valid value of a path parameter or a required field."""
    if annotation is UUID:
        return str(uuid.uuid4())
    if annotation is int:
        return 1
    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        return next(iter(annotation)).value
    return "x"


def _a_body_of(model: type[BaseModel]) -> dict:
    """A valid body: the required fields filled, the rest left out."""
    if model in _BODIES:
        return _BODIES[model]
    return {name: _a_value_of(field.annotation) for name, field in model.model_fields.items() if field.is_required()}


def _a_request_to(route: APIRoute, hub_id: str) -> dict:
    """What to send `route` so that nothing but hub access can refuse it: a valid body, any ids."""
    path = {field.name: _a_value_of(field.field_info.annotation) for field in route.dependant.path_params}
    request = {"url": route.path.format(**{**path, "hub_id": hub_id})}
    query = {field.alias: _a_value_of(field.field_info.annotation) for field in route.dependant.query_params if field.field_info.is_required()}
    if query:
        request["params"] = query
    for field in route.dependant.body_params:
        if isinstance(field.field_info, params.File):
            request.setdefault("files", {})[field.alias] = ("notes.txt", b"notes", "text/plain")
        else:
            request["json"] = _a_body_of(field.field_info.annotation)
    return request


def _routes_under_a_hub(app) -> list[tuple[str, APIRoute]]:
    return [
        (method, route)
        for route in app.routes
        if isinstance(route, APIRoute) and route.path.startswith("/hubs/{hub_id}")
        for method in sorted(route.methods)
    ]


# Whatever the global role, a non-member gets nothing inside a hub (ADR 0008).
@pytest.mark.parametrize("add_outsider", [add_user, add_system_administrator])
async def test_every_route_under_a_hub_refuses_a_signed_in_user_who_is_not_a_member(client, add_outsider):
    system_administrator = await add_system_administrator(client, "creator@example.com")
    hub = await create_hub(client, create_access_token(UUID(system_administrator["id"])))
    outsider = signed_in(await add_outsider(client, "outsider@example.com"))
    walked = _routes_under_a_hub(client.app)
    assert len(walked) >= 20, "the routes under a hub were not found"

    answers = {}
    for method, route in walked:
        response = await client.request(method, headers=outsider, **_a_request_to(route, hub["id"]))
        answers[f"{method} {route.path}"] = (response.status_code, response.json().get("detail"))
    # Starting a chat session names its hub in the body, not the path.
    response = await client.post("/chat/sessions", headers=outsider, json={"hub_id": hub["id"]})
    answers["POST /chat/sessions"] = (response.status_code, response.json().get("detail"))

    assert {route: answer for route, answer in answers.items() if answer[0] != 403} == {}
    assert {detail for _, detail in answers.values()} == {"Hub access required"}
