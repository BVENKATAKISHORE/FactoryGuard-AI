# FactoryGuard AI

AI-Powered Manufacturing Production Disruption Early Warning and Decision
Intelligence Platform.

FactoryGuard AI is a local hackathon decision-support application for plant
leaders. It combines synthetic machine, production, maintenance, inventory,
quality, workforce-signal, and customer-order data to flag operational risk,
estimate possible business exposure, and compare management response options.
It is **not** connected to equipment controls and must not be used to make
real-world safety, production, customer, or financial commitments.

## Windows setup

Run all commands from the `FactoryGuard-AI` project root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` before first login:

- Set `AUTH_SECRET_KEY` to a unique random value. Generate one with
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- Set a unique `DEMO_PASSWORD` and optionally change `DEMO_USERNAME` and
  `DEMO_ROLE`. The example values are placeholders, not usable credentials.
- To use MySQL, install/start MySQL Server, create the `factoryguard` database,
  and set `DATABASE_URL` to
  `mysql+pymysql://factoryguard_app:URL_ENCODED_PASSWORD@127.0.0.1:3306/factoryguard?charset=utf8mb4`.
  Create a local MySQL user with access to that database, then put its real
  password only in your ignored `.env` file. URL-encode special characters in
  the password. On first API startup, SQLAlchemy creates the tables and the
  application seeds them from the six CSVs. Do not paste database credentials
  into chat or commit `.env`.
- Keep `.env` private. Do not expose the development API to a public network.

For a new local MySQL database, run this once in MySQL Workbench or the MySQL
client, replacing the example password with your own:

```sql
CREATE DATABASE factoryguard CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'factoryguard_app'@'localhost' IDENTIFIED BY 'replace-with-your-own-password';
GRANT ALL PRIVILEGES ON factoryguard.* TO 'factoryguard_app'@'localhost';
```

Then put that account and its URL-encoded password in `.env` as the
`DATABASE_URL` shown above. If you already have a MySQL account, use it instead
and grant it privileges on `factoryguard`.

Generate the synthetic datasets only if they are missing:

```powershell
python scripts\generate_data.py
```

Start the backend and frontend together:

```powershell
python run.py
```

The launcher opens separate consoles for the API and Streamlit, waits for them
to become healthy, and reuses either service if it is already running. Open the
Streamlit root URL (for local runs:
`http://127.0.0.1:8501/`) and sign in with the credentials configured in `.env`.
Use the grouped left-side navigation to switch workspaces; direct module URLs
return to the root app. FastAPI Swagger is at
`http://127.0.0.1:8000/docs`; API readiness and the active database dialect are
at `http://127.0.0.1:8000/health`. Train and chronologically evaluate the model
explicitly with `python scripts/train_model.py`; otherwise the first prediction
request trains it from available synthetic production records.

Run tests from the project root:

```powershell
python -m pytest
```

With `DATABASE_URL` blank, the application creates `data/factoryguard.db` on
first API startup and loads the CSV datasets into SQLite. With a MySQL URL, it
creates and seeds tables in the configured MySQL database instead. The
CSV-to-database bootstrap runs only when operational tables are empty; changing
the CSVs later does not overwrite existing records. To reseed, back up and
clear the chosen database before restarting the API. This also clears local
demo users, alerts, recommendations, simulations, and audit history. CSVs and
model artifacts remain separate from the database.

## Delivered capabilities

1. **Executive Dashboard:** database-backed KPIs, top machine risks, order and
   financial exposure, output-versus-target, quality trends, and machine-health
   distribution.
2. **Factory Monitoring:** machine/line filters, machine detail, sensor and
   downtime trends, and maintenance work-order status updates.
3. **AI Disruption Prediction:** Random Forest classification pipeline,
   transparent operational risk factors, ranked machines, and persisted
   prediction snapshots.
4. **Anomaly Detection:** Isolation Forest scores and observed evidence.
5. **Business Impact Analysis:** downtime, lost output, affected orders,
   inventory constraints, potential/expected exposure including at-risk order
   penalties, assumptions, and explicit separation from realized losses.
6. **AI Recommendations:** evidence-linked action hypotheses, department
   owners, intervention estimates where inputs exist, and approval/rejection
   tracking.
7. **Smart Alerts:** deduplication, severity, ownership, acknowledge/in-progress/
   resolve lifecycle, manual escalation, and audit history.
