## Real-data implementation update

Implemented the typed 15-city CSV loader and replaced fictional runtime candidates with observed Zillow values. The API validates the dataset on startup and serves the normalized records from `/api/towns`. Matching selects all-homes, single-family or condo/co-op values, excludes missing prices and values above the ceiling, and ranks research candidates by budget headroom. Required commute, amenities and exclusions that cannot be checked return no verified candidates. Bedrooms/bathrooms remain explicitly unverified listing-level details.

The dashboard displays observation dates, Census identifiers, coverage notes and all three candidates. Removed inactive Analytics and Settings navigation. Existing saved analyses are retained; re-analysis is needed to replace historical fictional outputs. No new framework or migration was added.

Remaining: saved-detail/edit/stage workflows, live provider verification and browser verification. Drafting is still template-based. Real-data matching is now enabled in source; restart/rebuild the running application to load it.

# Active simplified implementation scope ? December 16, 2026

This section supersedes the historical backlog below.

Keep FastAPI, React, existing SQLAlchemy persistence and the typed OpenRouter adapter. Use ordinary sequential Python calls for extraction, validation, scoring, matching and drafting. Remove LangGraph, SSE, parallel drafting, tracing services, analytics and Kanban from the MVP scope. Keep templates clearly labelled until combined drafting is implemented. SQLite is the default local database; existing PostgreSQL support remains optional.

1. Dataset audit and conservative demo matching: implemented in this session. Real-data activation remains blocked by incomplete source coverage; see data/README.md.
2. Complete validated town import once missing sources arrive. Preserve nulls and provenance; never infer listing availability from typical values.
3. Add saved-detail navigation, editable drafts and stage updates, then deletion and regression checks.
4. Verify frontend build, local persistence and live provider behavior. Add access control before public hosting; local-only delivery is the immediate scope.

Do not add new orchestration frameworks or database tables unless a concrete feature requires them. The application is still a prototype, not a completed MVP.

---

# Agent Lead Copilot — Implementation Plan and Delivery Status

## Delivery status and six-day scope

### Day 1 progress

SQLAlchemy storage, an initial Alembic migration, optional `DATABASE_URL`, lead creation/retrieval and analysis-to-lead identity are now implemented. The frontend creates a lead before analyzing it. Docker has a frontend build stage, same-origin static serving, a PostgreSQL connection and database readiness dependency; the API port binds to localhost. Existing SQLite prototype tables are adopted without deleting records.

Verification: four backend tests pass, including API re-analysis identity, distinct analysis IDs and persistence after application restart/database reconnection. The user successfully built and started the Compose stack: the frontend build completed, PostgreSQL reported healthy, and the API started on `127.0.0.1:8000`. Live HTTP checks returned health `ok`, dashboard HTTP 200, and successfully created and retrieved a PostgreSQL-backed lead and analysis with matching identity. Persistence across an actual container restart remains to be checked because this agent session cannot access Docker's named pipe. Day 1 is otherwise complete. Earlier defect lists below are the review baseline; identity and packaging source changes supersede those specific entries.

### Day 2 progress

Implemented a typed OpenRouter adapter with bounded exponential-backoff retries, safe provider error categories, actual-model reporting, strict Pydantic validation and source-evidence validation. Provider failures no longer fall back silently: failed extraction is persisted as `status: failed` with retry metadata. The deterministic demo extractor handles negated financing and requirements, and vague input now returns `needs_more_info` without fabricated scores, matches, or drafts. The dashboard renders provider failures and clarifying questions without dereferencing missing outputs.

Verification: eleven backend tests pass, including negation, vague input, invalid evidence, retry success, retry exhaustion, typed provider failure and API persistence of a failed run. Python compilation passes. The configured key is loaded from the ignored `.env`; the adapter's live check exhausted three attempts with a typed `network` error because this execution environment cannot reach OpenRouter. Frontend build verification remains pending because npm is configured cache-only and the required packages are not cached.

