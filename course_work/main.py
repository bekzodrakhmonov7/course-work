from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from uuid import UUID

import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.background import BackgroundTask

from course_work import __version__, refused_access
from course_work.config import get_settings, origin_of, warn_of_moved_settings, warn_of_the_mail_catcher
from course_work.deps import get_current_user, get_now
from course_work.database import AsyncSessionLocal, refuse_an_unbound_account
from course_work.hub_access import HubAccessRefused, HubNotFound
from course_work.limits import Limit, refusal
from course_work.password_rule import PasswordRefused
from course_work.rate_limit import limiter, with_the_request_limit
from course_work.routers import admin, ai_notice, attachments, auth, chat, deleted_pages, gap_report, invitations, needs_attention, pages, hubs, mail_settings, question_records, security_events, usage, users
from course_work.schemas import UserBrief
from course_work.security_events import AccessRefusal, EventType, ObjectType, Outcome, record_alone, remember_source_address, source_address
from course_work.services import ai_notice as ai_notice_rules
from course_work.services import attachments as attachment_rules
from course_work.services import invitations as invitation_rules
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import providers_file, refuse_tracing
from course_work.services.ai.registry import import_at_start
from course_work.services.at_start import at_start, record_a_newer_data_key
from course_work.services.email_links import LinkNotValid
from course_work.services.indexing_queue import IndexingQueueFull
from course_work.services.lockouts import LockedOut, UnlockLinkNotValid
from course_work.services.pages import NotFound, PageError
from course_work.services.password_resets import ResetLinkNotValid
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.sessions import COOKIE_NAME, user_id_of
from course_work.services.malware_scan import scanned_storage
from course_work.services.two_step_sign_in import (
    AuthenticatorUnreadable,
    CodeNeeded,
    NoAuthenticator,
    RequiredOfEveryone,
    SetUpDue,
    SetUpRefused,
    WrongCode,
)
from course_work.settings_for_tests import settings_for_tests

# The HTTP status that tells the client about each refused attachment operation.
_ATTACHMENT_REFUSALS = (
    (attachment_rules.NotFound, 404),
    (attachment_rules.TooLarge, 413),
    (attachment_rules.UnsupportedType, 415),
    (attachment_rules.StorageFailed, 502),
    # The malware scan (docs/adr/0031): a file it flagged cannot be taken or handed over; one it could not scan may
    # be asked for again.
    (attachment_rules.MalwareFlagged, 422),
    (attachment_rules.NotScanned, 503),
)

# The HTTP status that tells the client about each refused invitation operation,
# and the `code` a client tells the refusal by where it has to.
_INVITATION_REFUSALS = (
    (invitation_rules.InvitationNotValid, 410, "invitation_not_valid"),
    (invitation_rules.InvitationNotFound, 404, None),
    (invitation_rules.EmailNotSent, 502, None),
    (invitation_rules.UserDeactivated, 409, "user_deactivated"),
)

# The security event and the `code` of each email link that cannot be used. Both are answered 410,
# as an invitation link that cannot be accepted is. A kind of link missing here fails loudly, naming it.
_LINK_REFUSALS = {
    ResetLinkNotValid: (EventType.password_reset, "reset_link_not_valid"),
    UnlockLinkNotValid: (EventType.unlock_link_used, "unlock_link_not_valid"),
}


# The methods of a request that changes data.
_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _from_own_pages(request: Request, own_origins: frozenset[str]) -> bool:
    """Whether the request was sent by a page of the wiki itself: its `Origin`, or its `Referer` when a browser sent no
    `Origin`, is one of the wiki's own. A request that names neither is not taken."""
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer")
        if not referer:
            return False
        origin = origin_of(referer)
    return origin_of(origin) in own_origins


async def _record_limit_refused(sessions, session_token: str | None, now: datetime, address: str | None) -> None:
    """The event of a request refused by the limit per client address, kept in a session of its own; its actor is whose
    session the request carried, if any."""
    await record_alone(
        sessions,
        EventType.limit_refused,
        actor_id=await user_id_of(sessions, session_token, now),
        outcome=Outcome.refused,
        source_address=address,
        details={"limit": Limit.address_rate},
    )


