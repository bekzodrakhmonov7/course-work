import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from course_work.config import get_settings
from course_work.routers import ai_settings, attachments, auth, chat, comments, groups, pages, hubs, users


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime_security()

    app = FastAPI(title=settings.app_name)

    origins = [
        "http://localhost:3000",
        "http://localhost:8000",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(hubs.router)
    app.include_router(pages.router)
    app.include_router(comments.router)
    app.include_router(groups.router)
    app.include_router(ai_settings.router)
    app.include_router(attachments.router)
    app.include_router(chat.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


def run() -> None:
    uvicorn.run("course_work.main:app", host="0.0.0.0", port=8000, reload=True)
