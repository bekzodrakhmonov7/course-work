from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.background import BackgroundTask

from course_work import security_events as security_event_records
from course_work.config import get_settings
from course_work.database import AsyncSessionLocal
from course_work.deps import get_db
from course_work.hub_access import HubAccessRefused, HubNotFound
from course_work.limits import Limit
from course_work.limits import refusal as limit_refusal
from course_work.password_rule import PasswordRefused
from course_work.rate_limit import limiter
from course_work.routers import admin, ai_notice, attachments, auth, chat, deleted_pages, gap_report, invitations, needs_attention, pages, hubs, question_records, security_events, usage, users
from course_work.schemas import UserBrief
from course_work.security_events import EventType, Outcome, source_address
from course_work.security_events import record as record_event
from course_work.services import ai_notice as ai_notice_rules
from course_work.services import attachments as attachment_rules
from course_work.services import invitations as invitation_rules
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import installation_providers
from course_work.services.at_start import at_start
from course_work.services.lockouts import LockedOut, UnlockLinkNotValid
from course_work.services.pages import NotFound, PageError
from course_work.services.password_resets import ResetLinkNotValid
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.storage import get_storage_service
from course_work.services.two_step_sign_in import (
    AuthenticatorUnreadable,
    CodeNeeded,
    NoAuthenticator,
    RequiredOfEveryone,
    SetUpDue,
    SetUpRefused,
    WrongCode,
)

# The HTTP status that tells the client about each refused attachment operation.
_ATTACHMENT_REFUSALS = (
    (attachment_rules.NotFound, 404),
    (attachment_rules.TooLarge, 413),
    (attachment_rules.UnsupportedType, 415),
    (attachment_rules.StorageFailed, 502),
)

