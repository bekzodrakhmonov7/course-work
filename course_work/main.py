import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from course_work.config import get_settings
from course_work.database import AsyncSessionLocal
from course_work.rate_limit import limiter
from course_work.routers import admin, attachments, auth, chat, pages, hubs, users
from course_work.services.ai.factory import get_embedding
from course_work.services.pages import NotFound, PageError
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.storage import get_storage_service


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime_security()

    is_dev = settings.environment == "development"
    app = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if is_dev else None,
        redoc_url="/redoc" if is_dev else None,
        openapi_url="/openapi.json" if is_dev else None,
    )
    app.state.limiter = limiter
    # The embedding model and the storage client are looked up on each use, so
    # the app starts (and pages save) where neither is configured.
    app.state.search_index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        embeddings=get_embedding,
        storage=get_storage_service,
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

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please slow down."},
        )

    @app.exception_handler(PageError)
    async def page_error_handler(request: Request, exc: PageError):
        # A refused page operation: 404 when what it names is not in the hub, 400 when it breaks a rule.
        return JSONResponse(
            status_code=404 if isinstance(exc, NotFound) else 400,
            content={"detail": str(exc)},
        )

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(hubs.router)
    app.include_router(pages.router)
    app.include_router(admin.router)
    app.include_router(attachments.router)
    app.include_router(chat.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    uvicorn.run("course_work.main:app", host="0.0.0.0", port=8000, reload=True)
