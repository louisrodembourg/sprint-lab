"""FastAPI application factory (``sprintlab serve``)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse

from sprintlab import __version__
from sprintlab_api import elite, media
from sprintlab_api.config import Settings
from sprintlab_api.db import make_engine
from sprintlab_api.routes import router
from sprintlab_api.worker import ModelFactory, Worker

log = logging.getLogger(__name__)
#: Multipart overhead allowed above the video size limit (boundaries, form fields).
_FORM_SLACK = 1 << 20


def create_app(
    settings: Settings | None = None, model_factory: ModelFactory | None = None
) -> FastAPI:
    """The app; ``model_factory`` replaces the RTMPose model (tests, end-to-end runs)."""
    config = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(config.db_path)
        worker = Worker(engine, config, model_factory)
        app.state.settings, app.state.engine, app.state.worker = config, engine, worker
        worker.start()
        log.info("app data in %s", config.data_dir.resolve())
        try:
            yield
        finally:
            worker.stop()
            engine.dispose()

    app = FastAPI(title="Sprint Lab", version=__version__, lifespan=lifespan)
    app.include_router(router)
    app.include_router(media.router)
    if config.elite_library:  # off for any public deployment
        app.include_router(elite.router)
    if config.web_dist is not None:
        _serve_web(app, config.web_dist)

    @app.middleware("http")
    async def refuse_oversized_bodies(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """413 before the multipart body is received and spooled to a temp file."""
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > (config.max_upload_mb << 20) + _FORM_SLACK:
            return JSONResponse(
                {"detail": f"video larger than {config.max_upload_mb} MB"},
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
        return await call_next(request)

    return app


def _serve_web(app: FastAPI, dist: Path) -> None:
    """Serve the built React app: its files, and ``index.html`` for every client-side route."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise FileNotFoundError(f"no built web app in {root} (run npm run build in web/)")

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root):
            return FileResponse(file)
        if "." in path.rsplit("/", 1)[-1]:  # a missing file (old hashed bundle): not the app
            raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
        return FileResponse(index)  # /sessions/3, /compare… are routes of the React app