Implementation was approved with OpenRouter free models; the original DRAFT/no-work-started and Anthropic-default wording is superseded. Current status: initial prototype, not an end-to-end verified MVP. The longer phases below describe the full backlog, not a six-day commitment. This section takes precedence for the short delivery window.

### Six-day milestone

Assumption: one developer working full days, package and Docker access, and an OpenRouter key available on day one. Deliver a repeatable local workflow with all five outputs, evidence, editable results, persistence, and explicit failure states. Public deployment is a stretch until core checks pass. For five days, prioritize local delivery.

| Day | Work | Acceptance |
|---|---|---|
| 1 | Fix startup and packaging; SQLAlchemy, initial migration, PostgreSQL connection; correct lead identity | Frontend/API boot together; create and retrieve a lead; restart preserves data; analysis attaches to the requested lead |
| 2 | Typed OpenRouter adapter, bounded retries, evidence checks, explicit errors, insufficient-information branch | Negation and missing-information cases pass; provider failure is visible; unsupported fields are rejected or flagged |
| 3 | Small LangGraph workflow, deterministic score and constraint matching, basic progress events, 10–15 fictional towns | All five outputs returned; no-match case supported; score reasons reflect known facts |
| 4 | Dashboard, intake and saved detail; profile/email/brief editing; stage updates and copy action | Edit survives reload; dependent results become stale and can be recomputed; mark contacted works |
| 5 | 15–20 labelled synthetic cases, API/browser smoke tests, access control/ownership, deletion and failure recovery | Demonstrate valid, vague, negated, conflicting, no-match and provider-error cases; isolate records by owner |
| 6 | Fix regressions, measure latency, document setup and rehearse demo | Repeatable local demo and recorded test results; deployment only if core checks and hosting prerequisites pass |

### Priority defects from source review

- Fallback interprets “not pre-approved” as approved and “do not want a garage” as a must-have. Replace silent fallback with explicit demo fixtures or a clearly labelled failure state; do not describe it as safe.
- Matching has no hard filters and claims budget fit even for a $100k budget against much higher-priced towns. Return no matches when constraints fail. Median town price alone does not prove listing availability or affordability.
- Vague input receives a score (34/100 for “Just browsing”). Add `needs_more_info`; separate information completeness from readiness.
- Extraction exceptions are swallowed; failed model calls can be reported as complete with the configured model name. Record actual provider/model, section status and error category.
- Email and call brief are templates, not personalized LLM outputs. Evidence is not verified against the input.
- Analyze ignores the requested lead ID and inserts another lead. Preserve identity and analysis versions.
- PostgreSQL is unused and the container does not build/copy the frontend. Repair packaging before claiming a complete Docker stack.
- Frontend does not handle unsuccessful responses and lacks saved-detail navigation, editing and working filters.

### Short-window simplifications and deferrals

Use one extraction call and one combined email/brief drafting call; validation, scoring and factual match explanations remain code-based initially. This deliberately simplifies the full parallel drafting architecture. Keep the call brief output, but defer separate drafting calls.

Defer Kanban, analytics, advanced settings, multiple provider adapters, nightly live evaluations, external tracing, real market-data ingestion and separate staging. Expand to 25–40 towns and 30–50 evaluation cases after the short milestone. Use fictional data with explicit labels and neutral attributes; remove the `family` tag and defer unsupported safety/growth ratings.

Quality and p95 latency figures below are targets, not achieved results or guarantees. Measure and report actual outcomes and the evaluation sample size. Three existing unit tests do not establish readiness.

## 1. Product objective

Agent Lead Copilot turns a pasted buyer conversation, call note, email thread, or intake form into an actionable real-estate lead record.

The end-state product must:

1. Extract buyer preferences into a structured profile.
2. Score lead quality from 0–100 with explainable reasons.
3. Recommend matching towns with evidence-based explanations.
4. Draft a personalized follow-up email.
5. Produce a call-preparation brief.
6. Keep every output editable and require agent approval before use.
7. Preserve evidence and traceability back to buyer text.
8. Be locally runnable with Docker and publicly demoable later.