8. **What-If Simulation:** no-action, preventive-maintenance, rescheduling, and
   alternative-capacity comparisons; results and assumptions are persisted.
9. **Reports and Analytics:** API-backed CSV exports for operational, risk,
   decision, and audit data plus model evaluation details.
10. **Authentication and RBAC:** signed bearer tokens, PBKDF2 password hashes,
    admin-managed users, server-side role checks, and audit events.

The Streamlit app is an HTTP client only. FastAPI owns validation, auth,
authorization, database access, and application workflows. SQLite is suitable
for this single-machine demo; using MySQL supports a shared local database but
does not make the hackathon application production-ready.

## Synthetic data, ML, and interpretation

`scripts/generate_data.py` creates reproducible, cross-referenced datasets
(default seed `42`) for 12 machines, 1,440 four-hour production observations,
maintenance, four material records, quality inspections, and customer orders.
The generator plants a gradual equipment-degradation example to make the demo
flow observable. Re-running it replaces the CSV inputs; existing database rows
are not silently overwritten.

Preprocessing validates required columns, timestamps, labels, unique IDs,
machine/line/material/order references, and key numeric ranges; exact duplicate
production rows are removed. A Random Forest uses a scikit-learn imputation
pipeline and a chronological timestamp holdout. The disruption target is
derived from the next observation. Evaluation metrics are computed by the
training script and written to `models/evaluation.json`; no accuracy is
hard-coded or promised. The data and model are synthetic, and the reported
class probabilities are not calibrated for real factory use.

Operational risk is a separate, explainable business score. Risk contributors
are evidence, not proof of cause. Financial amounts are generated
demonstration estimates from order margins/penalties and explicitly stated
assumptions; missing inputs remain visible. Intervention reduction factors in
simulation are illustrative assumptions, not empirically validated outcomes.
Every recommendation and simulation requires human review; no production
schedule, machine, or customer record is automatically changed.

## API guide

Visit `/docs` for the live OpenAPI contract. Main routes include:

| Area | Routes |
|---|---|
| Readiness and authentication | `GET /health`, `POST /auth/login`, `GET /auth/me` |
| Users | `GET/POST /users`, `PATCH /users/{user_id}` (admin) |
| Executive and monitoring | `GET /dashboard`, `GET /machines`, `GET /machines/{machine_id}`, `GET /production/trends`, `GET/PATCH /maintenance` |
| AI | `GET /predictions`, `GET /anomalies`, `GET /model/evaluation`, `POST /predict`, `POST /model/train` |
| Impact and decisions | `GET/POST /impact`, `GET/POST /recommendations`, `POST /recommendations/{id}/decision` |
| Alerts | `GET /alerts`, `POST /alerts/evaluate`, lifecycle routes under `/alerts/{id}/...` |
| What-if | `POST /simulate` or `POST /simulations` |
| Reports and audit | `GET /reports/types`, `GET /reports?report_type=risks`, `GET /audit` |

Protected routes require an `Authorization: Bearer <token>` header. Role
permissions are enforced in the API, not merely by hiding UI controls. This
hackathon implementation uses root-level routes, rather than the `/api/v1`
prefix shown in the original architecture proposal.

## Project structure and file responsibilities

