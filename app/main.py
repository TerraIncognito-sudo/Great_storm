import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.routers.assessment import router as assessment_router
from app.routers.dashboard import router as dashboard_router
from app.routers.households import router as households_router
from app.routers.results import router as results_router

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI(title="Great Storm Planner", debug=settings.debug)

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

templates = Jinja2Templates(directory="app/templates")


@app.get("/")
async def root():
    return RedirectResponse("/households/", status_code=303)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return HTMLResponse(
        content=f"<p>Validation error: {exc}</p>",
        status_code=422,
    )


@app.exception_handler(500)
async def internal_error_handler(request: Request, exc: Exception):
    return templates.TemplateResponse(
        "errors/500.html",
        {"request": request},
        status_code=500,
    )
