
# Testing & Evaluation

## Test Coverage

Automated tests use temporary databases, isolated storage, and mocked AI and email services.

The test suite covers:

- File ingestion, data quality profiling, and non-destructive cleaning.
- Statistical calculations, forecasting, clustering, and drift detection.
- AI intent validation, grounded responses, and error handling.
- Authentication, role-based access, and workspace isolation.
- Report generation, direct PDF/HTML & PPTX builder, archival, and offline dashboard exports.
- Email provider abstraction (local Gmail SMTP and optional Brevo HTTPS API), fail-closed `EMAIL_ALLOWED_RECIPIENTS` allowlist, and concurrency-safe daily quotas and duplicate-send guards.
- Database migrations, storage quotas, and deployment configuration.

## Test Results

| Check | Result |
| --- | --- |
| Full backend regression suite (single sequential run) | 79 passed, 0 failed |
| Phase 6.2.1 email provider, allowlist & concurrency tests | Included in 79/79 |
| TypeScript (`tsc`) and frontend production build | Passed |
| Local browser UI verification (4 templates × 6 charts, Insights & Reports, Integrations) | Passed |
| Python dependency check | Passed |
| Neon PostgreSQL migrations and persistence | Passed |
| Supabase Storage operations | Passed |
| Render Docker build and startup | Passed |
| Production liveness check | HTTP 200 |

The full backend regression suite (`79 passed, 0 failed`, `201s`) was executed sequentially against isolated temporary SQLite databases and mocked AI/email providers. Local browser verification confirmed all four sample templates (`Operations & Logistics`, `Commercial Sales & Performance`, `Compliance & Governance`, `Productivity & Time Tracking`) clone and render 6/6 populated Recharts visualizations, KPI cards, interactive filters, and HTML export, and confirmed direct Insights & Reports generation (PDF/HTML fallback and PPTX), persistence across refresh, and downloads.

## Evaluation Methodology

### Data Quality

Dataset quality is measured using a weighted score from 0 to 100.

| Metric | Weight |
| --- | ---: |
| Completeness | 45% |
| Uniqueness | 25% |
| Type consistency | 30% |

```text
Quality Score = 0.45 × Completeness
              + 0.25 × Uniqueness
              + 0.30 × Consistency
```

Each component is scored from 0 to 100. Cleaning creates a separate dataset while preserving the original file.

### Forecasting

- Chronological train/test split to avoid future data leakage.
- Comparison against a naive forecasting baseline.
- Evaluation using MAE, RMSE, and MAPE where defined.

### Clustering

- Feature scaling using StandardScaler.
- K-Means clustering with reproducible initialization.
- Silhouette score for measuring cluster separation.
- PCA for two-dimensional cluster visualization.

Silhouette scoring uses up to 1,000 samples to limit memory usage.

### Drift Detection

- Kolmogorov-Smirnov test for numerical features.
- Chi-square test and Total Variation Distance for categorical features.
- Schema compatibility and minimum sample checks before comparison.

### AI Analyst

Natural-language questions are converted into validated analytical operations. Python calculates the results, while Groq interprets questions and explains the computed findings.

The AI analyst cannot execute arbitrary SQL or Python code.

## Running Tests

From the backend directory:

```bash
python -m pytest tests -q
```

From the frontend directory:

```bash
npx tsc --noEmit
npm run build
```

## Limitations

- Full end-to-end testing on the hosted Render deployment is still pending (including live Brevo HTTPS delivery after configuring a verified sender and `EMAIL_ALLOWED_RECIPIENTS`).
- Public registration does not verify email ownership; outbound email digests are restricted to addresses explicitly listed in `EMAIL_ALLOWED_RECIPIENTS`.
- Forecasting and clustering results depend on dataset quality and characteristics.
- Native PDF generation requires system dependencies; HTML fallback is available.
