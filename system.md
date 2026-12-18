# Agent Lead Copilot — Whole-System Design

## Design status and short delivery milestone

Day 1 delta: SQLAlchemy and an initial Alembic migration now back the existing lead/analysis tables. `DATABASE_URL` selects PostgreSQL; SQLite remains the default outside Compose. Compose wires PostgreSQL and packages the frontend with the API. Lead creation/retrieval and re-analysis identity are implemented and tested against SQLite. The combined container build, healthy PostgreSQL connection, dashboard response and PostgreSQL-backed create/analyze/retrieve flow are now verified. Persistence across a container restart remains pending. The baseline paragraph below otherwise describes the pre-Day-1 state.

This document describes the target system and UX. Unless explicitly identified as current, components and behavior below are planned. The current source has a sequential analysis function, an OpenRouter extraction request, keyword fallback, heuristic score/matcher, template drafts, SQLite storage and a dashboard shell. It does not yet implement LangGraph, SSE, retries, authentication, evidence validation, guardrails, editable outputs or PostgreSQL persistence. End-to-end startup is unverified.

For the next 5–6 full working days, the delivery scope in `implementation.md` takes precedence over the full architecture below. Build the dashboard/intake/saved-detail flow first; defer Kanban, analytics, advanced settings, external tracing and separate staging. A local tested demo is the commitment; public deployment is conditional on readiness and available hosting.

### Short-window workflow

```text
ingest -> structured extraction -> evidence/consistency validation
                                  | insufficient usable facts
                                  +-> needs_more_info
                                  | enough usable facts
                                  +-> deterministic score + town matching
                                      -> combined email/brief drafting
                                      -> validate outputs and persist
```

Use two model calls initially: extraction and combined drafting. Keep fact-based match explanations in code. This replaces separate parallel email/brief model calls for the short milestone while retaining all five outputs. The fuller graph below remains a future design.

### Trust and consistency rules

- Validate evidence quotes against source text; evaluate separately whether they actually support each extracted value. Store field-level provenance and distinguish agent edits from buyer statements.
- Represent unknown readiness separately from information completeness. Insufficient input produces questions and no score.
- Apply only supported constraints. Return no matches rather than forcing recommendations. A town median is context, not proof of available homes in a buyer's budget.
- Profile edits invalidate dependent scores, matches and drafts. Mark these stale until recomputed; retain analysis versions and edit history.
- Provider failure must be visible. Record actual model and outcome; never silently label fallback output as a successful model run. Offline demo fixtures must be explicitly labelled.
- Start with 10–15 fictional towns and neutral price, property-type, commute, transit and walkability attributes. Remove the current `family` tag; defer unsupported safety/growth ratings.
- Treat pasted text as untrusted data, not instructions to the model. Validate extracted and generated content before use.

### Progress and execution contract

Use a single event envelope: `event`, `analysis_id`, `sequence`, `node`, `status`, and an optional safe error category. Emit `node_started`, `node_completed`, `node_failed`, and `analysis_completed`; the `node` field identifies extraction, matching, etc. UI mapping rows below are conceptual milestones, not additional event names.

Persist the analysis ID before execution. The target start endpoint returns that ID (HTTP 202); SSE reads run events, while GET analysis provides recovery after disconnect. For the small local deployment, one background runner is sufficient, with restart handling that marks interrupted runs and offers retry. Durable distributed workers are deferred.

Keep execution status (`queued`, `running`, `complete`, `partial`, `failed`, `needs_more_info`) separate from review status (`draft`, `reviewed`, `approved`). Approval applies to a particular version and is cleared by changes. Regeneration creates another run/version rather than overwriting approved output.

### Verification boundary

Measure quality with 15–20 labelled synthetic cases initially, including negation, vague input, contradictions, no matches and provider failures. The full evaluation size and latency targets below are longer-term goals. UI error recovery, saved edits and data persistence after restart are required demo acceptance checks.

## 1. Purpose

