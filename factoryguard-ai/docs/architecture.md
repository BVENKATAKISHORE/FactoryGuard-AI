# FactoryGuard AI — Technical Architecture

**Status:** Approved architecture baseline; delivered implementation and known
deviations are documented in the project README  
**Product:** AI-Powered Manufacturing Production Disruption Early Warning and
Decision Intelligence Platform

## 1. Executive and operational intent

FactoryGuard AI is a decision-support system for plant leadership. It brings
production, equipment, material, quality, workforce, and order signals into one
operational picture; identifies developing risks; explains the evidence and
business exposure; and compares practical responses before a disruption becomes
critical.

The primary decision flow is:

1. **Observe:** Show current plant/line status, recent changes, constraints, and
   active alerts, with data freshness and source visible.
2. **Anticipate:** Estimate disruption risk over a stated prediction horizon and
   rank the at-risk assets, lines, and orders.
3. **Explain:** Show the contributing signals, their observed values, time
   windows, and whether each is measured, derived, or simulated.
4. **Quantify:** Estimate affected output, orders, delivery exposure, and
   financial impact, with assumptions and uncertainty disclosed.
5. **Decide:** Compare feasible corrective actions with a no-action baseline,
   including estimated outcomes, cost, residual risk, and operational
   constraints.
6. **Follow through:** Assign an action, record acknowledgement and status,
   escalate overdue alerts, and retain an auditable decision history.

The system advises; authorized people approve and execute actions. It does not
silently change machine controls, production schedules, or customer commitments.

## 1.1 Delivered implementation boundary

The current hackathon build follows the modular-monolith boundary, but is a
first local implementation rather than a production deployment. Its delivered
file map, Windows setup, and actual root-level API paths are maintained in the
[README](../README.md). In particular:

- The API currently uses root-level routes such as `/machines` and `/predict`,
  not the proposed `/api/v1` prefix in this architecture.
- Production, machine, inventory, maintenance, quality, orders, users,
  predictions, risk snapshots, alerts, recommendations, simulations, and audit
  events are represented in SQLAlchemy/SQLite. Workforce constraints are
  represented as synthetic staffing-gap observations; there is no separate
  workforce/shift model yet.
- The model is a Random Forest trained and evaluated with a chronological
  holdout on generated records. Its class probability is not calibrated for
  real factory use. Operational risk is also calculated as a separate,
  explainable score.
- Recommendation and simulation factors are hypotheses and assumptions, not
  measured intervention efficacy. Simulation ranks its feasible scenarios by
  synthetic expected exposure. Human approval is required; the application
  does not dispatch machine, schedule, or customer-order changes.
- Alert creation is initiated through an API/UI action; automatic polling,
  external notifications, and time-based escalation workers are not included.
- A focused SQLite compatibility migration exists for the earlier local alert
  table. The project does not yet include a general schema-migration framework.

## 2. Scope and design principles

- Deliver a locally runnable Windows hackathon application using Streamlit,
  FastAPI, Python, scikit-learn, Pandas, NumPy, Plotly, SQLAlchemy, SQLite, and
  Pytest.
- Use a **modular monolith**: a separately run Streamlit client and FastAPI
  service, with clear internal service boundaries. This keeps local setup
  manageable while avoiding an all-in-one UI/database implementation.
- FastAPI is the application and data-access boundary. Streamlit calls its
  versioned HTTP API; it must not access the database or import backend
  internals directly.
- Keep operational records, derived indicators, model outputs, recommendations,
  and user decisions distinguishable and traceable.
- Make data quality, missingness, timestamps, model limitations, and financial
  assumptions visible. A stale or incomplete signal must not look like a
  confident prediction.
- Generate synthetic data through reproducible generators and scenario
  parameters. Dashboard values are queried or computed from persisted data,
  never maintained as presentation-only constants.
- Start with transparent, testable baselines. Do not claim model accuracy or
  real-world predictive capability without a held-out evaluation on
  representative labeled data.

### Out of scope for the first implementation

Direct PLC/SCADA/MES/ERP integrations, automated equipment control, production
schedule write-back, external notification delivery, and enterprise SSO are
future integration concerns. The initial system uses synthetic operational
events and local demonstration authentication, with interfaces designed so
these can be integrated later.

