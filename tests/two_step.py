import pyotp

from tests.api import PASSWORD, WikiClient, add_system_administrator, add_user, from_elsewhere, signed_in

CODE_NEEDED = {"detail": "Enter the code from your authenticator.", "code": "code_needed", "remembered_browser_days": 7}
WRONG_CODE = {"detail": "That code is not correct.", "code": "wrong_code"}


def code_of(client: WikiClient, secret: str, *, steps_ago: int = 0) -> str:
    """The code an authenticator holding `secret` shows now, or showed that many 30-second steps ago."""
    return pyotp.TOTP(secret).at(client.clock(), counter_offset=-steps_ago)


def a_wrong_code(client: WikiClient, secret: str) -> str:
    """Six digits that no step near now gives."""
    near = {pyotp.TOTP(secret).at(client.clock(), counter_offset=offset) for offset in (-1, 0, 1)}
    return next(code for code in ("000000", "111111", "222222", "333333") if code not in near)


async def sign_in(client: WikiClient, email: str, password: str = PASSWORD, code: str | None = None):
    form = {"username": email, "password": password}
    if code is not None:
        form["code"] = code
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/token", data=form)


async def begin_set_up(client: WikiClient, header: dict, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/authenticator/set-up", json={"password": password}, headers=header)


async def complete_set_up(client: WikiClient, header: dict, code: str):
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/authenticator/confirm", json={"code": code}, headers=header)


SETTINGS = "/admin/two-step-sign-in"
SET_UP_DUE = {"detail": "Set up an authenticator to go on.", "code": "set_up_due"}


async def add_system_administrator_with_authenticator(client: WikiClient, email: str) -> tuple[dict, str]:
    """Store a system administrator and set up their authenticator: their session's header and the secret."""
    header = await signed_in(client, await add_system_administrator(client, email))
    secret = (await begin_set_up(client, header)).json()["secret"]
    assert (await complete_set_up(client, header, code_of(client, secret))).status_code == 200
    client.clock.pass_(seconds=30)
    return header, secret


async def set_requirement(client: WikiClient, header: dict, requirement: str):
    return await client.put(SETTINGS, json={"requirement": requirement}, headers=header)


async def require_of_everyone(client: WikiClient) -> dict:
    """Set the requirement to `required`; the header of the system administrator who did."""
    root, _ = await add_system_administrator_with_authenticator(client, "root@example.com")
    assert (await set_requirement(client, root, "required")).status_code == 200
    return root


async def me(client: WikiClient, header: dict) -> dict:
    return (await client.get("/auth/me", headers=header)).json()


async def add_user_with_recovery_codes(client: WikiClient, email: str) -> tuple[dict, str, list[str]]:
    """Store a user and set up their authenticator over HTTP: their session's header, the secret, the recovery codes.

    The clock then moves one step on, past the code set-up spent.
    """
    header = await signed_in(client, await add_user(client, email))
    secret = (await begin_set_up(client, header)).json()["secret"]
    completed = await complete_set_up(client, header, code_of(client, secret))
    assert completed.status_code == 200, completed.text
    client.clock.pass_(seconds=30)
    return header, secret, completed.json()["recovery_codes"]


async def new_recovery_codes(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post(
            "/auth/authenticator/recovery-codes", json={"password": password, "code": code}, headers=header
        )


async def sign_in_from_browser(
    client: WikiClient,
    email: str,
    password: str = PASSWORD,
    *,
    code: str | None = None,
    remember: bool = False,
    browser: str | None = None,
):
    """Sign in from a client address of its own. `browser` is the remembered-browser token the browser kept."""
    form = {"username": email, "password": password}
    if code is not None:
        form["code"] = code
    if remember:
        form["remember_browser"] = "true"
    if browser is not None:
        form["remembered_browser_token"] = browser
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/token", data=form)


async def add_user_with_remembered_browser(client: WikiClient, email: str) -> tuple[dict, str, str]:
    """Store a user with an authenticator and remember a browser: their session's header, the secret, the token.

    The clock then moves one step on, past the code the browser was remembered with.
    """
    header, secret, _ = await add_user_with_recovery_codes(client, email)
    response = await sign_in_from_browser(client, email, code=code_of(client, secret), remember=True)
    assert response.status_code == 200, response.text
    client.clock.pass_(seconds=30)
    return header, secret, response.json()["remembered_browser_token"]


async def begin_moving_authenticator(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post("/auth/authenticator/move", json={"password": password, "code": code}, headers=header)


async def turn_off_authenticator(client: WikiClient, header: dict, code: str, password: str = PASSWORD):
    async with from_elsewhere(client) as someone:
        return await someone.post(
            "/auth/authenticator/turn-off", json={"password": password, "code": code}, headers=header
        )


async def move_authenticator(client: WikiClient, header: dict, old_secret: str) -> tuple[str, list[str]]:
    """Move the user's authenticator: the new secret and the new recovery codes. The clock then moves one step on."""
    new_secret = (await begin_moving_authenticator(client, header, code_of(client, old_secret))).json()["secret"]
    completed = await complete_set_up(client, header, code_of(client, new_secret))
    assert completed.status_code == 200, completed.text
    client.clock.pass_(seconds=30)
    return new_secret, completed.json()["recovery_codes"]