Agent Lead Copilot accepts buyer text and produces an evidence-backed lead profile, explainable quality score, neutral town matches, a follow-up email draft, and a call-prep brief. The agent reviews and edits everything before use. The system never sends email automatically.

## 2. High-level architecture

```text
React/Vite dashboard
        │ REST JSON + SSE progress
        ▼
FastAPI API
  ├─ auth, validation, rate limits
  ├─ lead and analysis services
  ├─ workflow orchestration
  ├─ OpenRouter LLM gateway
  ├─ deterministic score engine
  ├─ deterministic town matcher
  └─ safety and PII guardrails
        │
        ├─ SQLite for local tests
        └─ PostgreSQL for production
```

The LLM handles language tasks. Application code handles numeric scoring, filtering, persistence, safety checks, and other decisions that should be deterministic and testable.

## 3. Main components

### Frontend

The React dashboard provides:

- Lead list and pipeline views.
- New-lead conversation intake.
- Live analysis progress.
- Editable profile fields with evidence quotes.
- Score breakdown and risks.
- Ranked town matches.
- Editable email draft.
- Printable call-prep brief.
- Stage updates, search, filters, and activity history.

The OpenRouter key is never sent to or bundled into the frontend.

### API layer

FastAPI is responsible for:

- Authentication and authorization.
- Pydantic request/response validation.
- Lead and analysis endpoints.
- SSE progress streaming.
- Input size and rate limits.
- Correlation IDs for logs.
- OpenAPI documentation.

### Analysis service

The analysis service creates a versioned run, initializes workflow state, invokes the graph, publishes progress, stores partial/final results, and records node-level telemetry.

### LLM gateway

The provider-neutral interface is conceptually:

```python
generate_structured(prompt, response_schema, model, temperature, timeout)
```

The first adapter calls OpenRouter's OpenAI-compatible endpoint using `openrouter/free`. It validates responses with Pydantic, retries bounded validation failures, and records model, latency, tokens, and errors without logging raw buyer text.

### Deterministic scoring engine

The default score is composed from:

| Dimension | Weight |
|---|---:|
| Financial readiness | 30 |
| Timeline urgency | 25 |
| Intent and engagement | 20 |
| Clarity of requirements | 15 |
| Fit and feasibility | 10 |

Each dimension returns a sub-score and reason. Tier thresholds are configurable:

```text
80–100 Hot     60–79 Warm     35–59 Nurture     0–34 Cold
```

### Town matcher

The matcher:

1. Applies hard filters for budget, property type, and stated commute limit.
2. Calculates soft scores for neutral attributes such as walkability, transit, school band, lifestyle tags, safety band, and commute.
3. Ranks candidates and selects the top 3–5.
4. Gives the LLM only the selected town facts to write short explanations.

Town records contain no demographic fields and are never matched using protected characteristics.

### Guardrails

Input controls include size limits, source validation, prompt rules, and PII redaction for logs. Output controls include Pydantic validation, evidence checks, unsupported-value checks, steering-language detection, and human-review status.

## 4. Workflow graph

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

Shared state contains:

```text
raw_text, source_type, agent_context, profile, gaps,
score, town_matches, email_draft, call_brief,
errors, trace, analysis_id
```

### Node 1: ingest

- Normalize whitespace.
- Confirm source type.
- Apply input limits.
- Create a safe logging representation.
- Start the run trace.

### Node 2: extract_preferences

The LLM produces a `BuyerProfile` structured response. It must:

- Extract only buyer-stated information.
- Use `null` for unknown values.
- Include short source quotes.
- Avoid protected-class inference.
- Preserve uncertainty.

### Node 3: validate_and_find_gaps

Code normalizes currencies, dates, and numeric values; checks contradictions; and identifies high-value missing fields such as financing status, budget ceiling, move-by date, commute hub, and non-negotiables.

If almost no useful fields are extracted, the workflow ends in `needs_more_info` with clarifying questions rather than inventing a score.