## 2. Product scope

### Included in v1

- Text input only.
- Chat, call notes, email, and intake-form source types.
- Structured buyer profile extraction.
- Explainable lead scoring.
- Deterministic town matching against a curated seed dataset.
- Follow-up email drafting.
- Call-prep brief generation.
- Lead pipeline dashboard.
- Editable AI outputs.
- OpenRouter free-model support.
- SQLite for local development and PostgreSQL support for deployment.
- Basic authentication, audit records, logs, evaluation harness, and safety checks.

### Explicitly excluded from v1

- Automatic email sending.
- Live MLS or listing-level search.
- Multi-tenant billing.
- SSO and enterprise permissions.
- Voice transcription.
- CRM integrations.

## 3. Confirmed technical decisions

- Backend: FastAPI.
- Frontend: React, Vite, and TypeScript.
- Persistence: SQLite locally, PostgreSQL in production.
- LLM provider: OpenRouter free models.
- Default LLM model route: `openrouter/free`.
- LLM integration: OpenAI-compatible HTTP client with Pydantic validation.
- Region: fictional `Northstar` demo region until a real US metro or state is selected.
- Deployment: local Docker first; hosting decision deferred.
- Demo behavior: deterministic fallback works without an API key.
- Human-in-the-loop: all generated output is presented as a draft.

## 4. Target architecture

```text
React Dashboard
       │
       │ REST + SSE progress events
       ▼
FastAPI API
       ├── Auth and validation
       ├── Lead service
       ├── Analysis service
       ├── LangGraph workflow
       ├── OpenRouter LLM gateway
       ├── Town matching engine
       ├── Safety and PII guardrails
       └── Persistence layer
              ▼
       SQLite local / PostgreSQL production
```

## 5. Planned analysis workflow

```text
ingest
  → extract_preferences
  → validate_and_find_gaps
  → score_lead ───────┐
  → match_towns ──────┤ parallel
                      ▼
  draft_email ────────┐
  build_call_brief ───┤ parallel
                      ▼
  assemble_and_persist
```

Required workflow behavior:

- Inputs are cleaned and length-limited.
- Obvious PII is redacted from logs.
- Unknown fields remain `null`; the system must not guess.
- Each extracted field can include evidence from source text.
- Structured-output validation retries at most twice.
- Partial results are preserved when one node fails.
- Very low-confidence extraction returns clarifying questions instead of fabricated outputs.

## 6. Current implementation status

### Implemented in source (not all verified end to end)

- Initial repository structure created.
- FastAPI application created.
- Environment configuration created with `.env.example`.
- OpenRouter adapter implemented.
- OpenRouter uses structured JSON schema requests.
- Deterministic fallback extractor implemented.
- Pydantic schemas implemented for:
  - Buyer profile
  - Evidence
  - Score dimensions
  - Lead score
  - Town matches
  - Email drafts
  - Call briefs
  - Analysis requests and responses
- Deterministic scoring implemented with five dimensions:
  - Financial readiness
  - Timeline urgency
  - Intent and engagement
  - Clarity of requirements
  - Fit and feasibility
- Fictional Northstar town seed data implemented in code.
- Deterministic town matching implemented.
- Template-based email output implemented; personalized LLM drafting remains pending.
- Template-based call-prep output implemented; personalized LLM drafting remains pending.
- SQLite persistence implemented for leads and analyses.
- API endpoints implemented:
  - `GET /api/health`
  - `GET /api/leads`
  - `POST /api/leads/{lead_id}/analyze`
  - `GET /api/analyses/{analysis_id}`
  - `GET /api/towns`
- React/Vite dashboard shell implemented.
- Dashboard includes:
  - Conversation intake
  - Pipeline snapshot
  - Analysis result
  - Lead score
  - Top town match
  - Next best action
  - Follow-up draft
  - Recent lead list