## 3. Architecture and data flow

```text
 Plant user
     |
     v
 Streamlit UI (pages, shared components, API client)
     | HTTP/JSON; authentication token
     v
 FastAPI /api/v1 (validation, authentication, role checks, OpenAPI/Swagger)
     |
     v
 Application services
   |-- Monitoring and dashboard aggregation
   |-- Prediction and anomaly analysis
   |-- Impact calculation and order exposure
   |-- Recommendation comparison and simulation
   |-- Alerts, escalation, reporting, audit
     |                         |
     v                         v
 Repositories / SQLAlchemy   ML package (features, train, infer, evaluate)
     |                         |
     v                         v
 SQLite operational store   Versioned local model artifacts/metadata
     ^
     |
 Synthetic data generator / seed command
```

### Component responsibilities

| Component | Owns | Must not own |
|---|---|---|
| Streamlit frontend | Navigation, role-aware presentation, input collection,
  charts, user-triggered workflows | Database sessions, prediction logic,
  financial calculations, authorization decisions |
| FastAPI API | HTTP contracts, request validation, authentication, RBAC,
  error mapping, Swagger/OpenAPI | UI rendering or duplicated business rules |
| Services | Use cases and orchestration across repositories and ML | Direct
  Streamlit dependencies |
| Repositories | SQLAlchemy persistence queries and transactions | Business
  policy or UI-specific formatting |
| SQLAlchemy models / SQLite | Durable local operational and audit records | ML
  feature engineering |
| ML package | Reproducible feature preparation, model training/inference,
  anomaly scores, evaluation metadata | Direct DB writes or user authorization |
| Synthetic-data package | Reproducible, internally consistent demo events and
  scenarios | Production claims or hardcoded dashboard totals |

### Request and persistence rules

- API routes depend on services; services depend on repositories and narrowly
  defined ML functions. Avoid circular imports.
- Use SQLAlchemy sessions per request/operation and explicit commit/rollback
  boundaries. Store timestamps in UTC and convert for display at the frontend.
- Validate API inputs with typed Pydantic schemas, enforce enum/range/date
  constraints, and return actionable HTTP errors. Do not swallow exceptions or
  return success-shaped defaults.
- Paginate time-series and report endpoints; filter by plant, line, asset, time
  range, and alert state where relevant.
- Give records stable IDs, creation/update timestamps, and source/provenance
  fields. Store generated prediction and decision snapshots so a later model
  run does not rewrite the history of what management saw.

## 4. Decision intelligence

### 4.1 Risk and disruption prediction

Each prediction is scoped to an asset or production line and a defined horizon.
The response includes the risk category/score, prediction timestamp, horizon,
supporting signals, model/version, and a data-quality indicator.

The first ML baseline should be a scikit-learn classification pipeline trained
on generated labeled disruption examples, with a simple baseline retained for
comparison. Labels and features should represent operational outcomes such as
unplanned downtime or a material-caused production delay within the horizon.
Split evaluation data by time or scenario (not random row leakage) and report
appropriate metrics only after running the evaluation. Synthetic-only results
must be explicitly labeled as synthetic and must not be presented as plant
performance.

Model scores are not automatically calibrated probabilities. Until suitable
calibration and validation exist, show a named **risk score/category**, not a
misleading probability. The feature/contributor view is an evidence summary;
it must not imply causal proof.

### 4.2 Anomaly detection

Use a scikit-learn anomaly baseline such as Isolation Forest over documented,
normalized features (for example cycle time, scrap rate, downtime frequency,
temperature/vibration where supplied). Return the score, threshold/category,
features used, and time window. Thresholds should be configurable and evaluated
against generated scenarios. An anomaly means unusual relative to the modeled
baseline, not necessarily a failure.

### 4.3 Business impact and order exposure

Calculate impact from persisted and explicitly named inputs, not an opaque
dashboard constant. For a disruption scenario, estimate:

- affected production quantity and recovery delay;
- orders exposed based on line/product routing, due date, planned quantity, and
  available inventory/material allocation;
