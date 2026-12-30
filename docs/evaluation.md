
# Testing & Evaluation

## Test Coverage

Automated tests use temporary databases, isolated storage, and mocked AI and email services.

The test suite covers:

- File ingestion, data quality profiling, and non-destructive cleaning.
- Statistical calculations, forecasting, clustering, and drift detection.
- AI intent validation, grounded responses, and error handling.
- Authentication, role-based access, and workspace isolation.
- Report generation and offline dashboard exports.
- Database migrations, storage quotas, and deployment configuration.

## Test Results

| Check | Result |
| --- | --- |
| Earlier full backend regression suite | 72 passed |
| Final deployment tests | 7/7 passed |
| Repository cleanup regression tests | 31/31 passed |
| TypeScript and frontend build | Passed |
| Python dependency check | Passed |
| Neon PostgreSQL migrations and persistence | Passed |
| Supabase Storage operations | Passed |
| Render Docker build and startup | Passed |
| Production liveness check | HTTP 200 |

The test counts represent separate runs and may include overlapping tests. The full regression suite was last run before the final deployment corrections.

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

- Full end-to-end testing on the hosted application is still pending.
- Forecasting and clustering results depend on dataset quality and characteristics.
- Native PDF generation requires system dependencies; HTML fallback is available.