### Node 4: score_lead

The code calculates weighted dimensions, reasons, risks, final score, and tier. Any LLM-judged qualitative signal must be bounded and validated before it affects the score.

### Node 5: match_towns

The code filters and ranks towns. The LLM only explains selected results using supplied town-record facts. A safety check runs on each explanation.

### Nodes 6 and 7: draft_email and build_call_brief

These run in parallel after score and matching complete. They use the validated profile, score, town facts, and agent tone preference. Both return editable drafts.

### Node 8: assemble_and_persist

The final node merges successful sections, records failed sections, runs final safety checks, saves the analysis version, updates the lead snapshot, and emits the final event.

## 5. End-to-end workflow

1. Agent enters name, source type, and buyer text.
2. Frontend sends `POST /api/leads/{id}/analyze`.
3. API validates the input and creates an analysis record.
4. Frontend opens `GET /api/analyses/{id}/stream`.
5. Ingest cleans the input and emits progress.
6. Extraction calls OpenRouter with a JSON Schema.
7. Pydantic validates the response; invalid output gets a bounded retry.
8. Validation normalizes values and identifies gaps.
9. Scoring and town matching run concurrently.
10. Email and call brief drafting run concurrently.
11. Guardrails inspect generated content.
12. Results are assembled and persisted.
13. Frontend displays profile, evidence, score, towns, email, and brief.
14. Agent edits sections and explicitly approves or copies drafts.

Progress events are shaped like:

```json
{"event":"node_started","node":"extract_preferences"}
{"event":"node_completed","node":"extract_preferences"}
{"event":"analysis_completed","analysis_id":42,"status":"complete"}
```

## 6. Sequence diagram

```text
Agent       React        FastAPI       Graph       LLM       Database
  │           │             │            │          │           │
  │ paste     │             │            │          │           │
  ├──────────▶│             │            │          │           │
  │           │ POST        │            │          │           │
  │           ├────────────▶│ create run │          │           │
  │           │             ├───────────▶│          │           │
  │           │             │            │ extract  │           │
  │           │             │            ├─────────▶│           │
  │           │             │            │◀─────────┤           │
  │           │◀────────────┤ SSE events │            │          │
  │           │             │            │ score ∥ match        │
  │           │             │            │ email ∥ brief       │
  │           │             │            │ assemble ───────────▶│
  │           │◀────────────┤ final SSE  │                       │
  │ review    │             │            │                       │
  └──────────▶│ PATCH edit ├────────────┼──────────────────────▶│
```

## 7. Data model

### users

`id`, `email`, `password_hash`, `name`, `brokerage`, `tone_preference`, `created_at`

### leads

`id`, `user_id`, `name`, `contact`, `stage`, `created_at`, `last_contact_at`

### lead_inputs

`id`, `lead_id`, `source_type`, `raw_text`, `created_at`

### analyses

`id`, `lead_id`, `input_id`, `version`, `profile_json`, `score_json`, `matches_json`, `email_json`, `brief_json`, `status`, `model`, `latency_ms`, `tokens`, `created_at`

### edits

`id`, `analysis_id`, `section`, `before_json`, `after_json`, `created_at`

### runs

`id`, `analysis_id`, `node`, `status`, `latency_ms`, `tokens`, `error`, `created_at`

### towns

`id`, `name`, `region`, `price_band`, `schools_band`, `commute_json`, `tags`, `safety_band`, `notes`

