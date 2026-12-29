# Datalyze AI — Testing & Evaluation

## Automated Regression Test Suite (`backend/tests/`)

All automated backend tests use isolated temporary SQLite databases, isolated temporary storage directories, and mocked external AI/SMTP calls so local user data, email recipients, and API quotas are never affected.

| Test File | Focus Area |
|---|---|
| `test_phase_1_2.py` | Non-destructive startup, zero ghost values, truthful AI errors, full-dataset calculations, real VisualDiff statistics |
| `test_phase_2_1_security.py` | Auth, registration privilege-escalation rejection, atomic workspace creation, RBAC, multi-workspace membership, cross-tenant isolation, invitation lifecycle, WebSocket auth |
| `test_phase_2_2_persistence.py` | Fresh DB init, Alembic idempotency, Postgres URL normalization, widget/template/report/insight persistence, read-only `GET /digest/`, safe storage paths, retired `run_migration.py` |
| `test_phase_3_1_ingestion.py` | CSV/XLSX/JSON ingestion, non-retail schemas, malformed/oversized rejection, schema detection, cleaning strategies, original preservation, anomaly explanations |
| `test_phase_3_2_analytics.py` | Aggregations, grouping, filtering, chronological forecasting (`MAE`/`RMSE`/`MAPE`), naive baseline, scaled K-Means clustering, silhouette score, drift comparison, AI-offline execution |
| `test_phase_3_3_ai_analyst.py` | NL intent validation, grounded numerical accuracy, follow-up context, prompt-injection resistance, malformed AI output handling, deterministic fallback |
| `test_phase_3_4_exports_sharing.py` | PDF/HTML/PPTX/XLSX exports, formula-injection safety, disabled public sharing (`410 Gone`) + legacy row preservation, report isolation, SMTP digest duplicate guard, SSRF rejection |
| `test_phase_5_1_1_fixes.py` | Dataset version isolation, filename integrity, KPI label/icon accuracy, anomaly presentation, WS ticket log redaction |
| `test_phase_5_1_4_interactive_export.py` | Offline interactive HTML dashboard export, schema adaptability, XSS/CSP safety, zero external CDN dependencies |
| `test_phase_5_1_6_smtp.py` | `SMTP_SSL` (`:465`), `STARTTLS` (`:587`), `AUTH PLAIN` negotiation, error classification |
| `test_phase_5_2_1_legacy_nlp.py` | Legacy `/datasets/{uuid}/nlp-query` deterministic accuracy, explicit errors (no `0.0` fabrication), Groq-offline error handling, RBAC, and workspace isolation |

### Latest Verified Results

- **Backend Pytest Suite (single clean sequential run):** `56 passed, 71 warnings in 286.30s` (all 11 test files passing; 71 warnings are upstream `datetime.utcnow()` deprecations in `python-jose/jwt.py`).
- **Frontend TypeScript Check (`npx tsc --noEmit`):** Exit code `0`.
- **Frontend Production Build (`npm run build`):** Exit code `0`.
- **Architecture Validation (`archify check --require-provenance`):** `9/9` showcase checks passed, `0` errors, `0` warnings.

## Verified Manual Workflows

The following workflows were manually verified during development:
- Registration, workspace creation, switching, invitations, and role-based restrictions.
- Real CSV/Excel uploads, quality scoring, non-destructive cleaning, and accurate before-and-after counts (outliers and negative values preserved).
- Dynamic dashboard KPIs, cross-filtering, advanced analytics, forecasting what-if scenarios, and K-Means clustering visuals.
- Live Groq AI Analyst queries using `openai/gpt-oss-20b` against a real test dataset with verified backend calculations.
- Offline interactive HTML dashboard export opened directly from disk (`file://`) with servers stopped.
- Live Gmail SMTP login and manual email digest delivery over `SMTP_SSL` (`:465`).

## Statistical & ML Evaluation Methodology

- **Forecasting:** Uses chronological train/test splits (preventing future data leakage) compared against a simple naive baseline. Reports `MAE`, `RMSE`, and conditional `MAPE` (omitted when zero actuals make percentage error undefined). Hypothetical what-if adjustments never overwrite evaluation metrics.
- **Clustering:** Evaluates unsupervised cluster separation with `silhouette_score` when mathematically valid (`2 <= n_labels <= n_samples - 1`). Not presented as predictive accuracy.
- **Data Drift:** Uses two-sample Kolmogorov-Smirnov (`ks_2samp`) for numeric distributions and Chi-square contingency (`chi2_contingency`) + Total Variation Distance (`TVD`) for categorical distributions. Enforces minimum sample size (`>= 5` non-null observations per dataset).

## Reproducing Checks Locally

### Backend Regression Suite
```powershell
cd backend
$env:PYTHONPATH="."
python -m pytest tests\ -q
```

### Frontend Type Check & Production Build
```powershell
cd frontend
npx tsc --noEmit
npm run build
```

## Current Testing Limitations

- **PostgreSQL Runtime Testing:** Migration and URL-normalization logic are unit-tested, but a live PostgreSQL instance has not yet been tested at runtime.
- **Native Windows PDF Rendering:** `WeasyPrint` logs benign `Fontconfig error` messages on Windows when system fontconfig files are absent; HTML fallback exports are verified.
- **In-Browser Automation:** Archify's internal `browser-check` exited with a temp-profile cleanup lock on Windows Chrome, so final architecture verification combined automated `archify check` provenance validation with direct visual inspection of the exported `system_architecture.png`.
