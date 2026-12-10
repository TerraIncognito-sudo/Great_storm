import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import Base, engine
from app.routers.assessment import router as assessment_router
from app.routers.dashboard import router as dashboard_router
from app.routers.households import router as households_router
from app.routers.outage import router as outage_router
from app.routers.results import router as results_router
from app.templating import templates

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Make a fresh checkout runnable without `alembic upgrade head`; no-op when tables exist.
    if settings.database_url.startswith("sqlite") and ":memory:" not in settings.database_url:
        Path("data").mkdir(exist_ok=True)
    import app.models  # noqa: F401  (register models on Base.metadata)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title="Great Storm Planner", debug=settings.debug, lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret_key,
    session_cookie="gsp_session",
    max_age=86400 * 7,
)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

app.include_router(households_router)
app.include_router(dashboard_router)
app.include_router(assessment_router)
app.include_router(results_router)
app.include_router(outage_router)


@app.get("/")
async def root(request: Request):
    if request.session.get("household_id"):
        return RedirectResponse("/dashboard/", status_code=303)
    return RedirectResponse("/households/", status_code=303)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning("Request validation failed on %s: %s", request.url.path, exc.errors())
    return templates.TemplateResponse(
        request,
        "errors/500.html",
        {
            "title": "That didn't look right",
            "message": "Some of the information sent was missing or invalid. Go back and try again.",
        },
        status_code=422,
    )


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return templates.TemplateResponse(request, "errors/500.html", {}, status_code=500)