- lateness exposure and service-risk category;
- estimated lost contribution, contractual/expedite costs where configured,
  quality scrap/rework, and recovery/action costs.

Separate known values from assumptions. Show the formula, units, estimate range
or confidence qualifier, currency, and data timestamp. Where required inputs
are absent, display an incomplete estimate and the missing inputs instead of
inventing a value. Financial estimates are decision support, not accounting
records.

### 4.4 Recommendations and no-action comparison

Generate candidate actions from a bounded, explainable action catalog and
operational rules, for example inspection, preventive maintenance, material
expediting/substitution, qualified cross-training/reassignment, schedule
resequencing, or quality containment. Each candidate states prerequisites,
owner role, estimated lead time/cost, risk reduction assumption, affected orders,
and residual risk.

Evaluate each feasible option and the **no action** baseline using the same
impact model and scenario assumptions. Rank options by configurable business
objectives (for example minimize expected loss while respecting safety,
qualification, inventory, and delivery constraints). Show why an action is
feasible, its trade-offs, what assumptions drive its estimate, and what outcome
is expected if no action is taken. Do not present an action as guaranteed or
execute it automatically.

### 4.5 What-if simulation

Create a simulation from a saved/current operational snapshot, apply user-chosen
assumption changes or candidate actions, and recalculate impact, order exposure,
and residual risk. Persist simulation inputs and outputs with their timestamp
and model/calculation versions. Simulations must be clearly labeled as
scenario estimates and must not mutate source operational facts.

## 5. Data model and synthetic data

Initial SQLite entities (each persisted entity maps to a SQLAlchemy model and
repository as indicated in the file map):

| Entity | Important information |
|---|---|
| User | Username, password hash, role, active state; never store plaintext
  passwords |
| Plant / production line | Plant and line identity, timezone, operating
  context |
| Machine | Asset identity, line, state, operating counters, last service |
| Production record | Timestamped target/actual output, cycle time, downtime,
  reason/source |
| Inventory / material lot | Material identity, available/allocated quantity,
  lead time, supplier and freshness |
| Customer order | Product/line requirements, quantity, due date, priority,
  contribution/penalty assumptions if provided |
| Quality inspection | Timestamped measurements, defect/scrap/rework result,
  product/line and source |
| Workforce / shift | Shift coverage, required/available skill counts,
  qualification and time window |
| Disruption event | Type, asset/line, start/end, severity, cause/label and source |
| Prediction snapshot | Scope, horizon, score/category, contributors, model and
  input snapshot metadata |
| Recommendation / action | Candidate and assigned action, rationale,
  prerequisites, status, owner, estimated outcome |
| Alert | Rule/severity, linked risk, acknowledgement, escalation and lifecycle
  timestamps |
| Simulation | Snapshot reference, scenario inputs, calculated outcomes,
  versions and creator |
| Audit event | Actor, action, target, time and non-sensitive change context |

The generator should produce referentially consistent time-series and
cross-domain scenarios: normal operation, gradual degradation, sudden
equipment failure, delayed material, quality drift, staffing shortage, and
demand-priority change. Use a seed/CLI option for reproducibility and scenario
parameters for variation. Keep generated data under `data/` and exclude local
database/model outputs from version control. Preserve the generating seed and
scenario metadata when practical.

## 6. API contract outline

All application endpoints are versioned under `/api/v1`. FastAPI provides the
interactive API documentation at `/docs` and OpenAPI schema at `/openapi.json`.
Health and readiness endpoints are unauthenticated; application data endpoints
require an authenticated user and role authorization.

| Route group | Example operations | Main purpose |
|---|---|---|
| `/auth` | `POST /login`, `GET /me`, `POST /logout` | Session/token lifecycle and
  current role |
| `/dashboard` | `GET /summary`, `GET /trends` | Live summary and trends derived
  from stored records |
| `/factory` | `GET /status`, `GET /machines`, `GET /lines` | Monitoring,
  filtering and drill-down |
| `/predictions` | `GET /risks`, `POST /run` | Retrieve snapshots and trigger
  authorized prediction refresh |
