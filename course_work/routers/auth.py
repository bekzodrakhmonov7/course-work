from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import (
    SignedIn,
    get_current_user,
    get_db,
    get_lockouts,
    get_password_resets,
    get_sessions,
    get_signed_in,
    get_two_step_sign_in,
)
from course_work.models import User
from course_work.password_rule import PASSWORD_RULE, check_password
from course_work.rate_limit import limiter
from course_work.schemas import (
    AuthenticatorCode,
    AuthenticatorSetUp,
    AuthenticatorSetUpBegin,
    AuthenticatorSetUpCompleted,
    Me,
    PasswordAndCode,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordRulePublic,
    RecoveryCodes,
    SignInAnswer,
    UnlockLinkRequest,
    UnlockLinkUse,
    UserPublic,
)
from course_work.security import hash_password, verify_password
from course_work import security_events
from course_work.security_events import EventType, ObjectType, SignInFailure
from course_work.services.lockouts import Lockouts
from course_work.services.pages import restorable_days
from course_work.services.password_resets import PasswordResets
from course_work.services.sessions import (
    COOKIE_NAME,
    Sessions,
    clear_session_cookie,
    end_sessions_of,
    set_session_cookie,
)
from course_work.services.two_step_sign_in import SetUpBegun, TwoStepSignIn, WrongCode, forget_remembered_browsers

router = APIRouter(prefix="/auth", tags=["auth"])

# A well-formed hash that no password matches.
_NOBODYS_PASSWORD_HASH = "$argon2id$v=19$m=65536,t=3,p=4$" + "a" * 22 + "$" + "b" * 43


class WrongCurrentPassword(Exception):
    """The password given as the current one, to change it, is not the signed-in user's."""

    def __init__(self) -> None:
        super().__init__("The current password is not correct")


class WrongCodeAtSignIn(WrongCode):
    """A wrong code at sign-in: answered as a failed sign-in, where inside a session it must not look like the session ended."""


@router.post("/token", response_model=SignInAnswer)
@limiter.limit("5/minute")
async def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    code: str | None = Form(None),
    remember_browser: bool = Form(False),
    remembered_browser_token: str | None = Form(None),
    session: AsyncSession = Depends(get_db),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
    sessions: Sessions = Depends(get_sessions),
) -> SignInAnswer:
    """Five failed sign-ins in a row close sign-in for the address typed, whoever's it is (ADR-0009).

    A user who has an authenticator sends a code from it with the address and
    the password (ADR-0010). The password is judged first: only who typed the
    right one learns that a code is asked. Being asked for a code is neither a
    failed sign-in nor a successful one; a wrong code is a failed sign-in.
    A recovery code is taken in place of the code, once, and the answer then
    says how many are left.

    A remembered browser sends its token and is not asked for a code; the
    password is asked always (ADR-0011). A browser is remembered when the
    sign-in asks for it and the code is from the authenticator: the answer
    then carries the token for the browser to keep. The answer that asks for
    a code says for how many days a browser is remembered. While a system
    administrator has remembering switched off, no token is accepted and none
    is given.

    While two-step sign-in is required, the session of a user who has no
    authenticator is a set-up session: good for setting one up and nothing else.

    The session comes in a cookie scripts cannot read (docs/adr/0020). A
    session the browser carried in ends: whoever planted a token in the
    browser does not share the session opened now.
    """
    email = form_data.username
    if await lockouts.is_locked_out(email=email):
        # Refused before the user or the password is looked at; a check still
        # runs, so the answer takes about as long as any other.
        verify_password(form_data.password, _NOBODYS_PASSWORD_HASH)
        await lockouts.record_refused_sign_in(email=email)
        raise await lockouts.locked_out()

    user = await session.scalar(select(User).where(User.email == email.lower()))
    # Timing-safe: an unknown address costs a password check too, so the time
    # the answer takes does not say whether the address has a user.
    password_is_right = verify_password(
        form_data.password, user.password_hash if user else _NOBODYS_PASSWORD_HASH
    )
    if user is None or not password_is_right:
        reason = SignInFailure.no_account if user is None else SignInFailure.wrong_password
        await lockouts.record_failed_sign_in(email=email, user=user, reason=reason)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if not user.is_active:
        # Counted, so that a deactivated user's address locks out like any other.
        await lockouts.record_failed_sign_in(email=email, user=user, reason=SignInFailure.deactivated)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is disabled")
    recovery_codes_left = new_browser_token = None
    remembered = bool(
        remembered_browser_token
        and await two_step_sign_in.is_remembered_browser(user, token=remembered_browser_token)
    )
    if not remembered:
        try:
            recovery_codes_left = await two_step_sign_in.check_at_sign_in(user, code=code)
        except WrongCode:
            await lockouts.record_failed_sign_in(email=email, user=user, reason=SignInFailure.wrong_code)
            raise WrongCodeAtSignIn() from None
        # Only after a code from the authenticator: a recovery code remembers nothing.
        if remember_browser and user.has_authenticator and recovery_codes_left is None:
            new_browser_token = await two_step_sign_in.remember_browser(user)
    for_set_up_only = await two_step_sign_in.set_up_is_due(user)
    await lockouts.record_successful_sign_in(
        user=user, recovery_code=recovery_codes_left is not None, remembered_browser=remembered
    )
    await open_session(request, response, session, sessions, user, for_set_up_only=for_set_up_only)
    return SignInAnswer(
        set_up_due=for_set_up_only,
        recovery_codes_left=recovery_codes_left,
        remembered_browser_token=new_browser_token,
    )


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(
    request: Request, session: AsyncSession = Depends(get_db), sessions: Sessions = Depends(get_sessions)
) -> Response:
    """Ends the session the browser carries, if any, and drops its cookie. Answered the same whether there was one."""
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await sessions.end(token)
        await session.commit()
    clear_session_cookie(response)
    return response