- Docker Compose created with API and PostgreSQL services.
- Backend Dockerfile created.
- README setup documentation created.
- Three backend unit tests passed in the earlier session; coverage is narrow and does not validate the full workflow.
- Python compilation passed in the earlier session; frontend build, live provider and container execution remain unverified.
- `work done.md` created as a session handoff log.

## 7. Remaining implementation work

### Phase 0 — Setup hardening

- Recheck Docker access from the execution environment; previous named-pipe permission failure does not establish that Docker Desktop itself is broken.
- Recheck dependency access; npm reported cache-only behavior and pip could not resolve packages. Root cause of pip failure is not established.
- Add a real Git repository and initial commit if desired.
- Add formatting and lint configuration.
- Add pinned frontend lockfile.
- Add backend dependency lock strategy.
- Confirm Docker Compose starts successfully.

Acceptance criteria:

- `docker compose up --build` succeeds.
- API health endpoint returns status `ok`.
- Frontend loads locally.
- Backend and frontend source changes are reproducible.

### Phase 1 — Core graph and LLM gateway

- Introduce LangGraph state and graph assembly.
- Split the current analysis service into graph nodes:
  - Ingest
  - Extract
  - Validate and gaps
  - Score
  - Match
  - Email
  - Brief
  - Assemble
- Add retry behavior for OpenRouter validation failures.
- Add model and token logging.
- Add model fallback configuration.
- Add prompt files versioned by node.
- Add an explicit `needs_more_info` state.
- Add fake LLM client for graph tests.

Acceptance criteria:

- A single CLI or API request executes the complete graph.
- Every node returns a validated schema.
- A failed node produces a partial result and trace entry.
- No unsupported buyer field is generated.

### Phase 2 — Data and town matching

- Move town records into `data/towns.csv`.
- Add town schema and seed loader.
- Add hard filters for budget, property type, and commute.
- Add weighted soft matching for neutral attributes.
- Add 25–40 curated demo towns or select a real target region.
- Ensure all explanations use only town-record facts.
- Add town matching unit tests.

Acceptance criteria:

- Hard-filter tests are 100% correct.
- Top 3–5 town matches are deterministic.
- Explanations contain no invented town facts.

### Phase 3 — Persistence and API completeness

Add the full data model:

- Users
- Leads
- Lead inputs
- Analyses
- Towns
- Edits
- Runs

Add Alembic migrations and PostgreSQL support.

Complete API endpoints:

- `POST /api/auth/login`
- `GET /api/leads`
- `POST /api/leads`
- `GET /api/leads/{id}`
- `PATCH /api/leads/{id}`
- `DELETE /api/leads/{id}`
- `POST /api/leads/{id}/analyze`
- `GET /api/analyses/{id}`
- `GET /api/analyses/{id}/stream`
- `PATCH /api/analyses/{id}`
- `POST /api/analyses/{id}/regenerate`
- `GET /api/towns`
- `GET /api/health`

Acceptance criteria:

- OpenAPI flow works end to end.
- Lead edits persist.
- Analysis versions are retained.
- Node-level run records are queryable.
- SSE emits progress and final analysis events.

### Phase 4 — Safety, privacy, and guardrails

- Add prompt rules forbidding protected-class inference and steering.
- Exclude demographic fields from town records.
- Add post-generation steering-language checks.
- Block or flag unsafe drafts for review.
- Add PII redaction before logs and traces.
- Add delete-lead endpoint with related-data cleanup.
- Add retention configuration.
- Add UI footer that clearly labels drafts as suggestions for agent review.

Acceptance criteria:

- Safety test suite has zero steering-language failures.
- Logs do not contain obvious phone numbers or email addresses.
- Delete operation removes lead data and analysis data.

### Phase 5 — Dashboard completion

Complete the React application with:

- Login screen.
- Dashboard table and Kanban toggle.
- Search, filtering, sorting, and stage changes.
- New lead screen with source selector and optional agent notes.
- SSE progress display by workflow node.
- Lead detail tabs:
  - Profile
  - Score
  - Towns
  - Email
  - Call brief
