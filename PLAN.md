# Great Storm Planner — Implementation Plan

> This plan is derived from `SPEC.md`. It is intended to be read by a coding LLM as the authoritative build guide. Build each phase in order. Do not skip ahead. After every phase, verify tests pass before proceeding.

---

## Table of Contents

1. [Implementation Steps](#1-implementation-steps)
2. [Unit Tests](#2-unit-tests)
3. [Integration Tests](#3-integration-tests)
4. [Functional Tests](#4-functional-tests)
5. [End-to-End Tests](#5-end-to-end-tests)
6. [How to Run the Application](#6-how-to-run-the-application)

---

## 1. Implementation Steps

Build phases are ordered by dependency. Each phase must be complete and passing before starting the next.

---

### Phase 0 — Project Scaffold

Create all files that have no application logic dependencies. Everything in this phase is configuration, packaging, and infrastructure.

---

#### Step 0.1 — `pyproject.toml`

**Purpose:** Defines the Python package, all runtime and dev dependencies, and tool configuration (ruff, pytest, coverage).

**Key contents:**

- `[project]` name `great-storm-planner`, version `0.1.0`, `requires-python = ">=3.12"`
- **Runtime dependencies:**
  - `fastapi>=0.115,<0.116`
  - `uvicorn[standard]>=0.30,<0.31`
  - `jinja2>=3.1,<4`
  - `sqlalchemy>=2.0,<3`
  - `alembic>=1.13,<2`
  - `pydantic>=2.0,<3`
  - `pydantic-settings>=2.0,<3`
  - `itsdangerous>=2.1,<3`
  - `python-multipart>=0.0.9`
  - `openai>=1.0,<2`
  - `tavily-python>=0.3,<0.4`
  - `httpx>=0.27,<0.28`
- **Dev dependencies (`[project.optional-dependencies] dev`):**
  - `pytest>=8.0,<9`
  - `pytest-cov>=5.0`
  - `pytest-asyncio>=0.23`
  - `anyio[trio]>=4.0`
  - `ruff>=0.5`
- **`[tool.ruff]`**: `line-length = 100`, `select = ["E","F","I"]`
- **`[tool.pytest.ini_options]`**: `testpaths = ["tests"]`, `asyncio_mode = "auto"`
- **`[tool.coverage.run]`**: `source = ["app"]`, `omit = ["app/templates/*"]`

**Dependencies:** None.

---

#### Step 0.2 — `.env.example`

**Purpose:** Documents every environment variable the application reads. Developers copy this to `.env` and fill in real values.

**Key contents:**

```
OPENROUTER_API_KEY=sk-or-replace-me
TAVILY_API_KEY=tvly-replace-me
OPENROUTER_MODEL=anthropic/claude-sonnet-4-5
SESSION_SECRET_KEY=change-me-to-a-random-32-char-string
DATABASE_URL=sqlite:///./data/great_storm.db
DEBUG=true
```

**Dependencies:** None.

---

#### Step 0.3 — `.gitignore`

**Purpose:** Prevents secrets, bytecode, virtual environments, and the SQLite data file from being committed.

**Key entries:** `.env`, `__pycache__/`, `.venv/`, `data/*.db`, `*.pyc`, `.coverage`, `htmlcov/`, `.ruff_cache/`

**Dependencies:** None.

---

#### Step 0.4 — `Dockerfile`

**Purpose:** Builds a minimal Python 3.12 image with all runtime dependencies installed.

**Key contents:**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
RUN pip install uv
COPY pyproject.toml .
RUN uv pip install --system -e "."
COPY . .
EXPOSE 8000
```

**Dependencies:** `pyproject.toml` (Step 0.1).

---

#### Step 0.5 — `docker-compose.yml`

**Purpose:** Defines the single `app` service. Runs migrations then starts Uvicorn. Mounts `./data` as a volume.

**Key contents:**

```yaml
version: "3.9"
services:
  app:
    build: .
    ports:
      - "8000:8000"
    volumes:
      - ./data:/app/data
    env_file:
      - .env
    command: >
      sh -c "alembic upgrade head &&
             uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
```

**Dependencies:** `Dockerfile` (Step 0.4).

---

#### Step 0.6 — `data/.gitkeep`

**Purpose:** Ensures the `data/` directory is tracked by git so the Docker volume mount target exists.

**Dependencies:** None.

---

#### Step 0.7 — `alembic.ini`

**Purpose:** Configures Alembic to find migration scripts and read the database URL from the environment.

**Key settings:**
- `script_location = migrations`
- `sqlalchemy.url` left as placeholder (overridden by `migrations/env.py` using `DATABASE_URL` env var)

**Dependencies:** None.

---

#### Step 0.8 — `migrations/env.py`

**Purpose:** Alembic environment file that reads `DATABASE_URL` from the app's settings and wires SQLAlchemy metadata for autogenerate.

**Key contents:**
- Import `app.config.settings` for `DATABASE_URL`
- Import `app.database.Base` metadata for autogenerate
- Configure both offline and online migration modes

**Dependencies:** `app/config.py` (Step 1.2), `app/database.py` (Step 1.3).

---

#### Step 0.9 — `migrations/script.py.mako`

**Purpose:** Alembic's standard template for generated migration files. Use Alembic's default content verbatim.

**Dependencies:** None.

---

### Phase 1 — Application Core

Create the foundational `app/` modules that every other module depends on.

---

#### Step 1.1 — `app/__init__.py`

**Purpose:** Empty file marking `app` as a Python package.

**Dependencies:** None.

---

#### Step 1.2 — `app/config.py`

**Purpose:** Centralises all configuration using `pydantic-settings` `BaseSettings`. Environment variables are read once at import time and exposed as a typed `settings` singleton.

**Key class:** `Settings(BaseSettings)`

**Fields:**

| Field | Type | Default |
|-------|------|---------|
| `openrouter_api_key` | `str` | — (required) |
| `tavily_api_key` | `str` | — (required) |
| `openrouter_model` | `str` | `"anthropic/claude-sonnet-4-5"` |
| `session_secret_key` | `str` | `"dev-secret-change-me"` |
| `database_url` | `str` | `"sqlite:///./data/great_storm.db"` |
| `debug` | `bool` | `False` |

**Singleton:** `settings = Settings()` at module level.

**Dependencies:** None (reads from environment).

---

#### Step 1.3 — `app/database.py`

**Purpose:** Creates the SQLAlchemy async engine, session factory, and declarative `Base`. All ORM models import `Base` from here.

**Key symbols:**
- `engine` — `create_async_engine(settings.database_url, echo=settings.debug)`
- `AsyncSessionLocal` — `async_sessionmaker(engine, expire_on_commit=False)`
- `Base` — `DeclarativeBase` subclass

**Note:** SQLite async requires the `aiosqlite` driver. The `DATABASE_URL` for SQLite must use `sqlite+aiosqlite:///...` in production. The config default should reflect this, or `database.py` rewrites the URL prefix.

**Dependencies:** `app/config.py` (Step 1.2).

---

#### Step 1.4 — `app/dependencies.py`

**Purpose:** FastAPI dependency functions used across all routers. Injected via `Depends()`.

**Key functions:**

```python
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yields an AsyncSession; commits on success, rolls back on exception."""

def get_session(request: Request) -> dict:
    """Returns request.session dict."""

async def require_household(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Household:
    """
    Reads household_id from session. If missing or invalid,
    raises HTTPException(303) redirecting to /households.
    Returns the Household ORM object.
    """
```

**Dependencies:** `app/database.py` (Step 1.3), `app/models/household.py` (Step 2.1).

---

### Phase 2 — ORM Models

Create all SQLAlchemy ORM models. Each imports `Base` from `app/database.py`.

---

#### Step 2.1 — `app/models/__init__.py`

**Purpose:** Imports all models so Alembic autogenerate discovers them all when `Base.metadata` is inspected.

**Key contents:** `from app.models.household import Household`, etc. for all four models.

**Dependencies:** All model files (Steps 2.2–2.5).

---

#### Step 2.2 — `app/models/household.py`

**Purpose:** ORM model for the `households` table.

**Key class:** `Household(Base)`

**Columns:** `id`, `display_name` (unique), `city_region`, `adults`, `children`, `pets`, `created_at`, `updated_at`

**Relationships:** `assessments` → one-to-many to `Assessment`, cascade `all, delete-orphan`

**Dependencies:** `app/database.py` (Step 1.3).

---

#### Step 2.3 — `app/models/assessment.py`

**Purpose:** ORM models for the `assessments` and `assessment_answers` tables.

**Key classes:**
- `Assessment(Base)` — columns: `id`, `household_id` (FK), `status`, `overall_score`, `created_at`, `completed_at`; relationships: `answers`, `scores`, `recommendations` (all cascade delete)
- `AssessmentAnswer(Base)` — columns: `id`, `assessment_id` (FK), `category`, `question_key`, `answer_value`, `updated_at`; unique constraint on `(assessment_id, question_key)`

**Dependencies:** `app/database.py` (Step 1.3), `app/models/household.py` (Step 2.2).

---

#### Step 2.4 — `app/models/score.py`

**Purpose:** ORM model for the `category_scores` table.

**Key class:** `CategoryScore(Base)`

**Columns:** `id`, `assessment_id` (FK), `category`, `score`, `severity`, `gap_summary`; unique constraint on `(assessment_id, category)`

**Dependencies:** `app/database.py` (Step 1.3), `app/models/assessment.py` (Step 2.3).

---

#### Step 2.5 — `app/models/recommendation.py`

**Purpose:** ORM model for the `recommendations` table.

**Key class:** `Recommendation(Base)`

**Columns:** `id`, `assessment_id` (FK), `category`, `product_name`, `description`, `estimated_price_low`, `estimated_price_high`, `impact_score_delta`, `priority`, `retailer_links` (Text, JSON-serialised), `created_at`

**Dependencies:** `app/database.py` (Step 1.3), `app/models/assessment.py` (Step 2.3).

---

#### Step 2.6 — Initial Alembic Migration: `migrations/versions/0001_initial_schema.py`

**Purpose:** Creates all four tables in a single migration. Generated via `alembic revision --autogenerate` after all models are defined.

**Key contents:** `upgrade()` creates tables in dependency order (households → assessments → assessment_answers → category_scores → recommendations). `downgrade()` drops them in reverse order.

**Dependencies:** All models (Steps 2.2–2.5), `migrations/env.py` (Step 0.8).

---

### Phase 3 — Pydantic Schemas

Create all Pydantic v2 schemas used for validation and serialisation.

---

#### Step 3.1 — `app/schemas/__init__.py`

**Purpose:** Empty package marker.

---

#### Step 3.2 — `app/schemas/households.py`

**Purpose:** Input/output schemas for household operations.

**Key classes:**
- `HouseholdCreate(BaseModel)` — `display_name: str`, `city_region: str`, `adults: int = Field(ge=1)`, `children: int = Field(ge=0)`, `pets: int = Field(ge=0)`
- `HouseholdUpdate(HouseholdCreate)` — identical fields, used for edit form
- `HouseholdSchema(HouseholdCreate)` — adds `id: int`, `created_at: datetime`, `updated_at: datetime`; `model_config = ConfigDict(from_attributes=True)`

**Dependencies:** None.

---

#### Step 3.3 — `app/schemas/assessment.py`

**Purpose:** Schemas for assessment answers and scoring results.

**Key classes:**
- `AssessmentAnswerCreate(BaseModel)` — `category: str`, `question_key: str`, `answer_value: str`
- `CategoryScoreResult(BaseModel)` — `category: str`, `score: float`, `severity: Literal["critical", "warning", "good"]`, `gap_summary: str | None`

**Dependencies:** None.

---

#### Step 3.4 — `app/schemas/recommendations.py`

**Purpose:** Schemas for LLM-generated recommendations and retailer links.

**Key classes:**
- `RetailerLink(BaseModel)` — `title: str`, `url: str`
- `RecommendationItem(BaseModel)` — all fields from spec; `retailer_links: list[RetailerLink] = []`; `affordable: bool = True`
- `LLMRecommendationResponse(BaseModel)` — `recommendations: list[RecommendationItem]`

**Dependencies:** None.

---

### Phase 4 — Assessment Configuration

---

#### Step 4.1 — `app/assessment_config/__init__.py`

**Purpose:** Empty package marker.

---

#### Step 4.2 — `app/assessment_config/questions.py`

**Purpose:** The single source of truth for all assessment question definitions, scoring thresholds, and wizard step ordering. No business logic — data only.

**Key data structures:**

```python
CATEGORIES: list[str] = [
    "water", "food", "power", "heat",
    "communication", "first_aid", "medications", "misc"
]

# Dict keyed by category, each value is a list of question dicts:
QUESTIONS: dict[str, list[dict]] = {
    "water": [
        {
            "key": "water_litres_stored",
            "label": "Litres of water currently stored",
            "input_type": "number",
            "min": 0,
            "max": 10000,
            "unit": "litres",
        },
        {
            "key": "water_filtration_method",
            "label": "Water filtration method available",
            "input_type": "select",
            "options": ["none", "boiling", "filter_straw", "pump_filter", "tablets"],
        },
        # ... etc.
    ],
    # ... all 8 categories
}

SCORING_THRESHOLDS: dict[str, dict] = {
    "water": {
        "litres_per_person_per_day": 4.0,
        "target_days": 18,
    },
    "food": {
        "target_days": 14,
    },
    "power": {
        "min_wh_battery": 1000,
        "min_w_generator": 1500,
    },
    "heat": {
        "source_points": 60,
        "bedding_points": 40,
    },
    "communication": {
        "radio_points": 50,
        "phone_bank_points": 50,
    },
    "first_aid": {
        "kit_points": 40,
        "cpr_points": 35,
        "restock_points": 25,
        "restock_max_years": 2,
    },
    "medications": {
        "target_days": 30,
    },
    "misc": {
        "pet_food_points": 25,
        "vehicle_fuel_points": 25,
        "cash_points": 25,
        "documents_points": 25,
    },
}

LIFE_SAFETY_CATEGORIES: set[str] = {"water", "heat", "medications"}
```

**Dependencies:** None.

---

### Phase 5 — Services

Create all business-logic service modules. These are the most critical files in the application.

---

#### Step 5.1 — `app/services/__init__.py`

**Purpose:** Empty package marker.

---

#### Step 5.2 — `app/services/scoring.py`

**Purpose:** Pure, side-effect-free functions that calculate readiness scores from assessment answers.

**Key functions:**

```python
def calculate_category_score(
    category: str,
    answers: dict[str, Any],
    household: HouseholdSchema,
) -> CategoryScoreResult:
```

Internal per-category helpers (private, prefixed `_`):

| Helper | Category |
|--------|----------|
| `_score_water(answers, household)` | water |
| `_score_food(answers)` | food |
| `_score_power(answers)` | power |
| `_score_heat(answers)` | heat |
| `_score_communication(answers)` | communication |
| `_score_first_aid(answers)` | first_aid |
| `_score_medications(answers)` | medications |
| `_score_misc(answers, household)` | misc |

```python
def calculate_overall_score(
    category_scores: list[CategoryScoreResult],
) -> float:
```

**Scoring logic detail:**

- `_score_water`: `score = min(100, (litres_stored / (4 * days * total_people)) * 100)` where `total_people = adults + children + (0.5 * pets)` and `days = 18`
- `_score_food`: 50 pts for `days_food >= 14`; scaled `(days_food / 14) * 50` if less; +50 pts if manual cooking available
- `_score_power`: 100 if battery_wh >= 1000 or generator_w >= 1500; 50 if either is present but below threshold; 0 otherwise
- `_score_heat`: 60 pts if heating source is grid-independent; +40 pts if spare blankets/sleeping bags present
- `_score_communication`: 50 pts for radio; +50 pts for phone power bank
- `_score_first_aid`: 40 pts for kit present; +35 pts for CPR trained; +25 pts if restock date within 2 years
- `_score_medications`: if no medications required → 100; else `min(100, (days_on_hand / 30) * 100)`
- `_score_misc`: 25 pts each for: pet food ≥ 7 days (or no pets), fuel ≥ 50%, cash > $0, documents backed up

**Severity mapping:** `critical` if score < 40; `warning` if 40 ≤ score < 70; `good` if score ≥ 70

**Overall score:** Weighted average — life-safety categories (`water`, `heat`, `medications`) have weight `2`; all others weight `1`. Result rounded to nearest integer.

**Raises:** `ValueError` for unrecognised `category` string.

**Dependencies:** `app/schemas/assessment.py` (Step 3.3), `app/schemas/households.py` (Step 3.2), `app/assessment_config/questions.py` (Step 4.2).

---

#### Step 5.3 — `app/services/llm_client.py`

**Purpose:** Thin wrapper around the `openai` SDK configured for OpenRouter.

**Key symbols:**

```python
class LLMParseError(Exception):
    """Raised when the LLM response cannot be parsed into the expected schema."""

def get_openrouter_client() -> openai.AsyncOpenAI:
    """Raises RuntimeError if OPENROUTER_API_KEY is not set."""

async def chat_completion(
    client: openai.AsyncOpenAI,
    prompt: str,
    response_format: type[BaseModel],
) -> BaseModel:
    """
    Calls chat completions with response_format={"type": "json_object"}.
    Parses response text with response_format.model_validate_json().
    Raises LLMParseError on ValidationError.
    """
```

**Configuration:** `base_url = "https://openrouter.ai/api/v1"`, `api_key = settings.openrouter_api_key`, model from `settings.openrouter_model`.

**Dependencies:** `app/config.py` (Step 1.2).

---

#### Step 5.4 — `app/services/search_client.py`

**Purpose:** Thin wrapper around the Tavily Python SDK.

**Key symbols:**

```python
def get_tavily_client() -> TavilyClient:
    """Raises RuntimeError if TAVILY_API_KEY is not set."""

async def search_retailer_links(
    client: TavilyClient,
    query: str,
    max_results: int = 3,
) -> list[RetailerLink]:
    """
    Calls tavily_client.search(query, max_results=max_results).
    Maps results to RetailerLink(title=r["title"], url=r["url"]).
    Returns empty list on any exception; logs WARNING.
    """
```

**Dependencies:** `app/config.py` (Step 1.2), `app/schemas/recommendations.py` (Step 3.4).

---

#### Step 5.5 — `app/services/recommendations.py`

**Purpose:** Orchestrates the full recommendation pipeline: build prompt → LLM call → parse → Tavily enrichment → DB persist.

**Key functions:**

```python
def build_llm_prompt(
    household: HouseholdSchema,
    gaps: list[CategoryScoreResult],
) -> str:
```

Prompt must include:
- Household: `display_name`, `city_region`, `adults`, `children`, `pets`
- For each gap: category name, score, severity, gap_summary
- Instruction to return JSON matching `LLMRecommendationResponse` schema (include the full schema as a JSON schema string in the prompt)
- Instruction to tailor recommendations to the household's location and size
- Instruction to include realistic estimated prices in USD

```python
async def generate_recommendations(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
    db: AsyncSession,
) -> list[RecommendationItem]:
```

Logic:
1. Filter `category_scores` to only `critical` and `warning` severity
2. If no gaps, return empty list immediately
3. Build prompt via `build_llm_prompt`
4. Call `chat_completion`; on `LLMParseError`, retry once; on second failure log ERROR and return `[]`
5. Call `enrich_with_retailer_links`
6. Persist each item to `recommendations` table (upsert by `assessment_id` + `product_name`)
7. Return list of `RecommendationItem`

```python
async def enrich_with_retailer_links(
    recommendations: list[RecommendationItem],
    city_region: str,
) -> list[RecommendationItem]:
```

```python
def filter_by_budget(
    recommendations: list[RecommendationItem],
    budget: float,
) -> list[RecommendationItem]:
```

Logic: sort by `priority` ascending; iterate accumulating `estimated_price_low`; set `affordable = True` while cumulative ≤ budget, then `False` for remainder. Return full list (never truncate).

**Dependencies:** `app/services/llm_client.py` (Step 5.3), `app/services/search_client.py` (Step 5.4), `app/schemas/` (Steps 3.2–3.4), `app/models/recommendation.py` (Step 2.5).

---

### Phase 6 — Routers

Create all FastAPI routers. Each file defines a `router = APIRouter(prefix=..., tags=[...])` and imports the dependencies and services it needs.

---

#### Step 6.1 — `app/routers/__init__.py`

**Purpose:** Empty package marker.

---

#### Step 6.2 — `app/routers/households.py`

**Purpose:** All household CRUD routes and the fake-login select/logout routes.

**Routes:**

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| GET | `/households/` | `list_households` | Render `households/index.html` with all profiles; redirect to `/households/new` if none exist |
| GET | `/households/new` | `new_household_form` | Render `households/new.html` empty form |
| POST | `/households/` | `create_household` | Validate `HouseholdCreate`; check ≤ 10 profiles; save; redirect to `/households/` |
| GET | `/households/{id}/edit` | `edit_household_form` | Render `households/edit.html` pre-filled |
| POST | `/households/{id}` | `update_household` | Validate `HouseholdUpdate`; save; redirect to `/households/` |
| DELETE | `/households/{id}` | `delete_household` | Delete ORM row (cascade deletes children); redirect to `/households/` |
| POST | `/households/{id}/select` | `select_household` | Set `request.session["household_id"] = id`; redirect to `/dashboard/` |
| POST | `/households/logout` | `logout` | Clear session; redirect to `/households/` |

**Error handling:** If form validation fails, re-render form with error messages (not 422 JSON).

**Dependencies:** `app/dependencies.py` (Step 1.4), `app/models/household.py` (Step 2.2), `app/schemas/households.py` (Step 3.2).

---

#### Step 6.3 — `app/routers/dashboard.py`

**Purpose:** The main per-household dashboard.

**Routes:**

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| GET | `/dashboard/` | `dashboard_home` | Require session; load household + most recent assessment (if any); render `dashboard/index.html` |

**Template context:** `household`, `latest_assessment` (or `None`), `latest_scores` (list), `overall_score`.

**Dependencies:** `app/dependencies.py` (Step 1.4), `require_household` dependency.

---

#### Step 6.4 — `app/routers/assessment.py`

**Purpose:** The multi-step wizard routes.

**Routes:**

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| POST | `/assessment/start` | `start_assessment` | Create `Assessment` row; redirect to `/assessment/step/1` |
| GET | `/assessment/step/{n}` | `get_step` | Render step `n` with pre-filled answers if available |
| POST | `/assessment/step/{n}` | `post_step` | Save answers for step `n`; if `n < 8` return HTMX partial for step `n+1`; if `n == 8` calculate scores, mark complete, redirect to `/results/{id}` |
| GET | `/assessment/resume` | `resume_assessment` | Find in-progress assessment; redirect to last unanswered step |

**Step determination logic:** Count which categories have at least one answer saved. The step number is determined by `CATEGORIES` order in `questions.py`.

**Score calculation on step 8 completion:** Call `calculate_category_score` for all 8 categories, persist `CategoryScore` rows, call `calculate_overall_score`, persist to `assessment.overall_score`, set `assessment.status = "complete"`, set `assessment.completed_at`.

**HTMX behaviour:** `POST /assessment/step/{n}` checks for `HX-Request` header; if present, returns `assessment/step.html` partial for step `n+1`; if not present (or final step), returns a full redirect.

**Dependencies:** `app/dependencies.py`, `app/services/scoring.py` (Step 5.2), `app/assessment_config/questions.py` (Step 4.2), all assessment models.

---

#### Step 6.5 — `app/routers/results.py`

**Purpose:** Results display and recommendation delivery.

**Routes:**

| Method | Path | Handler | Description |
|--------|------|---------|-------------|
| GET | `/results/{assessment_id}` | `results_page` | Load assessment + scores; check if recommendations exist in DB; if not, trigger `generate_recommendations` as background task; render `results/index.html` |
| GET | `/results/{assessment_id}/recommendations` | `get_recommendations` | Load recommendations from DB; apply no budget filter; return `results/recommendations.html` partial |
| POST | `/results/{assessment_id}/recommendations/filter` | `filter_recommendations` | Read `budget: float` from form body; call `filter_by_budget`; return `results/recommendations.html` partial |
| GET | `/results/{assessment_id}/recommendations/status` | `recommendation_status` | Return JSON `{"status": "pending" | "ready" | "error"}` based on DB row count |

**Background task:** Use FastAPI `BackgroundTasks` to run `generate_recommendations` without blocking the results page render.

**Dependencies:** `app/dependencies.py`, `app/services/recommendations.py` (Step 5.5), `app/services/scoring.py` (Step 5.2), all models.

---

### Phase 7 — Application Entry Point

---

#### Step 7.1 — `app/main.py`

**Purpose:** FastAPI app factory. Registers all routers, middleware, exception handlers, and static file serving.

**Key contents:**

```python
app = FastAPI(title="Great Storm Planner", debug=settings.debug)

# Session middleware
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret_key,
    session_cookie="gsp_session",
    max_age=86400 * 7,
)

# Mount static files (favicon)
app.mount("/static", StaticFiles(directory="app/static"), name="static")

# Register routers
app.include_router(households_router)
app.include_router(dashboard_router)
app.include_router(assessment_router)
app.include_router(results_router)

# Root redirect
@app.get("/")
async def root():
    return RedirectResponse("/households/")

# Global exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc): ...

@app.exception_handler(500)
async def internal_error_handler(request, exc): ...
```

**Jinja2 setup:** Configure `Jinja2Templates(directory="app/templates")` and inject as a dependency or global.

**Dependencies:** All routers (Steps 6.2–6.5), `app/config.py` (Step 1.2).

---

### Phase 8 — Templates

Create all Jinja2 HTML templates. Apply the dark storm-warning theme consistently.

**Theme constants (use as Tailwind classes throughout):**

| Element | Tailwind classes |
|---------|-----------------|
| Page background | `bg-[#1a1a2e]` |
| Primary text | `text-gray-100` |
| Card background | `bg-[#16213e]` |
| Border | `border-[#0f3460]` |
| Critical severity | `text-[#ff4444]` / `bg-red-900/30` |
| Warning severity | `text-[#ffaa00]` / `bg-yellow-900/30` |
| Good severity | `text-[#44ff88]` / `bg-green-900/30` |
| Button primary | `bg-blue-600 hover:bg-blue-500` |
| Focus ring | `focus:ring-2 focus:ring-blue-400` |

---

#### Step 8.1 — `app/static/favicon.ico`

**Purpose:** Lightning bolt / storm icon used in the browser tab.

**Note:** Use any free SVG lightning bolt icon, convert to `.ico`, and place here.

---

#### Step 8.2 — `app/templates/base.html`

**Purpose:** Base layout inherited by all full-page templates. Sets dark theme, loads HTMX and Tailwind CDN, renders nav.

**Blocks:** `title`, `content`, `extra_head`

**Nav includes:** App name with ⚡ icon, active household name (if session set), "Switch Household" link.

**HTMX:** `<script src="https://unpkg.com/htmx.org@2.0.0"></script>`

**Tailwind:** `<script src="https://cdn.tailwindcss.com"></script>` with custom colour config in `tailwind.config` JS block.

---

#### Step 8.3 — `app/templates/partials/nav.html`

**Purpose:** Navigation bar partial included in `base.html`.

---

#### Step 8.4 — `app/templates/partials/score_card.html`

**Purpose:** Reusable card component for a single category score. Accepts `score`, `severity`, `category_name`, `gap_summary`.

---

#### Step 8.5 — `app/templates/partials/recommendation_card.html`

**Purpose:** Reusable card for one recommendation. Accepts `recommendation` (`RecommendationItem`). Dims card if `affordable == False`.

---

#### Step 8.6 — `app/templates/households/index.html`

**Purpose:** Profile selection / fake-login screen. Shows all household cards with a "Select" button on each. Shows "Create New Household" button.

---

#### Step 8.7 — `app/templates/households/new.html`

**Purpose:** Create household form. Fields: display name, city/region, adults, children, pets. Shows inline validation errors.

---

#### Step 8.8 — `app/templates/households/edit.html`

**Purpose:** Edit household form. Pre-populated with existing values.

---

#### Step 8.9 — `app/templates/dashboard/index.html`

**Purpose:** Per-household dashboard. Shows household name, composition, latest assessment summary (overall score + category bars), and CTA buttons ("Start New Assessment", "Resume Assessment", "View Results").

---

#### Step 8.10 — `app/templates/assessment/step.html`

**Purpose:** Single wizard step template. Renders dynamically based on `category`, `questions`, `step_number`, `total_steps`, and `existing_answers`.

**Features:**
- Progress bar: `width: {step/total * 100}%`
- Each question renders its appropriate input type (number, select, checkbox, date)
- Form submitted via HTMX `hx-post` with `hx-target="#wizard-container"` to swap the next step in-place
- Pre-fills inputs from `existing_answers` if present

---

#### Step 8.11 — `app/templates/results/index.html`

**Purpose:** Full results page.

**Sections:**
1. Overall score gauge (large number, colour-coded)
2. Category score grid (uses `score_card.html` partial for each of 8 categories)
3. Budget input (`hx-post` to `/results/{id}/recommendations/filter`, `hx-trigger="change delay:500ms"`)
4. Recommendations container (`hx-get` to `/results/{id}/recommendations`, `hx-trigger="load"`) with loading spinner
5. "Re-take Assessment" button

---

#### Step 8.12 — `app/templates/results/recommendations.html`

**Purpose:** HTMX-swappable partial rendering the recommendation list. Includes warning banners if LLM or Tavily were unavailable.

---

#### Step 8.13 — `app/templates/errors/500.html`

**Purpose:** Styled 500 error page matching the dark theme.

---

### Phase 9 — Test Infrastructure

---

#### Step 9.1 — `tests/__init__.py`

**Purpose:** Empty package marker.

---

#### Step 9.2 — `tests/conftest.py`

**Purpose:** Shared pytest fixtures available to all test files.

**Key fixtures:**

```python
@pytest.fixture(scope="session")
def event_loop():
    """Override default event loop to use trio backend."""

@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Creates an in-memory SQLite database, runs all migrations,
    yields a session, then drops all tables.
    Uses DATABASE_URL = "sqlite+aiosqlite:///:memory:"
    """

@pytest.fixture
async def client(db_session) -> AsyncClient:
    """
    Returns an httpx AsyncClient wrapping the FastAPI app,
    with the get_db dependency overridden to use db_session.
    """

@pytest.fixture
def sample_household() -> dict:
    """Returns a dict of valid household form data."""

@pytest.fixture
async def created_household(client, sample_household) -> dict:
    """POSTs to /households/ and returns the created household ID."""

@pytest.fixture
def mock_openrouter():
    """
    Patches app.services.llm_client.chat_completion with AsyncMock
    returning a valid LLMRecommendationResponse.
    """

@pytest.fixture
def mock_tavily():
    """
    Patches app.services.search_client.search_retailer_links with AsyncMock
    returning two RetailerLink objects.
    """
```

**Dependencies:** All app modules, `pytest-asyncio`, `httpx`, `anyio`.

---

## 2. Unit Tests

Unit tests cover all pure functions. No database, no HTTP, no external APIs.

---

### `tests/unit/__init__.py`

Empty package marker.

---

### `tests/unit/test_scoring.py`

Tests `app.services.scoring.calculate_category_score` and `calculate_overall_score`.

**Setup:** Import functions directly. Build `HouseholdSchema` and `answers` dicts inline.

---

#### Water category

| Test function | What it verifies |
|---------------|-----------------|
| `test_water_full_score_exactly_at_threshold` | 4 L/person/day × 18 days × 2 adults → score == 100, severity `good` |
| `test_water_zero_litres_is_critical` | `water_litres_stored = 0` → score == 0, severity `critical` |
| `test_water_half_threshold_is_warning` | Exactly 50% of threshold → score == 50, severity `warning` |
| `test_water_exceeds_threshold_capped_at_100` | 2× the threshold → score == 100 |
| `test_water_includes_children_in_total` | 2 adults + 2 children → requires more water |
| `test_water_pets_count_half` | Pets count at 0.5 per pet in denominator |

---

#### Food category

| Test function | What it verifies |
|---------------|-----------------|
| `test_food_14_days_with_cooking_is_100` | 14 days + manual cooking → 100 |
| `test_food_14_days_no_cooking_is_50` | 14 days + no cooking → 50 |
| `test_food_7_days_with_cooking_is_75` | 7/14 × 50 + 50 (cooking) = 75 |
| `test_food_zero_days_is_critical` | 0 days → 0, `critical` |

---

#### Power category

| Test function | What it verifies |
|---------------|-----------------|
| `test_power_sufficient_battery_is_100` | battery_wh = 1000 → 100 |
| `test_power_sufficient_generator_is_100` | generator_w = 1500 → 100 |
| `test_power_below_threshold_battery_is_50` | battery_wh = 500 → 50 |
| `test_power_no_backup_is_critical` | battery_wh = 0, generator_w = 0 → 0, `critical` |

---

#### Heat category

| Test function | What it verifies |
|---------------|-----------------|
| `test_heat_independent_with_bedding_is_100` | grid-independent + blankets → 100 |
| `test_heat_grid_dependent_no_bedding_is_critical` | grid-dependent + no blankets → 0 |
| `test_heat_independent_no_bedding_is_60` | grid-independent + no blankets → 60 |

---

#### Communication category

| Test function | What it verifies |
|---------------|-----------------|
| `test_communication_both_is_100` | radio + phone bank → 100 |
| `test_communication_radio_only_is_50` | radio only → 50 |
| `test_communication_nothing_is_critical` | neither → 0 |

---

#### First Aid category

| Test function | What it verifies |
|---------------|-----------------|
| `test_first_aid_all_present_is_100` | kit + CPR + recent restock → 100 |
| `test_first_aid_kit_only_is_40` | kit present, rest absent → 40 |
| `test_first_aid_old_kit_no_cpr_points` | kit restocked > 2 years ago → no restock points |
| `test_first_aid_nothing_is_critical` | no kit → 0 |

---

#### Medications category

| Test function | What it verifies |
|---------------|-----------------|
| `test_medications_none_required_is_100` | `medications_required = False` → 100 |
| `test_medications_30_days_supply_is_100` | required + 30 days on hand → 100 |
| `test_medications_15_days_supply_is_50` | required + 15 days → 50 |
| `test_medications_zero_supply_is_critical` | required + 0 days → 0 |

---

#### Misc (Pet/Vehicle/Finance) category

| Test function | What it verifies |
|---------------|-----------------|
| `test_misc_all_good_is_100` | pet food ≥ 7, fuel ≥ 50%, cash > 0, docs backed up → 100 |
| `test_misc_no_pets_pet_food_points_awarded` | household.pets == 0 → pet food sub-score = 25 automatically |
| `test_misc_low_fuel_loses_points` | fuel < 50% → 0 for that sub-score |
| `test_misc_nothing_is_critical` | all zero/false → 0 |

---

#### Overall score

| Test function | What it verifies |
|---------------|-----------------|
| `test_overall_all_100_returns_100` | all categories = 100 → overall = 100 |
| `test_overall_all_0_returns_0` | all categories = 0 → overall = 0 |
| `test_overall_life_safety_double_weighted` | water/heat/meds = 0, others = 100 → overall is dragged down disproportionately vs non-life-safety at 0 |
| `test_overall_result_is_rounded_integer` | fractional intermediate result → returns int |

---

#### Miscellaneous scoring

| Test function | What it verifies |
|---------------|-----------------|
| `test_unknown_category_raises_value_error` | `calculate_category_score("unknown", ...)` raises `ValueError` |

---

### `tests/unit/test_recommendations_filter.py`

Tests `app.services.recommendations.filter_by_budget`.

**Setup:** Build a list of `RecommendationItem` objects with known `estimated_price_low` and `priority` values.

| Test function | What it verifies |
|---------------|-----------------|
| `test_filter_budget_covers_all` | Budget > sum of all prices → all `affordable = True` |
| `test_filter_budget_zero` | Budget = 0 → first item `affordable = False` (unless price is 0) |
| `test_filter_budget_cuts_mid_list` | Budget covers items 1–3 but not 4–5 → 1–3 `True`, 4–5 `False` |
| `test_filter_sorted_by_priority` | Out-of-order priorities are sorted before budget is applied |
| `test_filter_returns_full_list` | Never truncates — length unchanged |
| `test_filter_empty_list` | Empty input → empty output, no error |
| `test_filter_exact_budget` | Budget exactly equals cumulative cost of first N items → Nth is `True`, N+1th is `False` |

---

### `tests/unit/test_llm_prompt_builder.py`

Tests `app.services.recommendations.build_llm_prompt`.

**Setup:** Create `HouseholdSchema` and `CategoryScoreResult` list directly.

| Test function | What it verifies |
|---------------|-----------------|
| `test_prompt_contains_household_name` | `household.display_name` appears in output |
| `test_prompt_contains_city_region` | `household.city_region` appears in output |
| `test_prompt_contains_all_gap_categories` | Each gap's category name appears in output |
| `test_prompt_contains_gap_summaries` | Each gap's `gap_summary` appears in output |
| `test_prompt_contains_json_schema_instruction` | Output includes the word "JSON" and field names from `LLMRecommendationResponse` |
| `test_prompt_skips_good_categories` | Categories with `severity = "good"` should not appear as gaps |
| `test_prompt_includes_household_composition` | Adults/children/pets counts appear |

---

## 3. Integration Tests

Integration tests use `httpx.AsyncClient` with the FastAPI app and an in-memory SQLite database. All external API calls (OpenRouter, Tavily) are mocked.

---

### `tests/integration/__init__.py`

Empty package marker.

---

### `tests/integration/test_households_routes.py`

Tests all routes in `app/routers/households.py`.

| Test function | Scenario | Expected outcome |
|---------------|----------|-----------------|
| `test_get_households_no_profiles_redirects_to_new` | GET `/households/` with empty DB | 303 redirect to `/households/new` |
| `test_get_households_with_profiles` | GET `/households/` with 2 profiles in DB | 200, HTML contains both profile names |
| `test_post_create_household_valid` | POST `/households/` with valid data | 303 redirect to `/households/`, DB has 1 row |
| `test_post_create_household_invalid_missing_name` | POST with `display_name=""` | 422 or re-rendered form with error |
| `test_post_create_household_duplicate_name` | POST same `display_name` twice | Form error "name already taken" |
| `test_post_create_household_at_limit` | POST when 10 profiles already exist | 400 or form error "maximum reached" |
| `test_get_edit_household_form` | GET `/households/{id}/edit` | 200, form pre-filled with existing values |
| `test_post_update_household` | POST `/households/{id}` with changed city | 303 redirect, DB row updated |
| `test_delete_household` | DELETE `/households/{id}` | 303 redirect, DB row gone |
| `test_delete_household_cascades_assessment` | Delete household with existing assessment | Assessment row also deleted |
| `test_select_household_sets_session` | POST `/households/{id}/select` | 303 redirect to `/dashboard/`, session contains `household_id` |
| `test_logout_clears_session` | POST `/households/logout` after selecting | 303 redirect to `/households/`, session cleared |

---

### `tests/integration/test_assessment_routes.py`

Tests all routes in `app/routers/assessment.py`.

| Test function | Scenario | Expected outcome |
|---------------|----------|-----------------|
| `test_post_start_creates_assessment` | POST `/assessment/start` with session set | 303 redirect to `/assessment/step/1`, Assessment row in DB |
| `test_get_step_1_renders_water_category` | GET `/assessment/step/1` | 200, HTML contains "Water" |
| `test_get_step_8_renders_misc_category` | GET `/assessment/step/8` | 200, HTML contains financial/pet questions |
| `test_post_step_saves_answers` | POST step 1 with valid water answers | Answers persisted in `assessment_answers` table |
| `test_post_step_htmx_returns_partial` | POST step 1 with `HX-Request` header | 200 partial (not redirect) |
| `test_post_step_validates_numeric_bounds` | POST step 1 with `water_litres_stored = -1` | Form error, no DB write |
| `test_full_wizard_sequence` | POST all 8 steps in order | Assessment `status = "complete"`, 8 `CategoryScore` rows exist |
| `test_full_wizard_triggers_redirect_to_results` | POST step 8 | 303 redirect to `/results/{id}` |
| `test_resume_redirects_to_first_incomplete_step` | GET `/assessment/resume` after completing steps 1–3 | 303 redirect to `/assessment/step/4` |
| `test_step_prepopulates_existing_answers` | GET step 1 after already answering it | 200, HTML contains previous answer values |
| `test_cannot_access_assessment_without_session` | GET `/assessment/step/1` without session | 303 redirect to `/households/` |

---

### `tests/integration/test_results_routes.py`

Tests all routes in `app/routers/results.py`. Uses `mock_openrouter` and `mock_tavily` fixtures.

| Test function | Scenario | Expected outcome |
|---------------|----------|-----------------|
| `test_results_page_loads_complete_assessment` | GET `/results/{id}` for completed assessment | 200, HTML contains overall score |
| `test_results_page_incomplete_assessment_404` | GET `/results/{id}` for in-progress assessment | 404 or redirect |
| `test_results_page_triggers_background_recs` | GET `/results/{id}` with no cached recs | Background task fired; status endpoint returns `"pending"` immediately |
| `test_get_recommendations_returns_partial` | GET `/results/{id}/recommendations` with recs in DB | 200, HTML contains product names |
| `test_get_recommendations_empty_returns_no_gaps_message` | GET `/results/{id}/recommendations` with 0 recs | 200, HTML contains "no gaps" message |
| `test_post_filter_budget_marks_affordable` | POST `/results/{id}/recommendations/filter` with tight budget | Expensive items have `dimmed` CSS class |
| `test_post_filter_budget_zero_all_dimmed` | POST budget = 0 | All items are over-budget |
| `test_recommendation_status_pending` | GET status endpoint before recs generated | JSON `{"status": "pending"}` |
| `test_recommendation_status_ready` | GET status endpoint after recs in DB | JSON `{"status": "ready"}` |
| `test_results_page_llm_unavailable_shows_warning` | GET recommendations with OpenRouter mocked to raise | 200, HTML contains warning banner, no crash |
| `test_results_page_tavily_unavailable_shows_notice` | GET recommendations with Tavily mocked to raise | 200, HTML contains notice, recommendations present without links |

---

## 4. Functional Tests

Functional tests verify complete features from the user's perspective, mapped to acceptance criteria from `SPEC.md`. These run against the full app stack using `httpx.AsyncClient`.

---

### `tests/functional/__init__.py`

Empty package marker.

---

### `tests/functional/test_f01_household_management.py`

Maps to: **F-01** Household Profile Management

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac01_1_create_all_fields` | AC-01-1 | POST with name, city, adults=2, children=1, pets=1 → all fields saved |
| `test_ac01_2_max_10_profiles` | AC-01-2 | Create 10 profiles, attempt 11th → error response |
| `test_ac01_3_profile_selection_sets_session` | AC-01-3 | Select profile → session contains household_id, redirected to dashboard |
| `test_ac01_4_edit_all_fields` | AC-01-4 | Edit every field of an existing profile → all updated in DB |
| `test_ac01_5_delete_cascades` | AC-01-5 | Delete household → all assessments and answers removed |
| `test_ac01_6_active_profile_in_nav` | AC-01-6 | After selecting profile, every page includes household name in nav HTML |

---

### `tests/functional/test_f02_fake_login.py`

Maps to: **F-02** Fake Login / Profile Switcher

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac02_1_no_profiles_redirect_to_new` | AC-02-1 | GET `/` with empty DB → redirected to `/households/new` |
| `test_ac02_2_profiles_shown_as_cards` | AC-02-2 | With 3 profiles → GET `/households/` contains all 3 names |
| `test_ac02_3_select_sets_session_redirects` | AC-02-3 | POST select → session set, redirect to dashboard |
| `test_ac02_4_switch_household_clears_session` | AC-02-4 | POST logout → session empty, redirect to profile screen |
| `test_ac02_5_no_password_required` | AC-02-5 | POST select with no password field → succeeds |

---

### `tests/functional/test_f03_wizard.py`

Maps to: **F-03** Readiness Assessment Wizard

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac03_1_progress_bar_advances` | AC-03-1 | HTML on each step contains `step X of 8` |
| `test_ac03_2_input_types_correct` | AC-03-2 | Step 1 HTML contains `type="number"`; step 6 contains `type="checkbox"` |
| `test_ac03_3_htmx_post_saves_and_advances` | AC-03-3 | POST with `HX-Request` → answer saved, next step partial returned |
| `test_ac03_4_refresh_mid_wizard_resumes` | AC-03-4 | After completing steps 1–4 and GETting step 1 again → redirected to step 5 |
| `test_ac03_5_abandon_and_resume` | AC-03-5 | Start, fill steps 1–3, navigate away, return to dashboard, click resume → redirected to step 4 |
| `test_ac03_6_step_8_redirects_to_results` | AC-03-6 | POST step 8 → redirect to `/results/{id}` |
| `test_ac03_7_negative_numbers_rejected` | AC-03-7 | POST step 1 with `water_litres_stored = -5` → error |

---

### `tests/functional/test_f04_scoring.py`

Maps to: **F-04** Readiness Scoring Engine

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac04_1_score_is_pure` | AC-04-1 | Call `calculate_category_score` twice with same inputs → same output, no DB side effect |
| `test_ac04_2_severity_bands` | AC-04-2 | Score 0 → `critical`; score 50 → `warning`; score 90 → `good` |
| `test_ac04_3_overall_score_weighted` | AC-04-3 | Known input → known expected weighted average result |
| `test_ac04_4_scores_persisted_on_completion` | AC-04-4 | After completing wizard → 8 `CategoryScore` rows in DB |

---

### `tests/functional/test_f05_results_dashboard.py`

Maps to: **F-05** Results Dashboard

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac05_1_category_cards_shown` | AC-05-1 | Results page HTML contains all 8 category names with scores |
| `test_ac05_2_overall_gauge_shown` | AC-05-2 | Overall score number present in HTML |
| `test_ac05_3_recommendations_sorted_by_impact` | AC-05-3 | Recommendations returned with priority 1 before priority 2 |
| `test_ac05_4_recommendation_fields_present` | AC-05-4 | Each rec card contains product name, price range, and at least one retailer link |
| `test_ac05_5_budget_input_htmx_trigger` | AC-05-5 | Budget input has `hx-post` attribute pointing to filter endpoint |
| `test_ac05_6_over_budget_items_dimmed` | AC-05-6 | After budget filter, over-budget cards have dimmed CSS class |
| `test_ac05_7_retake_button_present` | AC-05-7 | "Re-take Assessment" link/button in HTML |
| `test_ac05_8_cached_recs_no_llm_call` | AC-05-8 | With recs in DB, OpenRouter mock is NOT called on second GET |

---

### `tests/functional/test_f06_llm_recommendations.py`

Maps to: **F-06** LLM Recommendation Engine

| Test function | Acceptance Criterion | Scenario |
|---------------|---------------------|----------|
| `test_ac06_1_only_non_good_categories` | AC-06-1 | Assessment with 6 `good` + 2 `critical` → LLM prompt contains only 2 categories |
| `test_ac06_2_prompt_contains_required_fields` | AC-06-2 | Inspect captured prompt: contains city_region, composition, gaps |
| `test_ac06_3_malformed_response_retried` | AC-06-3 | First LLM call returns invalid JSON → second call made; if second also fails → empty list |
| `test_ac06_4_tavily_called_per_product` | AC-06-4 | 3 recs generated → Tavily called 3 times with appropriate queries |
| `test_ac06_5_cached_recs_not_regenerated` | AC-06-5 | Recs exist in DB → `generate_recommendations` not called on second load |
| `test_ac06_6_openrouter_unavailable_no_crash` | AC-06-6 | OpenRouter raises → results page still renders with warning banner |
| `test_ac06_7_tavily_unavailable_no_crash` | AC-06-7 | Tavily raises → recs shown without retailer links, notice present |
| `test_ac06_8_model_from_env` | AC-06-8 | Set `OPENROUTER_MODEL=openai/gpt-4o` → client uses that model |

---

## 5. End-to-End Tests

End-to-end tests simulate a complete user workflow from first visit to viewing results. They run against the full app with an in-memory database. External APIs are mocked.

---

### `tests/e2e/__init__.py`

Empty package marker.

---

### `tests/e2e/test_complete_workflow.py`

**Setup / Teardown:**
- Fixture `e2e_client`: Creates a fresh in-memory DB, applies all Alembic migrations, creates an `httpx.AsyncClient` with session support, tears down after test.
- Patches `app.services.llm_client.chat_completion` to return 3 valid recommendations across 2 categories.
- Patches `app.services.search_client.search_retailer_links` to return 2 retailer links.

---

#### `test_first_time_user_full_workflow`

**Narrative:** A brand-new user visits the app, creates a household, completes the full 8-step assessment, and views personalised recommendations with a budget filter.

**Steps:**

1. `GET /` → expect 303 redirect to `/households/`
2. `GET /households/` → expect 303 redirect to `/households/new` (no profiles)
3. `GET /households/new` → expect 200 with create form
4. `POST /households/` with `{display_name: "Test Family", city_region: "Ottawa, Ontario", adults: 2, children: 1, pets: 1}` → expect 303 redirect to `/households/`
5. `GET /households/` → expect 200, "Test Family" card visible
6. `POST /households/1/select` → expect 303 redirect to `/dashboard/`
7. `GET /dashboard/` → expect 200, "Test Family" in nav, CTA to start assessment
8. `POST /assessment/start` → expect 303 redirect to `/assessment/step/1`
9. For steps 1–8: `POST /assessment/step/{n}` with valid answers for each category → expect 200 (HTMX partial) or 303 (final step)
10. After step 8: expect 303 redirect to `/results/{id}`
11. `GET /results/{id}` → expect 200, all 8 category scores visible, loading spinner or recommendations
12. `GET /results/{id}/recommendations/status` → poll until `"ready"` (max 5 retries in test)
13. `GET /results/{id}/recommendations` → expect 200, product names visible, retailer links present
14. `POST /results/{id}/recommendations/filter` with `budget=50` → expect 200, some items dimmed

**Assertions at the end:**
- Database contains 1 Household, 1 Assessment (status=`complete`), 8 AssessmentAnswer groups, 8 CategoryScore rows, ≥ 1 Recommendation row
- LLM mock was called exactly once
- Tavily mock was called once per generated recommendation

---

#### `test_returning_user_resumes_wizard`

**Narrative:** A user completes steps 1–4, navigates away, returns to the dashboard, and resumes from step 5.

**Steps:**

1. Create household and select it (reuse `created_household` fixture)
2. `POST /assessment/start`
3. POST steps 1–4 with valid answers
4. `GET /dashboard/` → expect "Resume Assessment" button
5. `GET /assessment/resume` → expect 303 redirect to `/assessment/step/5`
6. POST steps 5–8 to complete
7. `GET /results/{id}` → expect 200, assessment complete

---

#### `test_retake_assessment_prepopulates_answers`

**Narrative:** A user who has completed an assessment clicks "Re-take Assessment" and finds all previous answers pre-filled.

**Steps:**

1. Complete full first assessment
2. `POST /assessment/start` (starts new assessment)
3. `GET /assessment/step/1` → HTML contains previous water litre value

---

#### `test_external_api_failure_graceful_degradation`

**Narrative:** OpenRouter and Tavily both fail; the user still sees their scores and a friendly warning.

**Setup:** Override mocks to raise `Exception("network error")`.

**Steps:**

1. Complete full assessment
2. `GET /results/{id}` → expect 200
3. `GET /results/{id}/recommendations` → expect 200, warning banner in HTML, no unhandled traceback

---

## 6. How to Run the Application

### Prerequisites

- Docker Desktop ≥ 26.0 with Docker Compose v2 installed and running
- A `.env` file in the project root (copy `.env.example` and fill in real API keys)

### Virtual Environment Setup (for running tests locally, without Docker)

```bash
# 1. Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Create virtual environment with Python 3.12
uv venv .venv --python 3.12

# 3. Activate the virtual environment
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows PowerShell

# 4. Install all dependencies (runtime + dev)
uv pip install -e ".[dev]"

# 5. Create data directory if it doesn't exist
mkdir -p data

# 6. Set environment variables for local dev (or export from your .env)
export DATABASE_URL="sqlite+aiosqlite:///./data/great_storm.db"
export OPENROUTER_API_KEY="sk-or-your-key"
export TAVILY_API_KEY="tvly-your-key"
export SESSION_SECRET_KEY="local-dev-secret"

# 7. Run database migrations
alembic upgrade head
```

### Running the Application

#### Option A — Docker Compose (recommended)

```bash
# Build and start
docker compose up --build

# App available at http://localhost:8000
# Logs stream to terminal

# Stop
docker compose down

# Rebuild after changing dependencies
docker compose up --build --force-recreate

# View logs without attaching
docker compose logs -f
```

#### Option B — Local (after venv setup above)

```bash
uvicorn app.main:app --reload --port 8000
```

App available at **http://localhost:8000**.

### Expected Output When Running Successfully

```
INFO:     Started server process [1]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

Navigating to `http://localhost:8000` should redirect to `http://localhost:8000/households/new` on a fresh database.

### Running Each Test Suite

All test commands assume the virtual environment is active and you are in the project root.

```bash
# ── All tests ──────────────────────────────────────────────────────────────
pytest

# ── Unit tests only ────────────────────────────────────────────────────────
pytest tests/unit/ -v

# ── Integration tests only ─────────────────────────────────────────────────
pytest tests/integration/ -v

# ── Functional tests only ──────────────────────────────────────────────────
pytest tests/functional/ -v

# ── End-to-end tests only ──────────────────────────────────────────────────
pytest tests/e2e/ -v

# ── With coverage report (terminal) ────────────────────────────────────────
pytest --cov=app --cov-report=term-missing

# ── With HTML coverage report ──────────────────────────────────────────────
pytest --cov=app --cov-report=html
# Open htmlcov/index.html in browser

# ── Run a specific test file ────────────────────────────────────────────────
pytest tests/unit/test_scoring.py -v

# ── Run a specific test function ───────────────────────────────────────────
pytest tests/unit/test_scoring.py::test_water_full_score_exactly_at_threshold -v

# ── Run linter ─────────────────────────────────────────────────────────────
ruff check .

# ── Auto-fix lint issues ───────────────────────────────────────────────────
ruff check . --fix
```

### Expected Test Output When Everything Is Passing

```
============================= test session starts ==============================
platform darwin -- Python 3.12.x, pytest-8.x.x
collected XX items

tests/unit/test_scoring.py ..........................................  [ 45%]
tests/unit/test_recommendations_filter.py ..............          [ 60%]
tests/unit/test_llm_prompt_builder.py .......                     [ 68%]
tests/integration/test_households_routes.py ............          [ 80%]
tests/integration/test_assessment_routes.py ...........           [ 90%]
tests/integration/test_results_routes.py ...........              [ 99%]
tests/e2e/test_complete_workflow.py ....                          [100%]

---------- coverage: platform darwin, python 3.12 ----------
Name                                    Stmts   Miss  Cover
-----------------------------------------------------------
app/services/scoring.py                   120      8    93%
app/services/recommendations.py            85     12    86%
...
TOTAL                                     640     74    88%

============================== XX passed in X.XXs ==============================
```

### Running Database Migrations

```bash
# Apply all pending migrations
alembic upgrade head

# Generate a new migration after changing ORM models
alembic revision --autogenerate -m "describe_your_change"

# Roll back one migration
alembic downgrade -1

# View migration history
alembic history --verbose

# Inside Docker
docker compose run --rm app alembic upgrade head
docker compose run --rm app alembic revision --autogenerate -m "describe_change"
```

---

*End of plan.*
