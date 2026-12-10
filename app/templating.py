"""Single shared Jinja2 environment so every router gets the same globals and filters."""

from fastapi.templating import Jinja2Templates

from app.assessment_config.questions import (
    CATEGORIES,
    CATEGORY_ICONS,
    CATEGORY_LABELS,
    CATEGORY_SHORT,
    CATEGORY_TIPS,
    OPTION_LABELS,
)

from app.services.endurance import CAP_HOURS, TARGET_HOURS, format_duration

templates = Jinja2Templates(directory="app/templates")


def severity_for(score: float | None) -> str:
    if score is None:
        return "none"
    if score < 40:
        return "critical"
    if score < 70:
        return "warning"
    return "good"


SEVERITY_TEXT = {
    "critical": "Critical gaps",
    "warning": "Some gaps",
    "good": "Well prepared",
    "none": "Not assessed",
}


def plural(n: int, singular: str, plural_form: str | None = None) -> str:
    return f"{n} {singular if n == 1 else (plural_form or singular + 's')}"


def members(household) -> str:
    parts = [plural(household.adults, "adult")]
    if household.children:
        parts.append(plural(household.children, "child", "children"))
    if household.pets:
        parts.append(plural(household.pets, "pet"))
    return " · ".join(parts)


def num(value) -> str:
    """Render a number without a trailing .0."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return ""
    return str(int(f)) if f == int(f) else f"{f:g}"


templates.env.globals.update(
    CATEGORIES=CATEGORIES,
    CATEGORY_LABELS=CATEGORY_LABELS,
    CATEGORY_SHORT=CATEGORY_SHORT,
    CATEGORY_ICONS=CATEGORY_ICONS,
    CATEGORY_TIPS=CATEGORY_TIPS,
    OPTION_LABELS=OPTION_LABELS,
    SEVERITY_TEXT=SEVERITY_TEXT,
    TARGET_HOURS=TARGET_HOURS,
    CAP_HOURS=CAP_HOURS,
)
templates.env.filters["duration"] = format_duration
templates.env.filters["severity"] = severity_for
templates.env.filters["members"] = members
templates.env.filters["num"] = num
