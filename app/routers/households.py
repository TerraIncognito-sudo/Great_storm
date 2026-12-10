import logging

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.household import Household

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/households", tags=["households"])
templates = Jinja2Templates(directory="app/templates")

MAX_PROFILES = 10


@router.get("/", response_class=HTMLResponse)
async def list_households(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Household).order_by(Household.created_at))
    households = result.scalars().all()
    if not households:
        return RedirectResponse("/households/new", status_code=303)
    return templates.TemplateResponse(
        request,
        "households/index.html",
        {"households": households},
    )


@router.get("/new", response_class=HTMLResponse)
async def new_household_form(request: Request):
    return templates.TemplateResponse(
        request,
        "households/new.html",
        {"errors": {}, "values": {}},
    )


@router.post("/", response_class=HTMLResponse)
async def create_household(
    request: Request,
    db: AsyncSession = Depends(get_db),
    display_name: str = Form(...),
    city_region: str = Form(...),
    adults: int = Form(1),
    children: int = Form(0),
    pets: int = Form(0),
):
    errors: dict[str, str] = {}
    values = {
        "display_name": display_name,
        "city_region": city_region,
        "adults": adults,
        "children": children,
        "pets": pets,
    }

    if not display_name.strip():
        errors["display_name"] = "Name is required"
    if not city_region.strip():
        errors["city_region"] = "City/Region is required"
    if adults < 1:
        errors["adults"] = "Must have at least 1 adult"
    if children < 0:
        errors["children"] = "Cannot be negative"
    if pets < 0:
        errors["pets"] = "Cannot be negative"

    if not errors:
        count_result = await db.execute(select(func.count()).select_from(Household))
        count = count_result.scalar() or 0
        if count >= MAX_PROFILES:
            errors["general"] = f"Maximum of {MAX_PROFILES} household profiles reached"

    if not errors:
        existing = await db.execute(
            select(Household).where(Household.display_name == display_name.strip())
        )
        if existing.scalar_one_or_none():
            errors["display_name"] = "A household with this name already exists"

    if errors:
        return templates.TemplateResponse(
            request,
            "households/new.html",
            {"errors": errors, "values": values},
            status_code=422,
        )

    household = Household(
        display_name=display_name.strip(),
        city_region=city_region.strip(),
        adults=adults,
        children=children,
        pets=pets,
    )
    db.add(household)
    await db.flush()
    return RedirectResponse("/households/", status_code=303)


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/households/", status_code=303)


@router.get("/{household_id}/edit", response_class=HTMLResponse)
async def edit_household_form(
    household_id: int, request: Request, db: AsyncSession = Depends(get_db)
):
    result = await db.execute(select(Household).where(Household.id == household_id))
    household = result.scalar_one_or_none()
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    return templates.TemplateResponse(
        request,
        "households/edit.html",
        {"household": household, "errors": {}},
    )


@router.post("/{household_id}", response_class=HTMLResponse)
async def update_household(
    household_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    display_name: str = Form(...),
    city_region: str = Form(...),
    adults: int = Form(1),
    children: int = Form(0),
    pets: int = Form(0),
):
    result = await db.execute(select(Household).where(Household.id == household_id))
    household = result.scalar_one_or_none()
    if household is None:
        return RedirectResponse("/households/", status_code=303)

    errors: dict[str, str] = {}
    if not display_name.strip():
        errors["display_name"] = "Name is required"
    if not city_region.strip():
        errors["city_region"] = "City/Region is required"

    if not errors:
        existing = await db.execute(
            select(Household).where(
                Household.display_name == display_name.strip(),
                Household.id != household_id,
            )
        )
        if existing.scalar_one_or_none():
            errors["display_name"] = "A household with this name already exists"

    if errors:
        return templates.TemplateResponse(
            request,
            "households/edit.html",
            {"household": household, "errors": errors},
            status_code=422,
        )

    household.display_name = display_name.strip()
    household.city_region = city_region.strip()
    household.adults = adults
    household.children = children
    household.pets = pets
    await db.flush()
    return RedirectResponse("/households/", status_code=303)


@router.delete("/{household_id}")
async def delete_household(
    household_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Household).where(Household.id == household_id))
    household = result.scalar_one_or_none()
    if household:
        await db.delete(household)
        await db.flush()
    # Clear session if deleted household was active
    if request.session.get("household_id") == household_id:
        request.session.clear()
    return RedirectResponse("/households/", status_code=303)


@router.post("/{household_id}/select")
async def select_household(household_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Household).where(Household.id == household_id))
    household = result.scalar_one_or_none()
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    request.session["household_id"] = household_id
    request.session["household_name"] = household.display_name
    return RedirectResponse("/dashboard/", status_code=303)


