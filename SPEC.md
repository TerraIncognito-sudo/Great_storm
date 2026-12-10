# Great Storm Planner — Application Specification

> **Purpose:** A locally-hosted web application that guides a household through a structured readiness assessment for extended power outage scenarios, scores their preparedness by category, and uses an LLM + live search to generate prioritised, budget-aware purchasing recommendations that close identified gaps.

---

## Table of Contents

1. [Application Overview](#1-application-overview)
2. [Feature List & Acceptance Criteria](#2-feature-list--acceptance-criteria)
3. [Technology Stack](#3-technology-stack)
4. [Data Model](#4-data-model)
5. [API & Function Signatures](#5-api--function-signatures)
6. [Virtual Environment & Setup](#6-virtual-environment--setup)
7. [Directory & File Structure](#7-directory--file-structure)
8. [Error Handling Philosophy](#8-error-handling-philosophy)
9. [Testing Requirements](#9-testing-requirements)
10. [Running the Application Locally](#10-running-the-application-locally)

---

## 1. Application Overview

**Name:** Great Storm Planner

**One-sentence purpose:** Help households assess their readiness for an extended power outage and receive actionable, budget-aware purchasing recommendations to close any gaps.

### Scope

- Single-household prototype; authentication is a fake profile-switcher (a placeholder for real auth in a future version).
- Runs locally via Docker Compose; no cloud deployment required for the prototype.
- Uses OpenRouter (configurable model, default `anthropic/claude-sonnet-4-5`) for LLM-generated recommendations.
- Uses Tavily Search API (generous free tier) to surface real retailer links for each recommendation.
- All assessment data persists in an SQLite database.

### Non-Goals (prototype)

- Real user authentication or passwords.
- Multi-household / multi-tenant support.
- Mobile-native app.
- Payment processing.

---

## 2. Feature List & Acceptance Criteria

### F-01 · Household Profile Management

**Description:** Create and manage named household profiles. Each profile stores the household composition and location context used throughout the assessment and recommendation engine.

**Acceptance Criteria:**
- AC-01-1: A user can create a new household profile by providing a display name, city/region, number of adults, number of children, and number of pets.
- AC-01-2: Up to 10 profiles can exist simultaneously (prototype limit).
- AC-01-3: Profiles are listed on the home/login screen; selecting one sets it as the active session profile.
- AC-01-4: A user can edit any field of an existing profile.
- AC-01-5: A user can delete a profile; all associated assessment data is cascade-deleted.
- AC-01-6: The active profile name is visible in the top navigation on every page.

---

### F-02 · Fake Login / Profile Switcher

**Description:** A simple profile-selection screen that acts as the application's entry point, standing in for real authentication.

**Acceptance Criteria:**
- AC-02-1: On first visit (no profiles exist), the user is redirected to a "Create your first household" form.
- AC-02-2: When profiles exist, the home screen shows all profiles as clickable cards.
- AC-02-3: Clicking a profile card sets a server-side session cookie containing the profile ID; the user is redirected to their dashboard.
- AC-02-4: A "Switch Household" link in the nav clears the session and returns to the profile selection screen.
- AC-02-5: No password, email, or token is required.

---

### F-03 · Readiness Assessment Wizard

**Description:** A multi-step wizard that asks the user questions across eight preparedness categories. Progress is auto-saved after each step.

**Categories and questions:**

| # | Category | Key Questions |
|---|----------|---------------|
| 1 | Water Supply | Litres stored, days covered, filtration method |
| 2 | Food Supply | Days of non-perishable food, manual cooking method available |
| 3 | Power Backup | Battery banks (capacity in Wh), generator (wattage), solar panels (Y/N) |
| 4 | Heat & Warmth | Heating source independence from grid, spare blankets/sleeping bags, cold-weather clothing |
| 5 | Communication | Battery/hand-crank radio (Y/N), power bank for phones (Y/N), days of phone charge available |
| 6 | First Aid | First aid kit present (Y/N), any household member CPR trained (Y/N), kit last restocked date |
| 7 | Medications & Medical Devices | Any required medications (Y/N), days of supply on hand, medical device that requires power (Y/N) |
| 8 | Pet, Vehicle & Financial Readiness | Pet food days on hand (if pets > 0), vehicle fuel level (% full), cash on hand ($), critical documents backed up (Y/N) |

**Acceptance Criteria:**
- AC-03-1: The wizard displays one category per step with a progress bar showing current step / total steps.
- AC-03-2: Each step renders a form with appropriate input types (number spinners, toggles/checkboxes, date pickers).
- AC-03-3: Answers are submitted via HTMX POST to the server; the server saves them and returns the next step partial.
- AC-03-4: If the user refreshes mid-wizard, they resume from the last completed step (not from the beginning).
- AC-03-5: The wizard can be abandoned and resumed later from the dashboard.
- AC-03-6: Completing the final step triggers score calculation and redirects to the Results page.
- AC-03-7: All numeric inputs have sensible minimum/maximum bounds validated server-side.

---

### F-04 · Readiness Scoring Engine

**Description:** Calculates a readiness score per category and an overall score based on submitted answers, household composition, and location-adjusted thresholds.

**Scoring rules (defaults; tunable via constants):**

| Category | Full Score Threshold | Scoring Logic |
|----------|---------------------|---------------|
| Water | 72 L/person or 4 L/person/day × 18 days | Linear scale 0–100 |
| Food | 14 days non-perishable + manual cooking | 50 pts food, 50 pts cooking |
| Power | ≥ 1000 Wh backup OR generator ≥ 1500 W | Tiered |
| Heat | Grid-independent + spare bedding | 60 pts source, 40 pts bedding |
| Communication | Radio + phone power bank | 50 pts each |
| First Aid | Kit present + CPR + restocked within 2 yrs | Weighted sum |
| Medications | 0 required = 100; else days_on_hand / 30 × 100 | Capped at 100 |
| Pet/Vehicle/Finance | Composite of 4 sub-items, 25 pts each | Sum |

**Overall score:** Weighted average. Categories with life-safety relevance (Water, Heat, Medications) carry double weight.

**Acceptance Criteria:**
- AC-04-1: Score calculation is a pure function with no side effects, fully unit-testable.
- AC-04-2: Each category returns a score 0–100 and a severity level: `critical` (0–39), `warning` (40–69), `good` (70–100).
- AC-04-3: The overall score is a weighted average as described above, rounded to the nearest integer.
- AC-04-4: Score is recalculated and persisted every time the assessment is saved.

---

### F-05 · Results Dashboard

**Description:** Displays per-category scores, the overall score, and the prioritised action/recommendation list.

**Acceptance Criteria:**
- AC-05-1: Each category is shown as a card with its score, severity colour (red/amber/green), and a one-line summary of what is missing.
- AC-05-2: An overall score gauge (numeric + colour arc) is shown at the top.
- AC-05-3: A "Recommendations" section lists all gap-items sorted by impact (highest impact first).
- AC-05-4: Each recommendation shows: item name, estimated price range, impact on score if purchased, and retailer links (from search API).
- AC-05-5: A budget input field (dollar amount) is shown above the recommendations list; changing the value triggers an HTMX request that re-fetches and re-renders the filtered/ranked recommendation list in real-time.
- AC-05-6: Recommendations whose estimated cost exceeds the remaining budget are visually dimmed but still visible.
- AC-05-7: The user can click "Re-take Assessment" to start a new wizard run (previous answers pre-populated).
- AC-05-8: The dashboard loads in under 3 seconds for cached recommendations; LLM generation is triggered asynchronously with a loading spinner if not yet cached.

---

### F-06 · LLM Recommendation Engine

**Description:** Calls OpenRouter with the household's gap data to generate structured product recommendations, then enriches each with retailer links via Tavily.

**Acceptance Criteria:**
- AC-06-1: Recommendations are only generated for categories with a severity of `critical` or `warning`.
- AC-06-2: The LLM prompt includes: household composition, city/region, identified gaps, and an instruction to return JSON conforming to the `Recommendation` schema.
- AC-06-3: The LLM response is validated against the `Recommendation` schema; malformed responses are retried once then logged and skipped.
- AC-06-4: Each recommendation is enriched with up to 3 retailer links from Tavily, searched as `"{product name} buy {city}"`.
- AC-06-5: Generated recommendations are cached in the database per assessment run; they are not regenerated on page refresh unless the assessment changes.
- AC-06-6: If the OpenRouter API is unavailable, the app displays a warning and shows unlinked recommendations without crashing.
- AC-06-7: If Tavily is unavailable, recommendations are shown without retailer links and a notice is displayed.
- AC-06-8: The OpenRouter model is read from the environment variable `OPENROUTER_MODEL`; default is `anthropic/claude-sonnet-4-5`.

---

### F-07 · Dark Storm-Warning UI Theme

**Description:** A consistent, high-contrast dark visual theme applied across all pages.

**Acceptance Criteria:**
- AC-07-1: Background is dark charcoal (`#1a1a2e` or similar); primary text is near-white.
- AC-07-2: Severity colours: `critical` = `#ff4444`, `warning` = `#ffaa00`, `good` = `#44ff88`.
- AC-07-3: All interactive elements have a visible focus ring for keyboard accessibility.
- AC-07-4: The layout is responsive down to 375 px viewport width (iPhone SE).
- AC-07-5: A storm/lightning icon is used in the page title / favicon.
- AC-07-6: Tailwind CSS utility classes are used for all styling (no separate CSS files except for a single base stylesheet that sets the dark background and font).

---

## 3. Technology Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Python | 3.12 |
| Web framework | FastAPI | 0.115.x |
| ASGI server | Uvicorn | 0.30.x |
| Templating | Jinja2 | 3.1.x |
| Dynamic HTML | HTMX | 2.0.x (CDN) |
| CSS framework | Tailwind CSS | 3.4.x (CDN Play CDN for prototype) |
| Database ORM | SQLAlchemy | 2.0.x |
| Database | SQLite | (bundled with Python) |
| DB migrations | Alembic | 1.13.x |
| Session handling | Starlette sessions (itsdangerous) | via FastAPI |
| LLM client | openai Python SDK (OpenRouter-compatible) | 1.x |
| Search API | Tavily Python SDK | 0.3.x |
| Data validation | Pydantic | 2.x |
| Dependency management | uv | 0.4.x |
| Containerisation | Docker + Docker Compose | Docker 26.x, Compose v2 |
| Testing | pytest + httpx | pytest 8.x, httpx 0.27.x |
| Test async | anyio[trio] | 4.x |
| Linting | ruff | 0.5.x |

> **Note on Tailwind:** The Play CDN is used for prototype simplicity. For production, replace with a build step (`npx tailwindcss`).

> **Note on OpenRouter:** The `openai` SDK is fully compatible with OpenRouter by setting `base_url="https://openrouter.ai/api/v1"` and using the OpenRouter API key.

---

## 4. Data Model

All tables are defined using SQLAlchemy 2.0 declarative models. The database file is `./data/great_storm.db` (mounted as a Docker volume).

---

### 4.1 `households`

Stores each fake-login profile.

| Column | Type | Constraints | Description |
|--------|------|------------|-------------|
| `id` | `Integer` | PK, autoincrement | |
| `display_name` | `String(100)` | NOT NULL, UNIQUE | e.g. "The Smiths" |
| `city_region` | `String(200)` | NOT NULL | e.g. "Ottawa, Ontario, Canada" |
| `adults` | `Integer` | NOT NULL, default 1, min 1 | Number of adults |
| `children` | `Integer` | NOT NULL, default 0, min 0 | Number of children |
| `pets` | `Integer` | NOT NULL, default 0, min 0 | Number of pets |
| `created_at` | `DateTime` | NOT NULL, default now | |
| `updated_at` | `DateTime` | NOT NULL, default now, on update now | |

---

### 4.2 `assessments`

One row per assessment run per household. A new row is created each time the user starts the wizard; the most recent one is "active".

| Column | Type | Constraints | Description |
|--------|------|------------|-------------|
| `id` | `Integer` | PK, autoincrement | |
| `household_id` | `Integer` | FK → households.id, NOT NULL | |
| `status` | `String(20)` | NOT NULL, default `'in_progress'` | `in_progress`, `complete` |
| `overall_score` | `Float` | nullable | Calculated on completion |
| `created_at` | `DateTime` | NOT NULL, default now | |
| `completed_at` | `DateTime` | nullable | Set when wizard finishes |

---

### 4.3 `assessment_answers`

Stores each individual answer. One row per question per assessment.

| Column | Type | Constraints | Description |
|--------|------|------------|-------------|
| `id` | `Integer` | PK, autoincrement | |
| `assessment_id` | `Integer` | FK → assessments.id, NOT NULL | |
| `category` | `String(50)` | NOT NULL | e.g. `water`, `food`, `power` |
| `question_key` | `String(100)` | NOT NULL | e.g. `water_litres_stored` |
| `answer_value` | `String(500)` | NOT NULL | JSON-serialised value (number, bool, string, date) |
| `updated_at` | `DateTime` | NOT NULL, default now, on update now | |

Unique constraint: `(assessment_id, question_key)`.

---

### 4.4 `category_scores`

Stores calculated per-category scores for a completed assessment.

| Column | Type | Constraints | Description |
|--------|------|------------|-------------|
| `id` | `Integer` | PK, autoincrement | |
| `assessment_id` | `Integer` | FK → assessments.id, NOT NULL | |
| `category` | `String(50)` | NOT NULL | |
| `score` | `Float` | NOT NULL | 0.0 – 100.0 |
| `severity` | `String(10)` | NOT NULL | `critical`, `warning`, `good` |
| `gap_summary` | `String(500)` | nullable | One-line human-readable gap |

Unique constraint: `(assessment_id, category)`.

---

### 4.5 `recommendations`

Stores LLM-generated and search-enriched recommendations for an assessment.

| Column | Type | Constraints | Description |
|--------|------|------------|-------------|
| `id` | `Integer` | PK, autoincrement | |
| `assessment_id` | `Integer` | FK → assessments.id, NOT NULL | |
| `category` | `String(50)` | NOT NULL | |
| `product_name` | `String(200)` | NOT NULL | |
| `description` | `Text` | NOT NULL | LLM-generated rationale |
| `estimated_price_low` | `Float` | NOT NULL | Lower bound in USD |
| `estimated_price_high` | `Float` | NOT NULL | Upper bound in USD |
| `impact_score_delta` | `Float` | NOT NULL | Estimated score improvement |
| `priority` | `Integer` | NOT NULL | 1 = highest; assigned by LLM |
| `retailer_links` | `Text` | nullable | JSON array of `{title, url}` |
| `created_at` | `DateTime` | NOT NULL, default now | |

---

## 5. API & Function Signatures

### 5.1 FastAPI Route Summary

All routes return HTML partials (for HTMX requests) or full Jinja2 pages. Routes are grouped by router prefix.

---

#### Households Router — `/households`

```python
GET  /                          → households/index.html   # Profile selection screen
GET  /new                       → households/new.html     # Create household form
POST /                          → redirect /households    # Save new household
GET  /{household_id}/edit       → households/edit.html    # Edit form
POST /{household_id}            → redirect /households    # Save edits
DELETE /{household_id}          → redirect /households    # Delete household + cascade
POST /{household_id}/select     → redirect /dashboard     # Set session, redirect to dashboard
POST /logout                    → redirect /households    # Clear session
```

---

#### Dashboard Router — `/dashboard`

```python
GET  /                          → dashboard/index.html    # Active household dashboard; shows last assessment summary or CTA to start
```

---

#### Assessment Router — `/assessment`

```python
POST /start                     → redirect /assessment/step/1    # Create new assessment row, redirect to step 1
GET  /step/{step_number}        → assessment/step.html           # Render wizard step (1–8)
POST /step/{step_number}        → (HTMX partial OR redirect)     # Save answers for step; return next step partial or redirect to results
GET  /resume                    → redirect /assessment/step/{n}  # Redirect to last incomplete step
```

---

#### Results Router — `/results`

```python
GET  /{assessment_id}                           → results/index.html      # Full results page; triggers async recommendation generation if not cached
GET  /{assessment_id}/recommendations           → results/recommendations.html  # HTMX partial; re-renders recommendation list
POST /{assessment_id}/recommendations/filter    → results/recommendations.html  # HTMX partial; re-renders with budget filter applied (body: {budget: float})
GET  /{assessment_id}/recommendations/status    → JSON {status: "pending"|"ready"|"error"}  # Polling endpoint for loading spinner
```

---

### 5.2 Key Internal Function Signatures

Located in `app/services/`.

---

#### `scoring.py`

```python
def calculate_category_score(
    category: str,
    answers: dict[str, Any],
    household: HouseholdSchema,
) -> CategoryScoreResult:
    """
    Pure function. Returns CategoryScoreResult with score (0.0–100.0),
    severity ('critical'|'warning'|'good'), and gap_summary string.
    Raises ValueError if category is unrecognised.
    """

def calculate_overall_score(
    category_scores: list[CategoryScoreResult],
) -> float:
    """
    Pure function. Computes weighted average with life-safety categories
    (water, heat, medications) at double weight. Returns 0.0–100.0.
    """
```

---

#### `recommendations.py`

```python
async def generate_recommendations(
    assessment_id: int,
    household: HouseholdSchema,
    category_scores: list[CategoryScoreResult],
    db: AsyncSession,
) -> list[RecommendationSchema]:
    """
    Orchestrates: build LLM prompt → call OpenRouter → validate JSON response
    → enrich with Tavily links → persist to DB → return list.
    Skips categories with severity 'good'. Retries LLM once on parse failure.
    """

def build_llm_prompt(
    household: HouseholdSchema,
    gaps: list[CategoryScoreResult],
) -> str:
    """
    Returns the full system+user prompt string sent to the LLM.
    Includes household composition, city/region, gap summaries, and
    JSON schema instructions.
    """

async def enrich_with_retailer_links(
    recommendations: list[RecommendationSchema],
    city_region: str,
) -> list[RecommendationSchema]:
    """
    For each recommendation, calls Tavily with '{product_name} buy {city_region}'.
    Attaches up to 3 results as retailer_links. Returns enriched list.
    Silently skips on Tavily error (links remain empty list).
    """

def filter_by_budget(
    recommendations: list[RecommendationSchema],
    budget: float,
) -> list[RecommendationSchema]:
    """
    Pure function. Sorts recommendations by priority ascending.
    Marks each as 'affordable' or 'over_budget' based on cumulative
    estimated_price_low against budget. Returns full list (not truncated).
    """
```

---

#### `llm_client.py`

```python
def get_openrouter_client() -> openai.AsyncOpenAI:
    """
    Returns a configured AsyncOpenAI client pointed at OpenRouter.
    Reads OPENROUTER_API_KEY and OPENROUTER_MODEL from environment.
    Raises RuntimeError if OPENROUTER_API_KEY is missing.
    """

async def chat_completion(
    client: openai.AsyncOpenAI,
    prompt: str,
    response_format: type[BaseModel],
) -> BaseModel:
    """
    Calls the OpenRouter chat completion endpoint with JSON mode.
    Parses and validates response against response_format (a Pydantic model).
    Raises LLMParseError on validation failure.
    """
```

---

#### `search_client.py`

```python
def get_tavily_client() -> TavilyClient:
    """
    Returns a configured Tavily client.
    Reads TAVILY_API_KEY from environment.
    Raises RuntimeError if TAVILY_API_KEY is missing.
    """

async def search_retailer_links(
    client: TavilyClient,
    query: str,
    max_results: int = 3,
) -> list[RetailerLink]:
    """
    Performs a Tavily search. Returns list of RetailerLink(title, url).
    Returns empty list on any exception (network error, rate limit, etc).
    """
```

---

### 5.3 Pydantic Schemas

Located in `app/schemas/`.

```python
# households.py
class HouseholdCreate(BaseModel):
    display_name: str
    city_region: str
    adults: int = Field(ge=1)
    children: int = Field(ge=0)
    pets: int = Field(ge=0)

class HouseholdSchema(HouseholdCreate):
    id: int
    created_at: datetime
    updated_at: datetime

# assessment.py
class AssessmentAnswerCreate(BaseModel):
    category: str
    question_key: str
    answer_value: str  # JSON-serialised

class CategoryScoreResult(BaseModel):
    category: str
    score: float
    severity: Literal["critical", "warning", "good"]
    gap_summary: str | None

# recommendations.py
class RetailerLink(BaseModel):
    title: str
    url: str

class RecommendationItem(BaseModel):
    category: str
    product_name: str
    description: str
    estimated_price_low: float
    estimated_price_high: float
    impact_score_delta: float
    priority: int
    retailer_links: list[RetailerLink] = []
    affordable: bool = True  # Set by filter_by_budget

class LLMRecommendationResponse(BaseModel):
    recommendations: list[RecommendationItem]
```

---

## 6. Virtual Environment & Setup

### Prerequisites

- Docker Desktop ≥ 26.0 and Docker Compose v2 installed
- (For local dev without Docker) Python 3.12 and `uv` ≥ 0.4

### Environment Variables

Create a `.env` file in the project root (never commit this file):

```env
# Required
OPENROUTER_API_KEY=sk-or-...
TAVILY_API_KEY=tvly-...

# Optional
OPENROUTER_MODEL=anthropic/claude-sonnet-4-5
SESSION_SECRET_KEY=change-me-to-a-random-32-char-string
DATABASE_URL=sqlite:///./data/great_storm.db
DEBUG=true
```

### Local Dev Setup (without Docker)

```bash
# Install uv if not present
curl -LsSf https://astral.sh/uv/install.sh | sh

# Create and activate virtual environment
uv venv .venv --python 3.12
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# Install dependencies
uv pip install -e ".[dev]"

# Run database migrations
alembic upgrade head

# Start the development server
uvicorn app.main:app --reload --port 8000
```

---

## 7. Directory & File Structure

```
great-storm-planner/
├── .env                          # Local secrets (gitignored)
├── .env.example                  # Template for .env
├── .gitignore
├── SPEC.md                       # This file
├── README.md
├── pyproject.toml                # uv/pip project config, dependencies, ruff config
├── alembic.ini
├── docker-compose.yml
├── Dockerfile
├── data/                         # SQLite DB file (Docker volume mount, gitignored)
│   └── .gitkeep
├── migrations/                   # Alembic migration scripts
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       └── 0001_initial_schema.py
├── app/
│   ├── __init__.py
│   ├── main.py                   # FastAPI app factory, router registration, middleware
│   ├── config.py                 # Settings (pydantic-settings BaseSettings)
│   ├── database.py               # SQLAlchemy engine, session factory, Base
│   ├── dependencies.py           # FastAPI dependency injectors (get_db, get_session, require_household)
│   ├── models/
│   │   ├── __init__.py
│   │   ├── household.py          # Household ORM model
│   │   ├── assessment.py         # Assessment + AssessmentAnswer ORM models
│   │   ├── score.py              # CategoryScore ORM model
│   │   └── recommendation.py    # Recommendation ORM model
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── households.py
│   │   ├── assessment.py
│   │   └── recommendations.py
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── households.py
│   │   ├── dashboard.py
│   │   ├── assessment.py
│   │   └── results.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── scoring.py            # Score calculation logic
│   │   ├── recommendations.py   # Orchestration: LLM + search
│   │   ├── llm_client.py        # OpenRouter client wrapper
│   │   └── search_client.py     # Tavily client wrapper
│   ├── assessment_config/
│   │   ├── __init__.py
│   │   └── questions.py          # Question definitions, keys, input types, scoring thresholds
│   └── templates/
│       ├── base.html             # Base layout: dark theme, nav, HTMX script tag
│       ├── partials/
│       │   ├── nav.html
│       │   ├── score_card.html
│       │   └── recommendation_card.html
│       ├── households/
│       │   ├── index.html
│       │   ├── new.html
│       │   └── edit.html
│       ├── dashboard/
│       │   └── index.html
│       ├── assessment/
│       │   └── step.html
│       └── results/
│           ├── index.html
│           └── recommendations.html
└── tests/
    ├── __init__.py
    ├── conftest.py               # Shared fixtures: test DB, test client, sample data
    ├── unit/
    │   ├── __init__.py
    │   ├── test_scoring.py
    │   ├── test_recommendations_filter.py
    │   └── test_llm_prompt_builder.py
    ├── integration/
    │   ├── __init__.py
    │   ├── test_households_routes.py
    │   ├── test_assessment_routes.py
    │   └── test_results_routes.py
    ├── functional/
    │   ├── __init__.py
    │   ├── test_f01_household_management.py
    │   ├── test_f02_fake_login.py
    │   ├── test_f03_wizard.py
    │   ├── test_f04_scoring.py
    │   ├── test_f05_results_dashboard.py
    │   └── test_f06_llm_recommendations.py
    └── e2e/
        ├── __init__.py
        └── test_complete_workflow.py
```

---

## 8. Error Handling Philosophy

### Principle: Fail Gracefully at External Boundaries, Strictly Internally

1. **External API failures (OpenRouter, Tavily) are non-fatal.** The app must render the results page even if the LLM or search API is unavailable. Display a contextual warning banner; never show a 500 page because of a third-party failure.

2. **User input errors return form re-renders with inline validation messages** (HTTP 422 → Jinja2 form partial with error state), never bare JSON error responses. The user sees what went wrong in context.

3. **Database errors are fatal and bubble to a 500 handler.** The app renders a styled `500.html` error page with a generic message. The full traceback is logged to stdout (captured by Docker).

4. **LLM response parse failures trigger one automatic retry** with the same prompt. After the second failure, the error is logged, the recommendation row is skipped, and the results page renders without that item.

5. **Session missing / invalid household_id** redirects silently to the profile selection screen (HTTP 303). No error page is shown.

6. **All exceptions are logged** using Python's standard `logging` module at the appropriate level (`WARNING` for handled external errors, `ERROR` for unexpected ones). Log format: `%(asctime)s %(levelname)s %(name)s: %(message)s`.

7. **No bare `except Exception` blocks** except at the top-level FastAPI exception handler. All `except` clauses catch the most specific exception type available.

8. **Pydantic validation errors from incoming form data** are caught by FastAPI's built-in exception handler and re-raised as form-level errors (not 422 JSON responses) by overriding the `RequestValidationError` handler.

---

## 9. Testing Requirements

### Philosophy

The prototype is a business-logic-heavy app with external API dependencies. Tests should protect the scoring engine and recommendation pipeline without requiring live API calls. External services are always mocked.

### Unit Tests (`tests/unit/`)

Cover all pure functions with no I/O:

| Test File | What It Tests |
|-----------|--------------|
| `test_scoring.py` | `calculate_category_score` for all 8 categories across all severity bands; `calculate_overall_score` with various combinations |
| `test_recommendations_filter.py` | `filter_by_budget` with budgets that cut at different points in the list |
| `test_llm_prompt_builder.py` | `build_llm_prompt` output contains required household fields and gap summaries |

**Minimum coverage target:** 90% line coverage on `app/services/scoring.py`.

### Integration Tests (`tests/integration/`)

Use FastAPI `TestClient` with an in-memory SQLite test database (overridden via dependency injection in `conftest.py`). External API clients (OpenRouter, Tavily) are patched with `unittest.mock.AsyncMock`.

| Test File | Key Scenarios |
|-----------|--------------|
| `test_households_routes.py` | Create household → verify DB row; edit household; delete with cascade; session set on select |
| `test_assessment_routes.py` | Full wizard POST sequence across all 8 steps; resume from interrupted wizard; score calculation triggered on completion |
| `test_results_routes.py` | Results page loads with mocked recommendations; budget filter re-renders partial; polling endpoint returns correct status |

### Running Tests

```bash
# All tests
pytest

# With coverage
pytest --cov=app --cov-report=term-missing

# Unit tests only
pytest tests/unit/

# Integration tests only
pytest tests/integration/
```

---

## 10. Running the Application Locally

### Prerequisites

- Docker Desktop ≥ 26.0 with Docker Compose v2
- A `.env` file in the project root (see [Section 6](#6-virtual-environment--setup))

### Start

```bash
docker compose up --build
```

The app will be available at **http://localhost:8000**.

On first start, Docker Compose:
1. Builds the Python image from `Dockerfile`.
2. Mounts `./data` as a volume for the SQLite database file.
3. Runs `alembic upgrade head` as an entrypoint step before starting Uvicorn.
4. Starts Uvicorn on port 8000 inside the container, mapped to host port 8000.

### Stop

```bash
docker compose down
```

The SQLite data file persists in `./data/` between restarts.

### Rebuilding After Dependency Changes

```bash
docker compose up --build --force-recreate
```

### Viewing Logs

```bash
docker compose logs -f
```

### Running Database Migrations After Schema Changes

```bash
# Generate a new migration
docker compose run --rm app alembic revision --autogenerate -m "describe_change"

# Apply migrations
docker compose run --rm app alembic upgrade head
```

### `docker-compose.yml` Overview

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
      sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
```

### `Dockerfile` Overview

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
RUN pip install uv && uv pip install --system -e "."
COPY . .
EXPOSE 8000
```

---

*End of specification.*