| `/anomalies` | `GET /`, `POST /run` | Retrieve and calculate anomaly signals |
| `/impact` | `GET /orders`, `POST /estimate` | Order exposure and transparent
  impact estimates |
| `/recommendations` | `GET /`, `POST /evaluate`, `POST /{id}/assign` | Compare,
  assign and track corrective options |
| `/alerts` | `GET /`, `POST /{id}/acknowledge`, `POST /{id}/escalate` | Alert
  lifecycle and escalation |
| `/simulations` | `POST /`, `GET /{id}` | Create and retrieve immutable what-if
  scenarios |
| `/reports` | `GET /`, `GET /export` | Filtered analytics and report export |
| `/admin/users` | `GET /`, `POST /`, `PATCH /{id}` | Administrator-controlled
  user and role management |

Names and payloads are architecture-level contracts; finalize typed request and
response schemas during implementation. Use consistent error payloads, status
codes, pagination, and UTC timestamps.

## 7. User roles and access boundaries

Enforce authorization in FastAPI, not only by hiding Streamlit controls.

| Role | Intended access |
|---|---|
| Executive | Cross-plant/plant KPI, financial exposure, risk and report
  read-only views |
| Plant manager | Plant-wide monitoring, decision comparison, action assignment,
  escalation and reports |
| Supervisor | Assigned line/shift monitoring, acknowledgement and operational
  action updates |
| Maintenance | Equipment risks, maintenance recommendations and assigned
  maintenance actions |
| Planner | Materials, schedules, order exposure and permitted scenario
  analysis |
| Administrator | User/role management and application configuration; no
  implicit business approval authority |

For the hackathon build, use securely hashed passwords and a documented local
login/bootstrap flow. Do not commit credentials or secrets. Use short-lived
signed access tokens (or another single, clearly implemented session strategy),
validate them on protected API routes, and keep token handling out of URLs and
logs. Record security-relevant changes in the audit trail.

## 8. Required modules mapped to the design

1. **Executive Dashboard:** Plant/line status, top risks, alert counts, trend,
   order exposure, estimated impact, freshness and drill-through.
2. **Factory Monitoring:** Machine/line state, output versus target, downtime,
   material, quality and staffing signals with filters and timestamps.
3. **AI Disruption Prediction:** Risk-ranked scope/horizon, evidence,
   limitations, and stored model-versioned snapshots.
4. **Anomaly Detection:** Unusual process readings/events, method/threshold,
   contributing measurements and review state.
5. **Business Impact Analysis:** Affected orders, estimated delay/output loss,
   financial components, assumptions and incomplete-input warnings.
6. **AI Recommendation Engine:** Feasible actions ranked against shared
   objective, constraints, cost, estimated benefit and residual risk.
7. **Smart Alerts and Escalations:** Configurable thresholds, severity,
   acknowledgement, assignment, escalation timing and audit history.
8. **What-If Simulation:** Compare action/scenario options to no action with
   assumptions and saved results.
9. **Reports and Analytics:** Filtered operational/risk trends and exportable
   summaries backed by API data.
10. **User Authentication and Role-Based Access:** Login, role-aware UI, API
    enforcement, user administration and auditable actions.

Every page should have a defined loading, empty, stale-data, validation-error,
and API-error state. Views should identify their selected plant, time window,
units, and last update.

## 9. Alerts and escalation policy

Evaluate alerts from persisted risk/anomaly/constraint results using
configurable thresholds and rules. De-duplicate repeated alerts for the same
scope and condition, but retain history. Define severity, responsible role,
acknowledgement state, due/escalation time, and resolution outcome. The initial
implementation should surface in-app alerts and simulate escalation; real email,
SMS, Teams, or paging connectors are explicitly later integrations.

## 10. Quality, security, and operational requirements

- **Windows setup:** Use a supported Python virtual environment and
  `python -m` entry points; use a PowerShell launcher only if it simplifies the
  documented local workflow. Keep paths/configuration portable through settings.
- **Configuration:** Centralize environment-backed settings (database URL,
  token signing secret, token expiry, demo mode, log level). Provide safe
  examples only; fail clearly when required secrets are absent outside demo
  mode.
- **SQLite:** Appropriate for a single-user/local hackathon demo. Enable foreign
  keys, use transactions, and document that multi-user production deployments
  should migrate to a server database.