## 8. API surface

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/login` | Demo authentication |
| GET/POST | `/api/leads` | List or create leads |
| GET/PATCH/DELETE | `/api/leads/{id}` | Read, update, or delete a lead |
| POST | `/api/leads/{id}/analyze` | Start a workflow run |
| GET | `/api/analyses/{id}` | Retrieve an analysis |
| GET | `/api/analyses/{id}/stream` | Stream workflow events |
| PATCH | `/api/analyses/{id}` | Save agent edits |
| POST | `/api/analyses/{id}/regenerate` | Regenerate one section |
| GET | `/api/towns` | Browse town records |
| GET | `/api/health` | Health and version status |

## 9. Failure handling

### LLM unavailable

Retry transient failures with bounded backoff and record the failure. Preserve successful sections and visibly mark the failed section. Explicit demo fixtures may be used in demo mode; the current keyword fallback must not silently substitute for a failed extraction.

### Invalid JSON or schema

Validate with Pydantic, send the validation problem back for a bounded retry, then mark only that section failed if retries are exhausted.

### Free-model rate limiting

Stop infinite retries, show a clear retryable status, record the provider error, and retain the current partial analysis.

### Vague input

Return `needs_more_info` and suggested questions. Never fabricate a profile, score, or town fit.

### Safety failure

Block the affected content, preserve an internal review reason, and require agent review or regeneration before display as usable draft content.

## 10. Security and privacy

- Keep the OpenRouter key server-side in environment secrets.
- Use hashed passwords and secure session/JWT handling.
- Restrict CORS to known frontend origins.
- Enforce input size limits and rate limits.
- Use HTTPS in production.
- Redact obvious phone numbers and emails from logs.
- Do not log raw buyer text or provider secrets.
- Delete related inputs, analyses, edits, and runs when a lead is deleted.
- Configure retention according to the deployment environment.

## 11. Fair-housing constraints

The system must not infer or use race, religion, national origin, familial status, disability, sex, or other protected traits. Demographic fields are excluded from the town schema. Town recommendations may use only buyer-stated neutral preferences and neutral town attributes. All recommendations are presented as agent-review suggestions.

## 12. Deployment topology

### Local

```text
Docker Compose
  ├─ FastAPI API :8000
  ├─ PostgreSQL :5432
  └─ React/Vite dev server :5173
```

SQLite remains available for unit tests and simple local runs.

### Production target

```text
Vercel / Netlify frontend
          │
          ▼
Render / Railway / Fly.io API
          │
          ▼
Neon / Supabase PostgreSQL
          │
          ├─ OpenRouter
          └─ Optional tracing and metrics
```

Deployment must run migrations, seed towns, configure secrets, lock CORS, enable health checks, enable rate limits, and pass a smoke test.

## 13. Observability

Each analysis receives a request ID, lead ID, and analysis ID. Each node records status, start/end time, latency, model, token counts when available, and safe error details.

Important metrics:

- Analyses per day.
- Success and partial-failure rate.
- Average and p95 latency.
- Provider errors and rate limits.
- Average tokens per analysis.
- Safety-block count.
- Agent edit frequency.

## 14. State model

```text
created → queued → running
                      ├→ complete
                      ├→ partial
                      └→ needs_more_info
                               │
                               ▼
                           reviewed
                               ├→ approved
                               └→ regenerated
