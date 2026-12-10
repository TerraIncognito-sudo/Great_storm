import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.assessment import Assessment
from app.models.household import Household
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/households", tags=["households"])

MAX_PROFILES = 10
MAX_MEMBERS = 50


async def _household_count(db: AsyncSession) -> int:
    result = await db.execute(select(func.count()).select_from(Household))
    return result.scalar() or 0


def _parse_int(raw: object, field: str, minimum: int, errors: dict[str, str]) -> int:
    text = str(raw if raw is not None else "").strip()
    if text == "":
        value = minimum
    else:
        try:
            value = int(float(text))
        except ValueError:
            errors[field] = "Enter a whole number"
            return minimum
    if value < minimum:
        errors[field] = f"Must be at least {minimum}"
    elif value > MAX_MEMBERS:
        errors[field] = f"Must be at most {MAX_MEMBERS}"
    return value


async def _validate(request: Request, db: AsyncSession, household_id: int | None = None):
    form = await request.form()
    errors: dict[str, str] = {}
    values = {
        "display_name": str(form.get("display_name", "")).strip(),
        "city_region": str(form.get("city_region", "")).strip(),
    }
    values["adults"] = _parse_int(form.get("adults"), "adults", 1, errors)
    values["children"] = _parse_int(form.get("children"), "children", 0, errors)
    values["pets"] = _parse_int(form.get("pets"), "pets", 0, errors)

    if not values["display_name"]:
        errors["display_name"] = "Give your household a name"
    elif len(values["display_name"]) > 100:
        errors["display_name"] = "Keep the name under 100 characters"
    if not values["city_region"]:
        errors["city_region"] = "City / region is required — it's used to find local retailers"
    elif len(values["city_region"]) > 200:
        errors["city_region"] = "Keep this under 200 characters"

    if "display_name" not in errors:
        query = select(Household).where(Household.display_name == values["display_name"])
        if household_id is not None:
            query = query.where(Household.id != household_id)
        if (await db.execute(query)).scalar_one_or_none():
            errors["display_name"] = "A household with this name already exists"
    return values, errors


@router.get("/", response_class=HTMLResponse)
async def list_households(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Household).order_by(Household.created_at, Household.id))
    households = result.scalars().all()
    if not households:
        return RedirectResponse("/households/new", status_code=303)

    # Latest completed score per household, for the profile cards
    scores: dict[int, float] = {}
    a_result = await db.execute(
        select(Assessment)
        .where(Assessment.status == "complete")
        .order_by(Assessment.completed_at.desc(), Assessment.id.desc())
    )
    for a in a_result.scalars().all():
        scores.setdefault(a.household_id, a.overall_score)

    return templates.TemplateResponse(
        request,
        "households/index.html",
        {
            "households": households,
            "scores": scores,
            "can_create": len(households) < MAX_PROFILES,
            "max_profiles": MAX_PROFILES,
        },
    )


@router.get("/new", response_class=HTMLResponse)
async def new_household_form(request: Request, db: AsyncSession = Depends(get_db)):
    count = await _household_count(db)
    errors = {}
    if count >= MAX_PROFILES:
        errors["general"] = (
            f"Maximum of {MAX_PROFILES} household profiles reached. Delete one to add another."
        )
    return templates.TemplateResponse(
        request,
        "households/new.html",
        {"errors": errors, "values": {}, "first_household": count == 0},
    )


@router.post("/", response_class=HTMLResponse)
async def create_household(request: Request, db: AsyncSession = Depends(get_db)):
    values, errors = await _validate(request, db)
    count = await _household_count(db)
    if count >= MAX_PROFILES:
        errors["general"] = (
            f"Maximum of {MAX_PROFILES} household profiles reached. Delete one to add another."
        )

    if errors:
        return templates.TemplateResponse(
            request,
            "households/new.html",
            {"errors": errors, "values": values, "first_household": count == 0},
            status_code=422,
        )

    household = Household(**values)
    db.add(household)
    await db.flush()
    # Creating a household makes it the active one — saves an extra click.
    request.session["household_id"] = household.id
    request.session["household_name"] = household.display_name
    return RedirectResponse("/dashboard/", status_code=303)


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/households/", status_code=303)


@router.get("/{household_id}/edit", response_class=HTMLResponse)
async def edit_household_form(
    household_id: int, request: Request, db: AsyncSession = Depends(get_db)
):
    household = await db.get(Household, household_id)
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    values = {
        "display_name": household.display_name,
        "city_region": household.city_region,
        "adults": household.adults,
        "children": household.children,
        "pets": household.pets,
    }
    return templates.TemplateResponse(
        request,
        "households/edit.html",
        {"household": household, "values": values, "errors": {}},
    )


@router.post("/{household_id}", response_class=HTMLResponse)
async def update_household(household_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    household = await db.get(Household, household_id)
    if household is None:
        return RedirectResponse("/households/", status_code=303)

    values, errors = await _validate(request, db, household_id=household_id)
    if errors:
        return templates.TemplateResponse(
            request,
            "households/edit.html",
            {"household": household, "values": values, "errors": errors},
            status_code=422,
        )

    for key, value in values.items():
        setattr(household, key, value)
    await db.flush()
    if request.session.get("household_id") == household_id:
        request.session["household_name"] = household.display_name
        return RedirectResponse("/dashboard/", status_code=303)
    return RedirectResponse("/households/", status_code=303)


async def _delete(household_id: int, request: Request, db: AsyncSession) -> RedirectResponse:
    household = await db.get(Household, household_id)
    if household:
        await db.delete(household)
        await db.flush()
    if request.session.get("household_id") == household_id:
        request.session.clear()
    return RedirectResponse("/households/", status_code=303)


@router.delete("/{household_id}")
async def delete_household(household_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    return await _delete(household_id, request, db)


@router.post("/{household_id}/delete")
async def delete_household_form(
    household_id: int, request: Request, db: AsyncSession = Depends(get_db)
):
    """Form-friendly delete (browsers can't send DELETE without JS)."""
    return await _delete(household_id, request, db)


@router.post("/{household_id}/select")
async def select_household(household_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    household = await db.get(Household, household_id)
    if household is None:
        return RedirectResponse("/households/", status_code=303)
    request.session["household_id"] = household_id
    request.session["household_name"] = household.display_name
    return RedirectResponse("/dashboard/", status_code=303)
