"""FastAPI application factory (``sprintlab serve``)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from sprintlab import __version__
from sprintlab_api.config import Settings
from sprintlab_api.db import make_engine
from sprintlab_api.routes import router
from sprintlab_api.worker import ModelFactory, Worker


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
        try:
            yield
        finally:
            worker.stop()
            engine.dispose()

    app = FastAPI(title="Sprint Lab", version=__version__, lifespan=lifespan)
    app.include_router(router)
    return app