- Evidence quotes beside editable profile fields.
- Regenerate controls for individual sections.
- Email copy and open-in-mail-client actions.
- Printable call brief.
- Activity timeline.
- Settings page for tone and scoring weights.

Acceptance criteria:

- An agent can paste a conversation and receive a complete lead card.
- Every output can be edited before use.
- Partial results are presented clearly.
- The primary flow works on desktop and tablet widths.

### Phase 6 — Evaluation and testing

- Create 30–50 synthetic golden conversations and forms.
- Label expected profile fields and lead tiers.
- Add field-level precision and recall metrics.
- Add unsupported-value detection.
- Add tier-agreement and Spearman correlation metrics.
- Add deterministic matcher tests.
- Add email rubric evaluation.
- Add safety regression tests.
- Add FastAPI TestClient coverage.
- Add Playwright smoke test.
- Add nightly or on-demand live-LLM evaluation.

Target metrics:

| Area | Target |
|---|---:|
| Extraction precision | ≥ 90% |
| Extraction recall | ≥ 85% |
| Unsupported values | < 3% |
| Tier agreement | ≥ 80% |
| Email rubric | ≥ 4/5 |
| Safety failures | 0 |
| End-to-end p95 latency | < 15 seconds |

### Phase 7 — Observability and operations

- Add structured JSON logging.
- Add request and analysis correlation IDs.
- Add per-node latency and token records.
- Add failure-rate and cost metrics.
- Add rate limiting.
- Add input-size limits.
- Add graceful OpenRouter quota handling.
- Add optional LangSmith or Langfuse tracing.
- Add error alerts for deployment.

### Phase 8 — Deployment and demo

- Select deployment provider for API.
- Select managed PostgreSQL provider.
- Deploy frontend to a static host.
- Configure secrets through platform secret storage.
- Lock CORS to the frontend origin.
- Run migrations and seed demo towns.
- Add production health checks.
- Add staging environment.
- Prepare a seeded demo account.
- Write a 3–5 minute demo walkthrough.
- Verify public URL and release checklist.

## 8. Required configuration and secrets

Local `.env` should contain:

```env
APP_ENV=local
OPENROUTER_API_KEY=your_key_here
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=openrouter/free
DATABASE_PATH=data/agent_leads.sqlite3
FRONTEND_ORIGIN=http://localhost:8000
```

Production will additionally require:

- `DATABASE_URL`
- `JWT_SECRET`
- `CORS_ORIGINS`
- `OPENROUTER_API_KEY`
- Optional tracing credentials

Secrets must never be committed to source control or exposed to the React bundle.

## 9. Current blockers

- Earlier tool execution encountered a Docker named-pipe permission error; host-wide failure and a restart remedy have not been established.
- Earlier npm execution reported cache-only behavior; pip could not resolve packages. Recheck access rather than assuming a machine-wide configuration issue.
- A target real-world region has not yet been selected; the current dataset is fictional.
- Authentication is not implemented yet.
- The current API does not yet expose SSE, edits, regeneration, or full CRUD.

## 10. Definition of done

The project reaches the end goal when:

- `docker compose up --build` starts the complete local stack.
- An agent can log in and create a lead.
- An agent can paste a conversation and see progress events.
- The system returns profile, evidence, score, matches, email, and call brief.
- Every output is editable.
- Every generated claim is traceable to input text or town data.
- Unsafe or steering output is blocked for review.
- Leads, analyses, edits, and run traces persist in PostgreSQL.
- Automated tests and evaluation reports meet the target metrics.
- A public demo deployment is available with seeded data.
- No message or email is sent without explicit agent action.

## 11. Resume checklist

1. Read `work done.md` for the session history.
2. Confirm Docker Desktop with `docker info`.
3. Copy `.env.example` to `.env`.
4. Add an OpenRouter key if live LLM behavior is needed.
5. Run `docker compose up --build`.
6. Continue with Phase 0 hardening, then LangGraph orchestration.