- **Security:** Hash credentials, validate and authorize every protected
  operation, avoid logging secrets/tokens, restrict CORS to configured origins,
  and audit consequential actions.
- **Resilience:** Expose health/readiness, report database/API failures clearly,
  and distinguish unavailable data from zero-valued data.
- **Observability:** Structured logs should include request/correlation ID and
  operation context without sensitive fields. Track model and data provenance.
- **Performance:** Bound API result sizes, compute dashboard aggregates in
  services/queries, and avoid retraining a model on every page render.
- **Accessibility/usability:** Use clear severity labels in addition to color,
  explain domain terms, show units, and support role-appropriate drill-down.
- **No fabricated metrics:** Evaluation results come from runnable evaluation
  code and are labeled with dataset/split/version. If data is insufficient,
  report that limitation rather than inventing performance.

## 11. Test strategy and acceptance gates

- **Unit:** Feature preparation, risk categorization, anomaly handling,
  financial calculations, action feasibility/ranking, authorization policies,
  and input validation, including missing/stale/edge-case data.
- **API:** Authentication and RBAC per role, request/response validation, error
  cases, persistence behavior, filtering, and API routes using a temporary
  SQLite database.
- **Integration:** Exercise service → repository → database and frontend API
  client → FastAPI flows; verify a synthetic scenario can be seeded, queried,
  analyzed, and displayed without hand-entered dashboard totals.
- **ML:** Deterministic preprocessing/inference, no target leakage in split,
  model metadata persistence, and evaluation output shape. Do not assert a
  made-up accuracy threshold.
- **Workflow:** End-to-end journey from risk discovery through impact review,
  action/no-action comparison, assignment/acknowledgement, and report.

Implementation is ready for demonstration when all ten modules use API-backed
data; a reproducible synthetic scenario traverses the full decision flow;
role restrictions are enforced server-side; missing/stale data is apparent;
no-action and candidate actions use a common impact basis; and focused tests
pass.

## 12. Original package decomposition (reference only)

The initial architecture proposed a `src/factoryguard/` package. The approved
implementation request instead specifies a top-level `backend/` layout. That
requested layout is now the implementation baseline; the actual current tree
and file responsibilities are maintained in the project
[README](../README.md). The tree below is retained as a conceptual decomposition
reference only and does not describe the current filesystem.

