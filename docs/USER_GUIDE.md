# Datalyze AI — User Guide

This guide walks through the exact workflow in the Datalyze AI interface.

## 1. Registration & Workspace Setup

1. Open the landing page and click **Get Started** to create an account (or **Sign In** if returning).
2. A private personal workspace is created automatically with you as **Owner**.
3. **New users** are taken directly to **User Guide** (the first sidebar item). Click **Get Started** there to jump straight to **Data Upload**.
4. **Returning users** go directly to **Dashboard**.
5. Switch workspaces or create a new one from the header dropdown.

## 2. Sidebar Navigation Order

1. **User Guide** — 12-step onboarding walkthrough
2. **Dashboard** — KPIs, charts, cross-filtering, Advanced Analytics, and AI Analyst
3. **Data Upload** — Multi-format upload, quality profiling, and safe cleaning
4. **Drift Monitor** — Baseline-vs-current statistical drift comparison
5. **Insights & Reports** — Saved narrative insights and report archive downloads
6. **Templates** — Clearly labelled Sample / Demo datasets
7. **Integrations** — Manual Gmail SMTP email digest setup
8. **Settings** — Workspace rename, Team Members, roles, and one-time invitations

## 3. Data Upload, Quality Review & Cleaning

1. Open **Data Upload** and drop or select a `.csv`, `.xlsx`, `.xls`, or `.json` file.
2. For multi-sheet Excel workbooks, pick the sheet you want to import.
3. Review row/column counts, inferred column types, missing cells, duplicate rows, and the weighted **Data Quality Score**:
   - **Completeness (45%)** — non-missing cells
   - **Uniqueness (25%)** — non-duplicate rows
   - **Type Consistency (30%)** — values matching each column's dominant type
4. Unusual numeric values and outliers are highlighted for awareness and **never** deleted automatically.
5. Select your desired cleaning options (e.g., removing exact duplicates, filling missing values, trimming whitespace) and click **Create Cleaned Copy**.
6. Compare the before-and-after results in the diff summary. Your original file remains untouched, and you can use **Download Original** or **Download Cleaned** in the matching format.

## 4. Dashboard & Advanced Analytics

1. Open **Dashboard** and choose a dataset version (**Original** or **Cleaned**) in the **Workspace Dataset** dropdown. Sample datasets are tagged with **Sample**.
2. Inspect dynamic KPI cards (currency symbols appear only for financial-style columns) and click chart categories to cross-filter.
3. Roles with edit access (`Analyst`, `Admin`, `Owner`) can add persistent custom chart widgets.
4. Click **Download Interactive Dashboard** to export a self-contained `.html` dashboard that works offline with cross-filtering, slicers, drill-down, sorting, and CSV export.
5. Open **Advanced Analytics** on the Dashboard for:
   - **Stats & Grouping:** Full-dataset KPIs, column filters, categorical and time-based grouping.
   - **Correlations:** Pearson linear correlation matrix (correlation does not imply causation).
   - **Forecasting:** Chronological trend forecast with naive baseline comparison (`MAE`, `RMSE`, conditional `MAPE`) and hypothetical what-if scenario adjustment.
   - **Clustering:** Scaled K-Means clustering with cluster summaries, 2D PCA plot, and silhouette score (`−1` to `+1`; higher means clearer separation; exploratory only).

## 5. AI Analyst

1. In the Dashboard **AI Analyst** panel, type a plain-English question (or select a suggested question) about the currently selected dataset.
2. Ask for totals, averages, medians, min/max, counts, rankings, filtered subsets, grouped comparisons, correlations, or time trends.
3. Every numerical answer is computed by the backend analytics engine. Expand the calculation details under an answer to inspect the operation, columns, filters, and rows analyzed.
4. If a question is ambiguous or references a missing column, the AI Analyst asks for clarification instead of guessing.
5. Note: The AI Analyst answers questions about the active dataset only; it does not modify dashboard layouts or generate presentation decks.

## 6. Drift Monitor

1. Open **Drift Monitor**.
2. Pick a **Baseline Dataset** and a **different** **Current Dataset**, then click **Run Drift Check**.
3. Numeric columns use the two-sample KS test; categorical columns use Chi-square and Total Variation Distance (`TVD`).
4. Interpret results:
   - **`DRIFTED` (`p < 0.05`):** Strong evidence of a distribution shift (near-zero values display as `< 0.0001`).
   - **`WARNING` (`0.05 ≤ p < 0.20`):** Mild shift worth monitoring.
   - **`STABLE`:** No significant drift detected (does not guarantee identical distributions).
   - **`Partially Comparable`:** Some columns were incompatible, sparse, or added/removed between versions.
5. Changing either dataset dropdown clears previous results immediately so stale results are never shown.

## 7. Reports & Downloads

1. Generate **Health PDF/HTML** reports or **PowerPoint** decks from the Dashboard.
2. Open **Insights & Reports** to review saved **Previous Insights** (filterable by date) and archived reports.
3. Use format-aware download buttons (**Download PDF**, **Download HTML**, **Download PPTX**, **Download XLSX**) or delete outdated reports (`Analyst+`).
4. Public unauthenticated report sharing is disabled; only authorized workspace members can download reports.

## 8. Templates

1. Open **Templates** to browse clearly labelled **Sample / Demo** datasets.
2. Click **Clone Sample Dataset** to copy one into your active workspace for exploration without affecting uploaded user data.

## 9. Manual Email Digests

1. Workspace **Owners** and **Admins** can open **Integrations**.
2. Enter the **Recipient Email**, choose a **Digest Label** (for the email subject only), and click **Save Email Settings**.
3. Click **Test SMTP Login** to confirm mail-server authentication.
4. Click **Send Digest Now** to send a summary of workspace datasets, quality metrics, and recent insights manually. Automatic scheduling is not enabled, and duplicate sends to the same recipient are blocked for 10 minutes.

## 10. Workspace Settings & Team Invitations

1. Open **Settings** to rename your workspace and view **Team Members**.
2. To add a colleague, enter their email, choose a role, and click **Generate Invite**.
3. Share the one-time invite token privately with the recipient so they can accept inside their own Datalyze account.
4. **Role Permissions:**
   - **Owner:** Full control including workspace deletion and ownership transfer
   - **Admin:** Manage members, invitations, integrations, and workspace resources
   - **Analyst:** Upload, clean, analyze, create widgets/reports, and clone templates
   - **Viewer:** Read-only access to dashboards, datasets, drift history, insights, and report downloads
