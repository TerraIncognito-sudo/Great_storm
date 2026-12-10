import logging
from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db

logger = logging.getLogger(__name__)


async def get_session(request: Request) -> dict:
    return request.session


async def require_household(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    household_id = request.session.get("household_id")
    if not household_id:
        return RedirectResponse("/households/", status_code=303)

    from app.models.household import Household

    result = await db.execute(select(Household).where(Household.id == household_id))
    household = result.scalar_one_or_none()
    if household is None:
        request.session.clear()
        return RedirectResponse("/households/", status_code=303)
    return household