# The HTTP status that tells the client about each refused invitation operation,
# and the `code` a client tells the refusal by where it has to.
_INVITATION_REFUSALS = (
    (invitation_rules.InvitationNotValid, 410, "invitation_not_valid"),
    (invitation_rules.InvitationNotFound, 404, None),
    (invitation_rules.EmailNotSent, 502, None),
    (invitation_rules.UserDeactivated, 409, "user_deactivated"),
)


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime_security()
    model_giver = ModelGiver(installation_providers(), AsyncSessionLocal)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Read from the state when the API starts: tests put their own database and fakes there.
        await at_start(app.state.sessions, app.state.model_giver, app.state.now)
        yield

    is_dev = settings.environment == "development"
    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        docs_url="/docs" if is_dev else None,
        redoc_url="/redoc" if is_dev else None,
        openapi_url="/openapi.json" if is_dev else None,
    )
    app.state.limiter = limiter
    app.state.model_giver = model_giver
    app.state.sessions = AsyncSessionLocal
    app.state.now = partial(datetime.now, UTC)
    app.state.search_index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        model_giver=model_giver,
        storage=get_storage_service(),
    )

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SlowAPIMiddleware)
    app.middleware("http")(security_event_records.remember_source_address)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        # A route that set a stricter policy of its own keeps it (attachment bytes do).
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        )
        return response

    async def record_address_refusal(request: Request) -> None:
        # The refused request did nothing else: its event is kept in a session of its own.
        provide = request.app.dependency_overrides.get(get_db, get_db)()
        session = await anext(provide)
        try:
            await record_event(
                session,
                EventType.limit_refused,
                outcome=Outcome.refused,
                source_address=source_address(request),
                details={"limit": Limit.address_rate},
            )
            await session.commit()
        finally:
            await provide.aclose()

    # Synchronous: slowapi's middleware runs only a synchronous handler for the limit on every route. The event is
    # recorded by the response's background task, which the middleware awaits before the request ends.
    @app.exception_handler(RateLimitExceeded)
    def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        # The limit the address went past, and when its window lets the address in again (by the limiter's clock).
        limit, keys = request.state.view_rate_limit
        reset_at, _ = request.app.state.limiter.limiter.get_window_stats(limit, *keys)
        response = limit_refusal(
            "Too many requests from your network. Try again at {time}.",
            Limit.address_rate,
            datetime.fromtimestamp(reset_at, UTC),
            now=datetime.now(UTC),
        )
        response.background = BackgroundTask(record_address_refusal, request)
        return response

    @app.exception_handler(PageError)
    async def page_error_handler(request: Request, exc: PageError):
        # A refused page operation: 404 when what it names is not in the hub, 400 when it breaks a rule.
        return JSONResponse(
            status_code=404 if isinstance(exc, NotFound) else 400,
            content={"detail": str(exc)},
        )

    @app.exception_handler(HubAccessRefused)
    async def hub_access_refused_handler(request: Request, exc: HubAccessRefused):
        # An act refused in a hub: 404 for a hub that does not exist, 403 for every other refusal, which is a security
        # event kept although the request's transaction rolls back.
        if not isinstance(exc, HubNotFound) and exc.act is not None:
            await security_event_records.record_alone(
                request.app.state.sessions,
                security_event_records.EventType.hub_access_refused,
                actor_id=exc.user_id,
                object=(security_event_records.ObjectType.hub, exc.hub_id),
                hub=exc.hub_id,
                outcome=security_event_records.Outcome.refused,
                details={"act": exc.act, "refusal": type(exc).__name__},
            )
        return JSONResponse(status_code=404 if isinstance(exc, HubNotFound) else 403, content={"detail": str(exc)})

    @app.exception_handler(attachment_rules.AttachmentError)
    async def attachment_error_handler(request: Request, exc: attachment_rules.AttachmentError):
        # A refused attachment operation; one that names no status below broke a rule (400).
        status_code = next(
            (code for refusal, code in _ATTACHMENT_REFUSALS if isinstance(exc, refusal)), 400
        )
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})

    @app.exception_handler(invitation_rules.InvitationError)
    async def invitation_error_handler(request: Request, exc: invitation_rules.InvitationError):
        # A refused invitation operation; one that names no status above found the address taken (409).
        status_code, code = next(
            ((status, code) for refusal, status, code in _INVITATION_REFUSALS if isinstance(exc, refusal)),
            (409, None),
        )
        content: dict = {"detail": str(exc)}
        if code is not None:
            content["code"] = code
        if isinstance(exc, invitation_rules.UserDeactivated):
            # Who the client may offer to reactivate instead.
            content["user"] = UserBrief.model_validate(exc.user).model_dump(mode="json")
        return JSONResponse(status_code=status_code, content=content)

    @app.exception_handler(ResetLinkNotValid)
    async def reset_link_not_valid_handler(request: Request, exc: ResetLinkNotValid):
        # A reset link that cannot be used, answered as an invitation link that cannot be accepted is.
        return JSONResponse(status_code=410, content={"detail": str(exc), "code": "reset_link_not_valid"})

    @app.exception_handler(UnlockLinkNotValid)
    async def unlock_link_not_valid_handler(request: Request, exc: UnlockLinkNotValid):
        # Answered as a reset link that cannot be used is.
        return JSONResponse(status_code=410, content={"detail": str(exc), "code": "unlock_link_not_valid"})

    @app.exception_handler(LockedOut)
    async def locked_out_handler(request: Request, exc: LockedOut):
        # The status of the limit per client address; `code` tells a client the lockout from it.
        return JSONResponse(status_code=429, content={"detail": str(exc), "code": "lockout"})

    @app.exception_handler(auth.WrongCurrentPassword)
    async def wrong_current_password_handler(request: Request, exc: auth.WrongCurrentPassword):
        # Not 401: that status tells the client its session has ended, and this session is fine.
        return JSONResponse(status_code=400, content={"detail": str(exc), "code": "wrong_current_password"})

    @app.exception_handler(CodeNeeded)
    async def code_needed_handler(request: Request, exc: CodeNeeded):
        # The status of a failed sign-in; `code` tells the sign-in page to ask for the code,
        # and the period whether to offer that the browser be remembered, and for how long.
        return JSONResponse(
            status_code=401,
            content={
                "detail": str(exc),
                "code": "code_needed",
                "remembered_browser_days": exc.remembered_browser_days,
            },
        )

    @app.exception_handler(WrongCode)
    async def wrong_code_handler(request: Request, exc: WrongCode):
        # 401 at sign-in only: inside a session that status would tell the client the session has ended.
        return JSONResponse(
            status_code=401 if isinstance(exc, auth.WrongCodeAtSignIn) else 400,
            content={"detail": str(exc), "code": "wrong_code"},
        )

    @app.exception_handler(NoAuthenticator)
    async def no_authenticator_handler(request: Request, exc: NoAuthenticator):
        return JSONResponse(status_code=409, content={"detail": str(exc), "code": "no_authenticator"})

    @app.exception_handler(AuthenticatorUnreadable)
    async def authenticator_unreadable_handler(request: Request, exc: AuthenticatorUnreadable):
        return JSONResponse(status_code=409, content={"detail": str(exc), "code": "authenticator_unreadable"})

    @app.exception_handler(SetUpRefused)
    async def set_up_refused_handler(request: Request, exc: SetUpRefused):
        return JSONResponse(status_code=409, content={"detail": str(exc), "code": "set_up_refused"})

    @app.exception_handler(SetUpDue)
    async def set_up_due_handler(request: Request, exc: SetUpDue):
        # Not 401: the session has not ended. `code` tells the client to show set-up and nothing else.
        return JSONResponse(status_code=403, content={"detail": str(exc), "code": "set_up_due"})

    @app.exception_handler(RequiredOfEveryone)
    async def required_of_everyone_handler(request: Request, exc: RequiredOfEveryone):
        return JSONResponse(status_code=409, content={"detail": str(exc), "code": "two_step_sign_in_required"})

    @app.exception_handler(ai_notice_rules.NotAcknowledged)
    async def ai_notice_not_acknowledged_handler(request: Request, exc: ai_notice_rules.NotAcknowledged):
        # `code` tells the chat to show the AI notice.
        return JSONResponse(status_code=403, content={"detail": str(exc), "code": "ai_notice_not_acknowledged"})

    @app.exception_handler(ai_notice_rules.NoticeChanged)
    async def ai_notice_changed_handler(request: Request, exc: ai_notice_rules.NoticeChanged):
        # `code` tells the chat to read the notice again.
        return JSONResponse(status_code=409, content={"detail": str(exc), "code": "ai_notice_changed"})

    @app.exception_handler(PasswordRefused)
    async def password_refused_handler(request: Request, exc: PasswordRefused):
        # A password that may not be set. `detail` is the sentence for the person;
        # `code` and `requirement` let a client tell which requirement failed.
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc), "code": "password_refused", "requirement": exc.requirement},
        )

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(invitations.router)
    app.include_router(hubs.router)
    app.include_router(pages.router)
    app.include_router(deleted_pages.router)
    app.include_router(admin.router)
    app.include_router(attachments.router)
    app.include_router(chat.router)
    app.include_router(ai_notice.router)
    app.include_router(needs_attention.router)
    app.include_router(gap_report.router)
    app.include_router(question_records.router)
    app.include_router(security_events.router)
    app.include_router(usage.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    uvicorn.run("course_work.main:app", host="0.0.0.0", port=8000, reload=True)