async def open_session(
    request: Request,
    response: Response,
    session: AsyncSession,
    sessions: Sessions,
    user: User,
    *,
    for_set_up_only: bool = False,
) -> None:
    """Open a session of the user in this browser, in place of the one it carried if any, and commit it."""
    carried = request.cookies.get(COOKIE_NAME)
    if carried:
        await sessions.end(carried)
    token = await sessions.start(user, for_set_up_only=for_set_up_only)
    await session.commit()
    set_session_cookie(response, token, await sessions.lifetime())



@router.post("/unlock-link", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def request_unlock_link(
    request: Request,
    payload: UnlockLinkRequest,
    lockouts: Lockouts = Depends(get_lockouts),
) -> Response:
    """Emails an unlock link if the address is locked out and an active user's. The answer is always the same."""
    await lockouts.request_unlock_link(email=payload.email)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/unlock", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def use_unlock_link(
    request: Request,
    payload: UnlockLinkUse,
    lockouts: Lockouts = Depends(get_lockouts),
) -> Response:
    """Open to whoever holds the token of the link. Ends the lockout and gives no session."""
    await lockouts.use_unlock_link(token=payload.token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/password-rule", response_model=PasswordRulePublic)
async def read_password_rule(session: AsyncSession = Depends(get_db)) -> PasswordRulePublic:
    """The shortest and the longest password that may be set, in force now. Open to anyone: the forms that set a
    password, an invitation's and a reset link's among them, show it before a session exists."""
    return PasswordRulePublic(**await PASSWORD_RULE.get(session))


@router.get("/me", response_model=Me)
async def read_me(
    signed_in: SignedIn = Depends(get_signed_in),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
    session: AsyncSession = Depends(get_db),
) -> Me:
    """Who am I. A set-up session is answered too, and told that set-up is due.

    Also the period of restoring, so that the confirmation of deleting can say until when the page can be restored.
    """
    return Me(
        **UserPublic.model_validate(signed_in.user).model_dump(),
        set_up_due=signed_in.for_set_up_only,
        two_step_sign_in_required=await two_step_sign_in.is_required(),
        restorable_days=await restorable_days(session),
    )


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def change_own_password(
    request: Request,
    payload: PasswordChange,
    sessions: Sessions = Depends(get_sessions),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    password_resets: PasswordResets = Depends(get_password_resets),
    lockouts: Lockouts = Depends(get_lockouts),
) -> Response:
    """Sets the signed-in user's password. Every session of the user ends, in every browser; this browser is
    given a new one, so whoever changed the password stays signed in here.

    A reset link the user was emailed stops working: whoever holds it can no
    longer undo the change. The user's remembered browsers are forgotten.

    A wrong current password counts as a failed sign-in for the user's address,
    so that whoever holds an open session cannot guess the password here.
    While the address is locked out the change is refused as sign-in is.
    """
    async with _proving(current_user, lockouts):
        if not verify_password(payload.current_password, current_user.password_hash):
            raise WrongCurrentPassword()
    check_password(
        payload.new_password,
        email=current_user.email,
        name=current_user.full_name,
        **await PASSWORD_RULE.get(session),
    )

    current_user.password_hash = hash_password(payload.new_password)
    await password_resets.void_link_of(current_user)
    await forget_remembered_browsers(session, current_user)
    # The count of failed sign-ins goes with it, as on a successful sign-in.
    await lockouts.end_lockout_of(current_user)
    await security_events.record(
        session, EventType.password_changed, actor=current_user, target=(ObjectType.user, current_user.id)
    )
    await end_sessions_of(session, current_user)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session_cookie(response, await sessions.start(current_user), await sessions.lifetime())
    await session.commit()
    return response


@router.post("/authenticator/set-up", response_model=AuthenticatorSetUp)
@limiter.limit("5/minute")
async def begin_authenticator_set_up(
    request: Request,
    payload: AuthenticatorSetUpBegin,
    signed_in: SignedIn = Depends(get_signed_in),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> SetUpBegun:
    """Begins setting up the signed-in user's authenticator. Sign-in stays as it is until a first code is confirmed.

    The password is asked so that whoever sits at an open session cannot tie
    their own device to the account. A wrong one counts as a failed sign-in,
    and during a lockout set-up is refused, as changing the password is.
    A set-up session is not asked: it was opened with the password a moment ago.
    """
    current_user = signed_in.user
    async with _proving(current_user, lockouts):
        if not signed_in.for_set_up_only and not verify_password(payload.password or "", current_user.password_hash):
            raise WrongCurrentPassword()
    return await two_step_sign_in.begin_set_up(current_user)


@router.post("/authenticator/confirm", response_model=AuthenticatorSetUpCompleted)
@limiter.limit("5/minute")
async def complete_authenticator_set_up(
    request: Request,
    response: Response,
    payload: AuthenticatorCode,
    signed_in: SignedIn = Depends(get_signed_in),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
    session: AsyncSession = Depends(get_db),
    sessions: Sessions = Depends(get_sessions),
) -> AuthenticatorSetUpCompleted:
    """Completes set-up with a first code from the authenticator. Sessions already open keep working.

    The answer is the user's recovery codes, shown this once. A wrong code
    counts as a failed sign-in for the user's address. A set-up session is
    replaced by an ordinary session, in a new cookie: what it was opened for is done.
    """
    current_user = signed_in.user
    async with _proving(current_user, lockouts):
        recovery_codes = await two_step_sign_in.complete_set_up(current_user, code=payload.code)
    if signed_in.for_set_up_only:
        await open_session(request, response, session, sessions, current_user)
    return AuthenticatorSetUpCompleted(recovery_codes=recovery_codes)


@router.post("/authenticator/recovery-codes", response_model=RecoveryCodes)
@limiter.limit("5/minute")
async def new_recovery_codes(
    request: Request,
    payload: PasswordAndCode,
    current_user: User = Depends(get_current_user),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> RecoveryCodes:
    """Gives the signed-in user a new set of recovery codes, shown this once. The old set is void from that moment.

    The password and a code from the authenticator are asked. A wrong one
    counts as a failed sign-in for the user's address, and during a lockout
    the request is refused, as changing the password is.
    """
    recovery_codes = await _proving_password_and_code(
        two_step_sign_in.new_recovery_codes, current_user, payload, lockouts
    )
    return RecoveryCodes(recovery_codes=recovery_codes)


@router.post("/authenticator/move", response_model=AuthenticatorSetUp)
@limiter.limit("5/minute")
async def begin_authenticator_move(
    request: Request,
    payload: PasswordAndCode,
    current_user: User = Depends(get_current_user),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> SetUpBegun:
    """Begins moving the signed-in user's authenticator to another device: a new secret for it.

    The authenticator the user has keeps working until a first code from the
    new device is confirmed, as in set-up. The password and a code from the
    authenticator are asked, as for a new set of recovery codes.
    """
    return await _proving_password_and_code(two_step_sign_in.begin_move, current_user, payload, lockouts)


@router.post("/authenticator/turn-off", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def turn_off_authenticator(
    request: Request,
    payload: PasswordAndCode,
    current_user: User = Depends(get_current_user),
    lockouts: Lockouts = Depends(get_lockouts),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> Response:
    """Removes the signed-in user's authenticator and recovery codes. Sign-in is the password alone again.

    The password and a code from the authenticator are asked, as for a new set
    of recovery codes. Sessions already open keep working.
    """
    await _proving_password_and_code(two_step_sign_in.turn_off, current_user, payload, lockouts)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/remembered-browsers", status_code=status.HTTP_204_NO_CONTENT)
async def forget_all_browsers(
    current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)
) -> Response:
    """Forgets all remembered browsers of the signed-in user: each is asked for a code at its next sign-in."""
    await forget_remembered_browsers(session, current_user)
    await security_events.record(
        session, EventType.remembered_browsers_forgotten, actor=current_user, target=(ObjectType.user, current_user.id)
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@asynccontextmanager
async def _proving(user: User, lockouts: Lockouts) -> AsyncIterator[None]:
    """What asks a signed-in user for their password or a code from their authenticator runs inside this.

    During a lockout of the user's address it is refused, as sign-in is, and a
    wrong password or code in it counts as a failed sign-in for that address.
    """
    email = user.email
    if await lockouts.is_locked_out(email=email):
        await lockouts.record_refused_sign_in(email=email, user=user, in_session=True)
        raise await lockouts.locked_out()
    try:
        yield
    except (WrongCurrentPassword, WrongCode) as wrong:
        reason = SignInFailure.wrong_password if isinstance(wrong, WrongCurrentPassword) else SignInFailure.wrong_code
        await lockouts.record_failed_sign_in(email=email, user=user, reason=reason, in_session=True)
        raise


async def _proving_password_and_code[Answer](
    action: Callable[..., Awaitable[Answer]], user: User, payload: PasswordAndCode, lockouts: Lockouts
) -> Answer:
    """Run an action on the user's own authenticator that asks the password and a code from it; what it returns."""
    async with _proving(user, lockouts):
        if not verify_password(payload.password, user.password_hash):
            raise WrongCurrentPassword()
        return await action(user, code=payload.code)


@router.post("/password-reset", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def request_password_reset(
    request: Request,
    payload: PasswordResetRequest,
    password_resets: PasswordResets = Depends(get_password_resets),
) -> Response:
    """Emails a reset link if the address is an active user's. The answer is the same whether or not it is."""
    await password_resets.request(email=payload.email)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("5/minute")
async def reset_password(
    request: Request,
    payload: PasswordResetConfirm,
    password_resets: PasswordResets = Depends(get_password_resets),
) -> Response:
    """Open to whoever holds the token of the link. Sets the password and gives no session (ADR-0010).

    Every session of the user ends, in every browser. A lockout of the
    user's address ends: sign-in is open again at once.
    """
    await password_resets.reset(token=payload.token, password=payload.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
