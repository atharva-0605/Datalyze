# Testing & Evaluation

All automated tests run against isolated temporary databases, isolated storage directories, and mocked external AI/SMTP calls so local user data, email recipients, and API quotas remain untouched.

## Automated Test Suite (`backend/tests/`)

| Test File | Coverage |
| --- | --- |
| `test_phase_1_2.py` | Non-destructive startup, zero ghost values, truthful AI errors, full-dataset calculations, real VisualDiff stats |
| `test_phase_2_1_security.py` | Auth, atomic workspace creation, RBAC, cross-tenant isolation, invitations, WebSocket ticket auth |
| `test_phase_2_2_persistence.py` | DB init, Alembic idempotency, Postgres URL normalization, widget/template/report persistence, retired `run_migration.py` |
| `test_phase_3_1_ingestion.py` | CSV/XLSX/XLS/JSON ingestion, schema inference, cleaning strategies, original preservation, anomaly explanations |
| `test_phase_3_2_analytics.py` | Aggregations, filtering, chronological forecasting, naive baseline, scaled K-Means, drift comparison |
| `test_phase_3_3_ai_analyst.py` | NL intent allowlist, grounded calculations, follow-up context, prompt-injection defense, deterministic fallback |
| `test_phase_3_4_exports_sharing.py` | PDF/HTML/PPTX/XLSX exports, formula-injection safety, disabled public sharing (`410 Gone`), SMTP duplicate guard |
| `test_phase_5_1_1_fixes.py` | Dataset version isolation, filename integrity, KPI labelling, anomaly presentation, WS ticket log redaction |
| `test_phase_5_1_4_interactive_export.py` | Offline interactive HTML dashboard export, XSS/CSP safety, zero CDN dependencies |
| `test_phase_5_1_6_smtp.py` | `SMTP_SSL` (`:465`), `STARTTLS` (`:587`), `AUTH PLAIN` negotiation, sanitized error classification |
| `test_phase_5_2_1_legacy_nlp.py` | Legacy `/datasets/{uuid}/nlp-query` deterministic accuracy, explicit errors (no `0.0` fallback), RBAC |
| `test_phase_6_1_2_compat.py` | Neon URL/SSL normalization, prod SQLite rejection, sampled silhouette reproducibility, memory safeguards |
| `test_phase_6_1_5_storage.py` | Local & Supabase storage adapter, `apikey`-only auth, traversal guards, redaction, workspace quotas |
| `test_phase_6_1_6_deploy.py` | `/api/v1/health/live`, `SMTP_ENABLED=false`, exact quota accounting, durable `pending_storage_cleanups`, Alembic `0005`, SPA routing |

## Verified Results

| Check | Result |
| --- | --- |
| Full backend regression suite (prior to final deployment corrections) | **72 passed** (`0` failed; `71` upstream `python-jose` `utcnow()` warnings) |
| Focused final deployment correction tests (`test_phase_6_1_6_deploy.py`) | **7/7 passed** |
| TypeScript check (`npx tsc --noEmit`) & Vite build (`npm run build`) | **Passed** |
| Python dependency check (`python -m pip check`) | **Passed** |
| Live Neon PostgreSQL verification | **Passed** (`TLSv1.3`, Alembic `0001–0005`, CRUD, isolation, cascade cleanup) |
| Live Supabase Storage probe (`datalyze-files`, private) | **Passed** (upload, SHA-256 download, cleaning, analytics, exports, restart persistence, cleanup) |
| Render Linux Docker build | **Passed** |
| Render FastAPI startup & `/api/v1/health/live` | **Passed (HTTP 200)** |
| Archify architecture validation | **9/9 passed** (`0` errors, `0` warnings) |

*Note:* The earlier **72** full-suite run occurred before the final deployment correction pass; only the focused **7/7** suite (plus storage/export checks during implementation) was run for those final changes. Full end-to-end testing across every workflow on the live Render URL has **not** yet been completed.

## Statistical & ML Methodology

- **Forecasting:** Uses chronological train/test splits (no future data leakage) compared against a naive baseline. Reports `MAE`, `RMSE`, and conditional `MAPE` (omitted when zero actuals make percentage error undefined). What-if sliders do not alter evaluation metrics.
- **Clustering:** Uses `StandardScaler` + reproducible `KMeans` (`n_init=10`) with `silhouette_score` (sampled at up to `1,000` rows to bound memory) reported only when mathematically valid. Clustering measures separation, not predictive accuracy.
- **Data Drift:** Two-sample Kolmogorov-Smirnov (`ks_2samp`) for numeric columns (`p < 0.05` `DRIFTED`, `0.05–0.20` `WARNING`, `≥ 0.20` `STABLE`) and Chi-square contingency (`chi2_contingency`) + Total Variation Distance (`TVD`) for categorical columns, requiring `≥ 5` non-null observations per dataset.

## Running Checks Locally

```powershell
# Backend tests (isolated temp DB & mocked AI/SMTP)
cd backend
python -m pytest tests -q

# Frontend type check & production build
cd ..\frontend
npx tsc --noEmit
npm run build
```

## Limitations

- Full end-to-end live testing across every feature on Render is still pending.
- Windows lacks GTK/Pango by default, so local `WeasyPrint` exports fall back explicitly to HTML reports.
- `python-jose` emits upstream `datetime.utcnow()` deprecation warnings on Python 3.12 (no functional impact currently).