```text
factoryguard-ai/
|-- README.md
|-- .gitignore
|-- .env.example
|-- pyproject.toml
|-- requirements.txt
|-- run_local.ps1
|-- docs/
|   |-- architecture.md
|   `-- data_dictionary.md
|-- data/
|   `-- .gitkeep
|-- frontend/
|   |-- app.py
|   |-- components/
|   |   |-- layout.py
|   |   |-- kpi_cards.py
|   |   |-- charts.py
|   |   `-- filters.py
|   |-- pages/
|   |   |-- 1_Executive_Dashboard.py
|   |   |-- 2_Factory_Monitoring.py
|   |   |-- 3_Disruption_Prediction.py
|   |   |-- 4_Anomaly_Detection.py
|   |   |-- 5_Business_Impact.py
|   |   |-- 6_Recommendations.py
|   |   |-- 7_Alerts_and_Escalations.py
|   |   |-- 8_What_If_Simulation.py
|   |   |-- 9_Reports_and_Analytics.py
|   |   `-- 10_User_Access.py
|   `-- services/
|       |-- api_client.py
|       `-- auth_state.py
|-- src/
|   `-- factoryguard/
|       |-- __init__.py
|       |-- main.py
|       |-- api/
|       |   |-- __init__.py
|       |   `-- v1/
|       |       |-- __init__.py
|       |       |-- router.py
|       |       `-- endpoints/
|       |           |-- __init__.py
|       |           |-- health.py
|       |           |-- auth.py
|       |           |-- dashboard.py
|       |           |-- factory.py
|       |           |-- predictions.py
|       |           |-- anomalies.py
|       |           |-- impact.py
|       |           |-- recommendations.py
|       |           |-- alerts.py
|       |           |-- simulations.py
|       |           |-- reports.py
|       |           `-- users.py
|       |-- core/
|       |   |-- config.py
|       |   |-- security.py
|       |   |-- permissions.py
|       |   |-- logging.py
|       |   `-- exceptions.py
|       |-- db/
|       |   |-- base.py
|       |   `-- session.py
|       |-- models/
|       |   |-- user.py
|       |   |-- factory.py
|       |   |-- production.py
|       |   |-- supply.py
|       |   |-- quality.py
|       |   |-- workforce.py
|       |   |-- disruption.py
|       |   |-- decision.py
|       |   `-- audit.py
|       |-- repositories/
|       |   |-- identity.py
|       |   |-- factory.py
|       |   |-- operations.py
|       |   `-- decisions.py
|       |-- schemas/
|       |   |-- common.py
|       |   |-- auth.py
|       |   |-- dashboard.py
|       |   |-- factory.py
|       |   |-- prediction.py
|       |   |-- impact.py
|       |   |-- recommendation.py
|       |   |-- alert.py
|       |   |-- simulation.py
|       |   `-- report.py
|       |-- services/
|       |   |-- auth.py
|       |   |-- dashboard.py
|       |   |-- factory.py
|       |   |-- prediction.py
|       |   |-- anomaly.py
|       |   |-- impact.py
|       |   |-- recommendation.py
|       |   |-- alert.py
|       |   |-- simulation.py
|       |   |-- report.py
|       |   `-- audit.py
|       |-- ml/
|       |   |-- features.py
|       |   |-- disruption_model.py
|       |   |-- anomaly_model.py
|       |   |-- training.py
|       |   `-- evaluation.py
|       `-- seed/
|           |-- synthetic_data.py
|           `-- seed_database.py
`-- tests/
    |-- conftest.py
    |-- unit/
    |   |-- test_features.py
    |   |-- test_impact.py
    |   |-- test_recommendations.py
    |   `-- test_permissions.py
    |-- api/
    |   |-- test_auth_api.py
    |   `-- test_operational_api.py
    `-- integration/
        |-- test_decision_workflow.py
        `-- test_frontend_api_client.py
```

### Root and documentation files

| File | Purpose |
|---|---|
| `README.md` | Project summary, architecture link, and eventually the Windows
  setup/run/test instructions |
| `.gitignore` | Exclude virtual environments, caches, local secrets, generated
  SQLite databases, and generated model artifacts |
| `.env.example` | Names and safe example values for required configuration;
  contains no usable secrets |
| `pyproject.toml` | Python project metadata and pytest/tool configuration |
| `requirements.txt` | Runtime dependency pins/constraints for reproducible
  installation |
| `run_local.ps1` | Optional Windows PowerShell helper to start API and Streamlit
  consistently |
| `docs/architecture.md` | This architecture baseline and implementation
  boundaries |
| `docs/data_dictionary.md` | Planned field definitions, units, enumerations,
  provenance, and synthetic-data assumptions |
| `data/.gitkeep` | Keep the local data directory present while excluding
  generated database/data files |

### Frontend files

| File | Purpose |
|---|---|
| `frontend/app.py` | Streamlit entry point, page configuration, shared
  navigation, and authentication gate |
| `frontend/components/layout.py` | Shared page header, plant/time context, and
  common layout helpers |
| `frontend/components/kpi_cards.py` | Reusable KPI display with units,
  freshness, and status text |
| `frontend/components/charts.py` | Shared Plotly chart builders for consistent
  legends, labels, and empty states |
| `frontend/components/filters.py` | Reusable validated plant/line/time and
  status filters |
| `frontend/pages/1_Executive_Dashboard.py` | Executive overview and drill-down
  into current risks, trends, alerts, and impact |
| `frontend/pages/2_Factory_Monitoring.py` | Filterable plant, line, machine,
  production, material, quality, and shift monitoring |
| `frontend/pages/3_Disruption_Prediction.py` | Risk-ranked prediction view,
  horizon, evidence, data quality, and model metadata |
| `frontend/pages/4_Anomaly_Detection.py` | Anomaly results, thresholds,
  supporting readings, and review state |