```text
FactoryGuard-AI/
|-- backend/
|   |-- main.py, config.py, database.py, models.py, schemas.py, auth.py
|   |-- data_quality.py, logging_setup.py, model_training.py
|   |-- prediction.py, risk_engine.py, anomaly_detection.py
|   |-- impact_analysis.py, recommendation.py, alert_engine.py, simulation.py
|   `-- services/
|       |-- analytics.py, audit.py, seed_database.py
|-- frontend/
|   |-- app.py, api_client.py, components.py
|   `-- pages/ (one Streamlit view per business module)
|-- data/ (six generated source CSVs and optional local SQLite database)
|-- models/ (local model and evaluation artifacts)
|-- scripts/ (synthetic data and model-training entry points)
|-- tests/ (unit and API tests)
|-- docs/architecture.md
|-- requirements.txt
|-- .env.example
`-- .gitignore
```

| File/folder | Responsibility |
|---|---|
| `backend/config.py` | Resolve project-relative paths and read environment-backed configuration |
| `backend/database.py` | SQLAlchemy engine/session setup, SQLite foreign keys, and legacy alert-table migration for SQLite/MySQL |
| `backend/models.py` | Persist operational records, users, predictions, alerts, recommendations, simulations, and audit events |
| `backend/schemas.py` | Pydantic request/response validation and role/data contracts |
| `backend/auth.py` | PBKDF2 password hashes, JWT access tokens, demo-user bootstrap, and API role dependencies |
| `backend/logging_setup.py` | Request IDs and structured logs without credential or payload logging |
| `backend/main.py` | FastAPI routes, authentication/RBAC wiring, error mapping, and service orchestration |
| `backend/data_quality.py` | Validate CSV schemas, normalize production timestamps, remove exact duplicate observations, check cross-file references |
| `backend/model_training.py` | Engineer features, chronological train/test evaluation, model/metric persistence |
| `backend/prediction.py` | Load trained estimator and infer synthetic disruption likelihoods |
| `backend/risk_engine.py` | Calculate bounded, explainable business-risk scores and signal explanations |
| `backend/anomaly_detection.py` | Fit/use Isolation Forest and return machine anomaly evidence |
| `backend/impact_analysis.py` | Estimate production loss, order exposure, recovery, inventory constraint, and financial impact |
| `backend/recommendation.py` | Build evidence-linked corrective-action hypotheses and approval requirements |
| `backend/alert_engine.py` | Alert rules, deduplication, lifecycle transitions, and role escalation |
| `backend/simulation.py` | Compare no-action and intervention scenarios without mutating factory facts |
| `backend/services/analytics.py` | Compose validated database queries and domain use cases for API handlers |
| `backend/services/seed_database.py` | Bootstrap SQLAlchemy operational tables from validated CSVs |
| `backend/services/audit.py` | Write audit records for authorized management/system actions |
| `frontend/app.py` | Streamlit login, navigation, backend status, role-aware page dispatch |
| `frontend/api_client.py` | HTTP-only API calls, bearer token handling, CSV downloads, and visible API errors |
| `frontend/components.py` | Shared page headers, styling, tables, and error presentation |
| `frontend/pages/executive.py` | KPI summary, risk register, exposure/output/quality trends, health mix |
| `frontend/pages/factory.py` | Machine drill-down, line/risk filters, downtime, and maintenance work orders |
| `frontend/pages/predictions.py`, `anomalies.py` | Model run/evaluation and anomaly views |
| `frontend/pages/impact.py`, `recommendations.py`, `simulation.py` | Business exposure, recommendation approvals, scenario comparisons |
| `frontend/pages/alerts.py`, `reports.py`, `users.py` | Alert lifecycle, CSV exports, and admin user management |
| `scripts/generate_data.py` | Seeded generator for the six cross-referenced synthetic datasets |
| `scripts/train_model.py` | Explicit CLI for chronological training/evaluation |
| `tests/test_core.py`, `tests/test_api.py` | Focused domain, validation, migration, lifecycle, and API authorization tests |
| `data/machines.csv` | Machine/line identity, criticality, material, and planned/rated capacity |
| `data/production.csv` | Timestamped output, downtime, sensor, staffing, quality, and next-observation label signals |
| `data/maintenance.csv` | Synthetic preventive-maintenance history and work-order state |
| `data/inventory.csv` | Synthetic material quantities, allocations, reorder points, costs, and lead times |
| `data/quality.csv` | Timestamped inspection counts, defects, scrap, and status |
| `data/orders.csv` | Synthetic customer order quantities, due dates, priorities, and generated margin/penalty inputs |
| `models/` | Ignored local Joblib model and calculated evaluation JSON |
| `requirements.txt` | Supported runtime and test dependency ranges |
| `.env.example` | Safe local configuration template with placeholders only |
| `.gitignore` | Exclude local secrets, databases, model artifacts, environments, and caches |
| `docs/architecture.md` | Approved architecture intent and delivered implementation boundaries |

## Known boundaries before real deployment

- Replace all generated data with governed plant-system integrations and
  representative, labeled historical events; validate by plant, asset family,
  and time period.
- Calibrate probabilities and thresholds, review false-negative costs, and
  establish monitoring/model retraining controls before operational use.
- Replace illustrative scenario factors and generated order economics with
  finance-, operations-, quality-, and safety-approved inputs.
- Add database migrations for future schema changes, deployment hardening,
  secrets management, rate limiting, backup/restore, and enterprise identity.
- The implementation does not claim predictive accuracy, automatic corrective
  action, external alert delivery, or validated production-grade reliability.
