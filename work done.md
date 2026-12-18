## Real-data implementation update

Implemented the typed 15-city CSV loader and replaced fictional runtime candidates with observed Zillow values. The API validates the dataset on startup and serves the normalized records from `/api/towns`. Matching selects all-homes, single-family or condo/co-op values, excludes missing prices and values above the ceiling, and ranks research candidates by budget headroom. Required commute, amenities and exclusions that cannot be checked return no verified candidates. Bedrooms/bathrooms remain explicitly unverified listing-level details.

The dashboard displays observation dates, Census identifiers, coverage notes and all three candidates. Removed inactive Analytics and Settings navigation. Existing saved analyses are retained; re-analysis is needed to replace historical fictional outputs. No new framework or migration was added.

Remaining: saved-detail/edit/stage workflows, live provider verification and browser verification. Drafting is still template-based. Real-data matching is now enabled in source; restart/rebuild the running application to load it.

# Agent Lead Copilot — Work Done

## Latest history — Phase 2 data preparation deferred

Date: November 26, 2026.

The Phase 2 real-world town-data workflow has been designed but no dataset download, cleaning, or import is claimed as complete. The user paused this task because of prior commitments and intends to resume on November 27, 2026.

Decisions preserved for the next session:

- Initial region: Austin–Round Rock–San Marcos, Texas.
- Initial coverage: 15 cities.
- Sources: Zillow City-level ZHVI, U.S. Census 2024 ACS 5-Year table S0801, and the matching 2024 Census Places Gazetteer.
- Output: `data/processed/towns.csv` with source dates and provenance.
- Exclusions: demographic matching, subjective safety or family-oriented labels, invented school-quality ratings, and unsupported availability claims.
- Zillow typical value must not be described as current listing availability.
- ACS mean commute must not be described as route time to a buyer's workplace.

The complete beginning-to-end procedure is saved in `data/DATA_EXTRACTION_GUIDE.md`. Resume at Step 1 in that guide; first create the `data/raw` and `data/processed` directories, then download the three Zillow City ZHVI files.

## Latest history — Day 2 analysis hardening

Implemented:

- Typed OpenRouter failures for authentication, rate limits, timeouts, network errors, provider outages, invalid responses, and configuration.
- Bounded retries with configurable exponential backoff; validation failures include a repair instruction on the next attempt.
- Pydantic rejection of unsupported buyer-profile and evidence fields.
- Field-level source-quote validation, semantic value checks, and rejection of negated positive evidence.
- Negation-aware deterministic demo extraction for financing and requirements.
- `needs_more_info` results with gaps and clarifying questions, without scores, town matches, email, or call brief.
- Persisted `failed` results with safe error category, retryability, attempt count, and provider status code.
- Actual provider/model reporting and no silent demo fallback after an OpenRouter error.
- Dashboard states for failed extraction, insufficient information, and ordinary request errors.

Verification:

- `11 passed` in the backend suite and Python compilation passed.
- The key was moved from `.env.example` to the ignored `.env`; the public example is key-free.
- A live adapter check made three bounded attempts and returned a typed `network` failure because this execution environment cannot reach OpenRouter.
- Frontend build is not yet verified because npm is configured for cache-only package access and Vite is not installed locally.

## Latest history — Day 1 runtime verification

The user restored Docker access in their normal PowerShell environment and ran:

```powershell
docker info
docker compose up --build -d
docker compose ps
```

Observed results:

- Docker Desktop server version `29.3.1` was running through the `desktop-linux` context.
- The multi-stage application image built successfully.
- The React frontend build completed inside the Node build stage.
- Python dependencies installed in the backend image.
- `agent_lead_copilot-postgres-1` started and reported `healthy`.
- `agent_lead_copilot-api-1` started and exposed `127.0.0.1:8000`.

Live HTTP verification from the agent session confirmed:

- `GET /api/health` returned `status: ok`.
- The configured provider was `deterministic-demo` because an OpenRouter key was not present.
- `GET /` returned HTTP 200 for the built dashboard.
- `POST /api/leads` created lead ID `1` named `Day 1 Verification`.
- `POST /api/leads/1/analyze` created analysis ID `1` with `lead_id: 1`.
- `GET /api/analyses/1` returned the same saved analysis.
- The verification conversation produced a score of `83` and tier `Hot` through the current deterministic demo logic.

The agent attempted `docker compose restart api`, but its own sandboxed session still lacked permission to Docker's Windows named pipe. The API remained reachable and the saved lead and analysis were retrievable, but a real container restart did not occur. Persistence across an actual API-container restart therefore remains the final Day 1 runtime check.

Day 1 implementation and checks now completed:

- SQLAlchemy persistence.
- Initial Alembic migration.
- Optional PostgreSQL `DATABASE_URL` with SQLite local fallback.
- Lead create and retrieve endpoints.
- Analysis records remain attached to the requested lead.
- Re-analysis creates a new analysis rather than another lead.
- React frontend creates a lead before starting analysis.
- Multi-stage Docker build includes the frontend.
- Compose waits for healthy PostgreSQL before starting the API.
- Four backend tests pass, including identity and persistence checks.
- Compose configuration validates.
- Live PostgreSQL-backed create, analyze, and retrieve flow works.

Remaining checks and next action:

1. Run `docker compose restart api` in the user's PowerShell terminal.
2. Confirm `/api/leads/1` and `/api/analyses/1` still return data.
3. Rebuild/restart the API so it receives the key now stored in `.env`.
4. Run the successful live-provider check from the user's network-enabled PowerShell environment.

## Current status

Latest Day 2 update: typed provider errors, bounded retries, evidence validation, negation-aware demo extraction, and `needs_more_info` are implemented. Eleven backend tests pass. The key is stored in the ignored `.env`, but successful live-provider and rebuilt-frontend verification must run from the user's normal environment because this session lacks OpenRouter network access, npm package access, and Docker named-pipe permission. Historical notes below describe earlier checkpoints.

An initial prototype exists locally; Phase 0 acceptance and end-to-end execution are not verified. The project began as an empty workspace. No existing application files were overwritten. Earlier descriptions of a working vertical slice and safe fallback were too strong and are corrected here.

## Decisions confirmed

- Implementation approved by the user.
- LLM provider: OpenRouter free models.
- Default model: `openrouter/free`.
- Anthropic API is not required.
- Local-first development.
- All five v1 outputs are included: buyer profile, lead score, town matches, follow-up email, and call-prep brief.
- Deterministic fallback is enabled when no OpenRouter key is configured.
- Seed town region is currently a fictional `Northstar` demo region.

## Implemented files and capabilities

- `backend/app/main.py`
  - FastAPI application.
  - `/api/health`.
  - `/api/leads`.
  - `/api/leads/{lead_id}/analyze`.
  - `/api/analyses/{analysis_id}`.
  - `/api/towns`.
- `backend/app/schemas.py`
  - Pydantic models for profiles, evidence, score, town matches, email drafts, call briefs, leads, and analysis requests.
- `backend/app/services/analysis.py`
  - OpenRouter structured-output workflow through the typed adapter.
  - Negation-aware, explicitly labelled deterministic demo extraction.
  - Source-evidence validation and insufficient-information branching.
  - Explainable scoring rubric.
  - Deterministic town matching over five curated demo towns.
  - Template-based email and call-brief outputs; LLM personalization is not implemented.
- `backend/app/db/store.py`
  - SQLite persistence for leads and analyses.
- `backend/app/core/config.py`
  - Environment-based configuration.
- `backend/tests/test_analysis.py`
  - Three passing unit tests covering extraction, bounded scoring, and town matching.
- `frontend/src/main.tsx`
  - React/Vite dashboard shell with intake, snapshot, analysis result, pipeline, and draft follow-up sections.
- `frontend/src/style.css`
  - Responsive CRM-style visual design.
- `docker-compose.yml`
  - API service and PostgreSQL service.
- `backend/Dockerfile`
  - Python API container definition.
- `.env.example`
  - OpenRouter and local database configuration template.
- `README.md`
  - Local and Docker setup instructions.

## Verification completed

- Backend tests: `3 passed`.
- Python compilation: passed with `python -m compileall -q backend/app`.
- Fallback extraction was fixed for values such as `$500k`.

## Environment limitations observed

- Docker CLI is installed, but Docker Desktop's Linux engine currently returns:
  `permission denied while trying to connect to the Docker API at npipe:////./pipe/dockerDesktopLinuxEngine`.
- pip could not resolve the requested dependencies; its root cause was not established.
- npm reported cache-only behavior and missing cached packages in the execution environment.
- Container boot and frontend build were not verified. These observations do not prove a machine-wide Docker/network problem; restarting Docker is not a confirmed remedy.

## Required local configuration

Copy `.env.example` to `.env` and add a user-owned OpenRouter key:

```env
OPENROUTER_API_KEY=your_key_here
```

Never commit `.env` or expose the key in frontend code.

## Resume instructions

1. Recheck `docker info` from the intended execution environment and investigate any access error.
2. Run `docker compose up --build` from the repository root.
3. Open `http://localhost:8000/docs` for the API.
4. For frontend development, run `npm install` and `npm run dev` from `frontend` once npm network/cache access is available.
5. Next implementation priorities:
   - Add LangGraph workflow orchestration and SSE progress events.
   - Add full lead CRUD, stage updates, edits, and regeneration endpoints.
   - Add migrations and Postgres persistence path.
   - Add fair-housing language checks and PII redaction.
   - Add authentication and frontend detail tabs.
   - Add golden-set evaluation harness and CI.

## Important implementation note

The prototype is not yet a verified local demo. OpenRouter request code exists but a live call has not been verified. Docker does not package the frontend, and PostgreSQL is provisioned but unused. Use `implementation.md` for the revised six-day milestone and `system.md` for target behavior.

## Review findings and documentation update

The source review reproduced three issues: negated financing and garage requirements are extracted as positive facts; “Just browsing” receives 34/100; a $100k budget still receives higher-priced town recommendations claiming budget fit. Source inspection also found swallowed provider exceptions, duplicate leads on re-analysis, no evidence validation and missing frontend error handling.

The three existing unit tests and Python compilation passed historically. They do not cover those defects, API integration, browser behavior, live model quality or container startup. No claim is made that evaluation or latency targets have been met.

Documentation now separates target architecture from implementation, records these defects, adds a six-day plan and postpones optional features. This update changes documentation only; none of the reviewed code defects has been fixed by it.