| `frontend/pages/5_Business_Impact.py` | Affected customer orders, delay and
  financial breakdown, assumptions, and missing-input warnings |
| `frontend/pages/6_Recommendations.py` | Candidate action comparison, rationale,
  feasibility, residual risk, and assignment workflow |
| `frontend/pages/7_Alerts_and_Escalations.py` | Alert inbox, acknowledgement,
  assignment, escalation, and lifecycle history |
| `frontend/pages/8_What_If_Simulation.py` | Scenario inputs, no-action/action
  comparison, and saved simulation results |
| `frontend/pages/9_Reports_and_Analytics.py` | Date/plant-filtered trends and
  downloadable report views |
| `frontend/pages/10_User_Access.py` | Role-appropriate login/account controls
  and administrator user management |
| `frontend/services/api_client.py` | Typed-by-convention HTTP calls, timeout
  handling, token attachment, and clear API error translation |
| `frontend/services/auth_state.py` | Streamlit session authentication state
  and logout behavior; not the source of authorization truth |

### Backend files

| File | Purpose |
|---|---|
| `src/factoryguard/__init__.py` | Package marker and package-level metadata |
| `src/factoryguard/main.py` | FastAPI app construction, middleware, startup
  wiring, router registration, and Swagger configuration |
| `api/__init__.py`, `api/v1/__init__.py`, `api/v1/endpoints/__init__.py` | Mark
  API directories as importable Python packages |
| `api/v1/router.py` | Assemble and version all endpoint routers under `/api/v1` |
| `api/v1/endpoints/health.py` | Liveness/readiness checks without exposing
  sensitive configuration |
| `api/v1/endpoints/auth.py` | Login, current-user, and logout HTTP contracts |
| `api/v1/endpoints/dashboard.py` | Dashboard summary and trend API contracts |
| `api/v1/endpoints/factory.py` | Plant, line, machine, and operational-status
  API contracts |
| `api/v1/endpoints/predictions.py` | Risk retrieval and authorized prediction
  refresh contracts |
| `api/v1/endpoints/anomalies.py` | Anomaly retrieval and analysis contracts |
| `api/v1/endpoints/impact.py` | Order exposure and business impact contracts |
| `api/v1/endpoints/recommendations.py` | Candidate evaluation and action
  assignment contracts |
| `api/v1/endpoints/alerts.py` | Alert list, acknowledgement, and escalation
  contracts |
| `api/v1/endpoints/simulations.py` | What-if creation and retrieval contracts |
| `api/v1/endpoints/reports.py` | Filtered report and export contracts |
| `api/v1/endpoints/users.py` | Administrator-only user and role management
  contracts |
| `core/config.py` | Typed environment-backed application settings and safe
  startup validation |
| `core/security.py` | Password hashing and token creation/validation helpers |
| `core/permissions.py` | Central role-to-operation policy and reusable
  authorization dependencies |
| `core/logging.py` | Structured logging setup and sensitive-field exclusions |
| `core/exceptions.py` | Domain exceptions and consistent API error mapping |
| `db/base.py` | SQLAlchemy declarative base and model metadata registration |
| `db/session.py` | Engine/session creation, request-scoped session dependency,
  and transaction lifecycle |
| `models/user.py` | User, role, and account-state persistence mapping |
| `models/factory.py` | Plant, production-line, and machine persistence mappings |
| `models/production.py` | Production and downtime record mappings |
| `models/supply.py` | Material, inventory, allocation, and supplier mappings |
| `models/quality.py` | Inspection, defect, scrap, and rework mappings |
| `models/workforce.py` | Shift coverage and workforce qualification mappings |
| `models/disruption.py` | Disruption event and prediction snapshot mappings |
| `models/decision.py` | Alert, recommendation/action, and simulation mappings |
| `models/audit.py` | Append-oriented audit event mapping |
| `repositories/identity.py` | User lookup and account persistence queries |
| `repositories/factory.py` | Plant, line, and machine persistence queries |
| `repositories/operations.py` | Production, supply, quality, workforce,
  order, and disruption queries |
| `repositories/decisions.py` | Prediction, alert, recommendation, simulation,
  report, and audit persistence queries |