```

`approved` means the agent reviewed the result inside the application. It does not mean the system sent an email.

## 15. Example execution

Input:

```text
We are pre-approved up to $550k and want a 3-bedroom single-family home.
We would like to move in about six months. A garage and a walkable area are
important. I work downtown, so I would prefer a commute under 35 minutes.
```

The system extracts budget, financing, beds, property type, timeline, garage, walkability, and commute. It validates those values, calculates a weighted score, filters and ranks towns, drafts a follow-up, and creates questions for the call. The UI displays all claims with evidence or source facts, and the agent edits or approves the drafts.

## 16. Definition of done

The complete system is ready when an authenticated agent can paste buyer text, watch node progress, review evidence-backed profile fields, inspect deterministic score and town matches, edit an email and call brief, save the result, and manage the lead through the pipeline without automatic outbound communication.

## 17. UI/UX design direction

### Design inspiration

The interface should feel like a calm, focused CRM workspace rather than a generic chatbot. The visual direction combines:

- Modern CRM dashboards such as Linear, Attio, and HubSpot for information hierarchy.
- Editorial real-estate presentation for town cards and buyer preferences.
- Command-center layouts for prioritization and next actions.
- Soft natural greens, warm neutrals, and clear signal colors that feel appropriate for home buying.

The product should communicate: “the system has organized the work; the agent remains in control.”

### Visual language

- Primary background: warm, very light green-gray.
- Navigation: deep forest green.
- Primary action: fresh leaf green.
- Cards: white with restrained borders and soft shadows.
- Text: dark green-gray rather than pure black.
- Status colors:
  - Hot: coral/red-orange.
  - Warm: amber.
  - Nurture: muted blue.
  - Cold: neutral gray.
- Typography: highly readable sans-serif with strong numerical hierarchy.
- Body text should be at least 16px where possible.
- Labels and metadata should remain readable and not be reduced to tiny text.

Use color as a supporting signal, not the only signal. Every tier and state should also have text labels, icons, or patterns.

### Layout principles

- Persistent left navigation for workspace-level areas.
- Spacious main content area with a clear page title and context line.
- Two-column desktop layouts for intake and pipeline snapshots.
- Stacked layouts on smaller screens.
- Cards group related decisions without hiding important evidence.
- Primary action is visually clear on every task screen.
- Secondary actions remain available but quiet.
- Avoid decorative elements that compete with lead information.

## 18. Product screens

### 18.1 Login

Purpose: provide lightweight demo authentication.

UI elements:

- Product mark and short value statement.
- Email and password fields.
- Sign-in button.
- Demo environment label.
- Clear error state without exposing authentication details.

### 18.2 Leads dashboard

Purpose: help the agent decide who needs attention first.

Layout:

```text
┌──────────────┬─────────────────────────────────────────────┐
│ Navigation   │ Page title                  Add lead button  │
│              ├─────────────────────────────────────────────┤
│ Pipeline     │ KPI strip: active · hot · needs follow-up  │
│ Analytics    ├─────────────────────────────────────────────┤
│ Settings     │ Search · tier filter · stage filter · sort  │
│              ├─────────────────────────────────────────────┤
│              │ Lead table or Kanban board                  │
└──────────────┴─────────────────────────────────────────────┘
```

Table fields:

- Buyer name.
- Tier badge.
- Numeric score.
- Pipeline stage.
- Last contact.
- Top town.
- Next best action.

Interactions:

- Search by name or town.
- Filter by tier and stage.
- Sort by score or last contact.
- Toggle table/Kanban view.
- Quick-add a lead.
- Open a lead detail record.

### 18.3 New lead / Analyze

Purpose: make the first action obvious and low friction.

Layout:

- Buyer name field.
- Source-type selector: chat, call notes, email, intake form.
- Large paste area with example placeholder.
- Optional agent context or notes.
- Privacy reminder.
- Analyze button.

While running, replace the static button state with a compact progress panel:

```text
Analyzing buyer conversation
✓ Ingested input
✓ Extracted preferences
● Checking gaps and consistency
○ Scoring lead
○ Matching towns
○ Drafting follow-up
```

The progress panel should show meaningful workflow language rather than raw technical node names.

### 18.4 Lead detail

Purpose: provide one place to review and act on the lead.

Header:

- Buyer name.
- Tier badge and score.
- Stage selector.
- Last-contact date.
- Edit and regenerate controls.

Tabs:

1. Profile
2. Score
3. Towns
4. Email
5. Call brief
6. Activity

### 18.5 Profile tab

Each field should show:

```text
Budget
$550,000 maximum                     [Edit]
Evidence: “We are pre-approved up to $550k.”
```

Unknown values should display as `Not provided`, never as a guessed value. Evidence should be visually adjacent to the field and expandable when long.

### 18.6 Score tab

Use a score summary at the top, followed by a horizontal or vertical breakdown:

```text
Lead score 78 / 100        Warm