async def _record_malware_scan_refusal(request: Request, refusal: attachment_rules.RefusedByTheMalwareScan) -> None:
    """The event of bytes the malware scan did not pass (docs/adr/0031), kept in a session of its own: of the version
    asked for, or of the page an upload was meant for, by whose session the request carried."""
    flagged = isinstance(refusal, attachment_rules.MalwareFlagged)
    page_id = UUID(request.path_params["page_id"])
    version_id = refusal.version_id
    await record_alone(
        request.app.state.sessions,
        EventType.malware_flagged if flagged else EventType.malware_scan_failed,
        actor_id=getattr(request.state, "refusal_actor_id", None),
        target=(ObjectType.attachment_version, version_id) if version_id else (ObjectType.page, page_id),
        hub=UUID(request.path_params["hub_id"]),
        outcome=Outcome.refused if flagged else Outcome.failure,
        details={
            "version_number": refusal.version_number,
            "page_id": page_id,
            "attachment_id": refusal.attachment_id,
            **({"signature": refusal.signature} if flagged else {}),
        },
    )


def create_app() -> FastAPI:
    settings = get_settings()
    warn_of_moved_settings()
    warn_of_the_mail_catcher(settings)
    # Without the data keys the API does not start, naming the setting of their file (ADR-0026).
    data_keys = settings.required_data_keys()
    # A normal installation with a setting for tests only refuses to start here, naming it.
    for_tests = settings_for_tests(settings)
    # Request tracing to an outside service would send every prompt past the model policy: the api does not start.
    refuse_tracing()
    # Outside development the API does not start without its malware scanner, naming the setting (docs/adr/0031).
    storage = scanned_storage(settings)
    model_giver = ModelGiver(AsyncSessionLocal, data_keys=data_keys)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Read from the state when the API starts: tests put their own database and fakes there.
        await refuse_an_unbound_account(app.state.sessions)
        # The providers file, on the first start with an empty registry; ignored, with a warning, afterwards.
        await import_at_start(app.state.sessions, providers_file(), app.state.data_keys)
        await at_start(app.state.sessions, app.state.model_giver, app.state.now)
        await record_a_newer_data_key(app.state.sessions, app.state.data_keys)
        yield

    is_dev = settings.environment == "development"
    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        version=__version__,
        # The OpenAPI document is published in every installation by a route of its own below, which asks for a
        # signed-in person as every other route does (NFR-08); the pages that show it, in development only.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.limiter = limiter
    app.state.model_giver = model_giver
    app.state.sessions = AsyncSessionLocal
    app.state.now = partial(datetime.now, UTC)
    app.state.settings_for_tests = for_tests
    app.state.data_keys = data_keys
    app.state.storage = storage
    app.state.search_index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        model_giver=model_giver,
        storage=storage,
        settings_for_tests=for_tests,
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
    # Outside the limiter's, so that it judges each request by the limit in force.
    app.middleware("http")(with_the_request_limit)
    app.middleware("http")(remember_source_address)

    own_origins = settings.own_origins

    @app.middleware("http")
    async def only_from_own_pages(request: Request, call_next):
        # A request that changes data is taken only from the wiki's own pages: with the session in a cookie, a page of
        # another site could otherwise make the browser send one on the user's behalf.
        if request.method in _CHANGING_METHODS and not _from_own_pages(request, own_origins):
            return JSONResponse(
                status_code=403,
                content={"detail": "Requests that change data are taken only from the wiki's own pages", "code": "foreign_origin"},
            )
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        # No other site is told the address an answer was asked from: a token or a signed link may sit in it. The
        # pages of the web client are sent with the same value (SR-06).
        response.headers["Referrer-Policy"] = "same-origin"
        # A route that set a stricter policy of its own keeps it (attachment bytes do).
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        )
        return response

    # Synchronous: slowapi's middleware runs only a synchronous handler for the limit on every route. The event is
    # recorded by the response's background task, which the middleware awaits before the request ends; the refused
    # request did nothing else, so the event is kept in a session of its own.
    @app.exception_handler(RateLimitExceeded)
    def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        # The limit the address went past, and when its window lets the address in again (by the limiter's clock).
        limit, keys = request.state.view_rate_limit
        reset_at, _ = request.app.state.limiter.limiter.get_window_stats(limit, *keys)
        response = refusal(Limit.address_rate, retry_at=datetime.fromtimestamp(reset_at, UTC), now=datetime.now(UTC))
        response.background = BackgroundTask(
            _record_limit_refused,
            request.app.state.sessions,
            request.cookies.get(COOKIE_NAME),
            # The clock sessions expire by: the request's own, as its dependency gives it.
            request.app.dependency_overrides.get(get_now, get_now)()(),
            source_address(request),
        )
        return response

    @app.exception_handler(IndexingQueueFull)
    async def indexing_queue_full_handler(request: Request, exc: IndexingQueueFull):
        # An act that would write indexing work in a hub that has as much waiting as it may: nothing of it was stored,
        # and its event is kept in a session of its own.
        await record_alone(
            request.app.state.sessions,
            EventType.limit_refused,
            actor_id=exc.by_id,
            hub=exc.hub_id,
            outcome=Outcome.refused,
            details={"limit": Limit.indexing_queue},
        )
        return refusal(Limit.indexing_queue, waiting=exc.waiting, most=exc.most)

    # Each refusal below that is not a hub-access module's is a security event, recorded in one place:
    # `refused_access.record`.
    @app.exception_handler(refused_access.Refused)
    async def refused_handler(request: Request, exc: refused_access.Refused):
        await refused_access.record(request, exc.refusal)
        return await http_exception_handler(request, exc)

    @app.exception_handler(PageError)
    async def page_error_handler(request: Request, exc: PageError):
        # A refused page operation: 404 when what it names is not in the hub, 400 when it breaks a rule.
        if isinstance(exc, NotFound):
            await refused_access.record(request, AccessRefusal.not_found)
        return JSONResponse(
            status_code=404 if isinstance(exc, NotFound) else 400,
            content={"detail": str(exc)},
        )

    @app.exception_handler(HubAccessRefused)
    async def hub_access_refused_handler(request: Request, exc: HubAccessRefused):
        # An act refused in a hub: 404 for a hub that does not exist, 403 for every other refusal. Its security event
        # is the hub-access module's, but that of a hub that does not exist.
        if isinstance(exc, HubNotFound):
            await refused_access.record(request, AccessRefusal.not_found)
        return JSONResponse(status_code=404 if isinstance(exc, HubNotFound) else 403, content={"detail": str(exc)})

    @app.exception_handler(attachment_rules.AttachmentError)
    async def attachment_error_handler(request: Request, exc: attachment_rules.AttachmentError):
        # A refused attachment operation; one that names no status below broke a rule (400).
        if isinstance(exc, attachment_rules.NotFound):
            await refused_access.record(request, AccessRefusal.not_found)
        if isinstance(exc, attachment_rules.RefusedByTheMalwareScan):
            await _record_malware_scan_refusal(request, exc)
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

    @app.exception_handler(LinkNotValid)
    async def link_not_valid_handler(request: Request, exc: LinkNotValid):
        event_type, code = _LINK_REFUSALS[type(exc)]
        # A link that cannot be used changed nothing, and its transaction rolls back: a failure of the user it was
        # emailed to, if it names one, kept in a session of its own.
        await record_alone(
            request.app.state.sessions,
            event_type,
            actor_id=exc.user_id,
            target=exc.user_id and (ObjectType.user, exc.user_id),
            outcome=Outcome.failure,
        )
        return JSONResponse(status_code=410, content={"detail": str(exc), "code": code})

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
    app.include_router(mail_settings.router)

    @app.get("/openapi.json", include_in_schema=False, dependencies=[Depends(get_current_user)])
    async def openapi_document() -> JSONResponse:
        return JSONResponse(app.openapi())

    if is_dev:

        @app.get("/docs", include_in_schema=False)
        async def swagger_ui():
            return get_swagger_ui_html(openapi_url="/openapi.json", title=app.title)

        @app.get("/redoc", include_in_schema=False)
        async def redoc():
            return get_redoc_html(openapi_url="/openapi.json", title=app.title)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    uvicorn.run("course_work.main:app", host="0.0.0.0", port=8000, reload=True)