| `schemas/common.py` | Shared pagination, timestamp, error, and enum schemas |
| `schemas/auth.py` | Authentication request, token, and user response schemas |
| `schemas/dashboard.py` | Dashboard summary and trend response schemas |
| `schemas/factory.py` | Plant, line, machine, and operational signal schemas |
| `schemas/prediction.py` | Risk prediction and anomaly request/response schemas |
| `schemas/impact.py` | Impact assumptions, order exposure, and estimate schemas |
| `schemas/recommendation.py` | Candidate action, comparison, and assignment
  schemas |
| `schemas/alert.py` | Alert state and lifecycle schemas |
| `schemas/simulation.py` | Scenario input and result schemas |
| `schemas/report.py` | Report filters, rows, and export schemas |
| `services/auth.py` | Authentication lifecycle and account-policy use cases |
| `services/dashboard.py` | Aggregate API-backed KPIs and trends from stored
  operational data |
| `services/factory.py` | Operational status and monitoring use cases |
| `services/prediction.py` | Feature snapshot, inference orchestration, and
  prediction persistence |
| `services/anomaly.py` | Anomaly calculation, thresholding, and result
  persistence |
| `services/impact.py` | Transparent production, order, and financial impact
  calculations |
| `services/recommendation.py` | Candidate generation, feasibility checks,
  action/no-action comparison, and assignment |
| `services/alert.py` | Alert rule evaluation, deduplication, acknowledgement,
  and escalation lifecycle |
| `services/simulation.py` | Immutable what-if scenario orchestration and
  result persistence |
| `services/report.py` | Filtered summaries and export-ready report data |
| `services/audit.py` | Audit event creation for consequential user actions |
| `ml/features.py` | Shared, versioned feature preparation and data-quality
  checks |
| `ml/disruption_model.py` | Disruption model loading, training interface, and
  inference contract |
| `ml/anomaly_model.py` | Anomaly model loading and scoring contract |
| `ml/training.py` | Reproducible training orchestration and artifact metadata |
| `ml/evaluation.py` | Time/scenario-aware evaluation and truthful metric output |
| `seed/synthetic_data.py` | Parameterized, reproducible, cross-domain synthetic
  scenario generation |
| `seed/seed_database.py` | Explicit CLI/bootstrap to initialize schema and
  populate generated demo records |

### Test files

| File | Purpose |
|---|---|
| `tests/conftest.py` | Shared fixtures for isolated temporary SQLite,
  FastAPI clients, and reproducible synthetic records |
| `tests/unit/test_features.py` | Feature preparation, missing-value, and
  temporal-split behavior |
| `tests/unit/test_impact.py` | Financial/order-impact formulas, units, and
  incomplete-input handling |
| `tests/unit/test_recommendations.py` | Action feasibility, ranking, trade-offs,
  and no-action comparison |
| `tests/unit/test_permissions.py` | Role policy allow/deny behavior |
| `tests/api/test_auth_api.py` | Login, token validation, and role-protected
  endpoint behavior |
| `tests/api/test_operational_api.py` | Operational API validation, filters,
  errors, and persistence contracts |
| `tests/integration/test_decision_workflow.py` | Synthetic disruption through
  prediction, impact, recommendation, alert/action, and report flow |
| `tests/integration/test_frontend_api_client.py` | API-client request,
  authentication, timeout, and error mapping behavior |

## 13. Follow-on implementation sequence

1. Install the declared dependencies, generate the CSV fixtures, and run the
   initial tests and API smoke checks.
2. Expand SQLite persistence beyond users and alerts to operational records,
   recommendations, action history, simulations, and audit events.
3. Strengthen business impact and recommendation assumptions with configurable
   plant inputs and explicit feasibility constraints.
4. Add held-out, time-aware model evaluation and persist model/data-version
   metadata before presenting prediction metrics.
5. Extract Streamlit modules into page files and add workflow/report export
   coverage.
6. Complete end-to-end role, error, freshness, and Windows run acceptance tests.

The initial implementation slice now provides the requested folder structure,
generated synthetic CSVs, basic API-backed views, local authentication,
transparent baseline analyses, alert persistence, and non-mutating simulation.