Financial readiness    27 / 30   Pre-approved and budget stated
Timeline urgency       18 / 25   Six-month target mentioned
Intent and engagement  16 / 20   Specific requirements provided
Clarity                 11 / 15   One commute detail is missing
Fit and feasibility      6 / 10   Town fit needs confirmation
```

Risks and missing information should be separated from positive reasons so the agent can act on them.

### 18.7 Towns tab

Town cards should show:

- Rank.
- Town name and region.
- Match score.
- Why it fits.
- Source facts used.
- Potential mismatch or open question.

Avoid presenting a match as an objective truth. Use language such as `Suggested starting point` and `Based on stated preferences`.

### 18.8 Email tab

The email area should feel like an editor, not a send composer.

Controls:

- Subject input.
- Body editor.
- Short/standard length toggle.
- Tone selector.
- Copy button.
- Open in mail client button.
- Save edits button.

Required visible labels:

- `Draft`.
- `Agent review required`.
- `Nothing sends automatically`.

There should be no primary button labelled `Send` in v1.

### 18.9 Call brief tab

Organize the brief into action blocks:

- Suggested opener.
- What to confirm.
- Questions to ask.
- Likely objections.
- Gaps to close.
- Next best action.

Add a print-friendly mode that removes navigation and nonessential controls.

## 19. Interaction states

Every workflow screen must define these states:

- Empty: explain what the agent can do next.
- Loading: show progress and preserve the input.
- Complete: show results and next action.
- Partial: show successful sections and identify failed sections.
- Needs more information: show clarifying questions.
- Rate limited: explain that retry is possible without exposing provider internals.
- Safety review: explain that a section is held for review.
- Save success: confirm the edit without disrupting the workflow.
- Unsaved changes: warn before navigation.

## 20. UX mapping to backend workflow

| Backend state/event | UI behavior |
|---|---|
| `created` | Show analysis request accepted |
| `queued` | Show waiting state |
| `ingest_started` | Show input preparation |
| `extract_completed` | Show profile extraction complete |
| `validate_completed` | Show gaps and consistency check |
| `score_completed` | Reveal score section |
| `match_completed` | Reveal town cards |
| `email_completed` | Reveal draft email |
| `brief_completed` | Reveal call brief |
| `partial` | Keep successful sections, show retry controls |
| `needs_more_info` | Show clarifying-question panel |
| `analysis_completed` | Show review summary and edit actions |
| `edit_saved` | Show confirmation and update activity timeline |
| `safety_review` | Hold affected content and show review notice |

The UI should progressively reveal sections as they become available while keeping the final result stable when all nodes complete.

## 21. Design system components

Reusable components should include:

- App shell.
- Sidebar navigation.
- Page header.
- KPI card.
- Tier badge.
- Score ring.
- Progress stepper.
- Evidence field.
- Editable field row.
- Town match card.
- Draft editor.
- Call brief section.
- Activity timeline.
- Empty state.
- Error state.
- Confirmation toast.
- Modal for regeneration and destructive actions.

Components should support keyboard navigation, visible focus states, and consistent loading/error behavior.

## 22. Accessibility and responsive behavior

- Use semantic headings and landmarks.
- Keep contrast high enough for body text and status labels.
- Do not rely on color alone for tiers or errors.
- Ensure all controls have accessible labels.
- Support keyboard navigation across tabs, editors, and dialogs.
- Preserve focus after save, regenerate, and modal actions.
- Make tables usable on smaller screens through horizontal scrolling or responsive cards.
- Make the call brief printable.
- Respect reduced-motion preferences.

## 23. UX acceptance criteria

- A new agent can understand the dashboard without onboarding.
- The analyze action is visible without scrolling on desktop.
- Progress makes the wait understandable.
- Evidence is visible beside extracted fields.
- Unknown fields are clearly marked instead of guessed.
- Every generated output visibly says it is a draft.
- The agent can edit and save every AI-generated section.
- No email-send action appears in the v1 primary workflow.
- Partial failures do not erase successful results.
- The interface works at desktop and tablet widths.
