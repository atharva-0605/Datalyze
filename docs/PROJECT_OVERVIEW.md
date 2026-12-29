# Datalyze AI — Project Overview

## Problem Statement

Teams and analysts routinely work with messy, inconsistent spreadsheet and CSV datasets across different domains. Turning those files into trustworthy dashboards, statistical findings, and executive summaries typically requires juggling multiple disconnected tools—cleaning scripts, BI dashboards, notebooks, and presentation editors—often without clear data-quality checks, version isolation, or safeguards against fabricated AI outputs.

## Proposed Solution

**Datalyze AI** is a domain-independent, workspace-isolated analytics platform that unifies dataset ingestion, quality profiling, non-destructive cleaning, statistical analytics, machine learning, data-grounded conversational AI, drift monitoring, and multi-format reporting in a single web application.

Every numerical metric, chart series, forecast, clustering summary, and drift test is computed deterministically by the Python backend. When Groq Cloud AI is configured, it is strictly limited to interpreting natural-language intent and explaining verified backend results—it never executes arbitrary SQL, Python, or shell commands and never invents numerical values.

## Objectives

- Support arbitrary tabular datasets (`CSV`, `XLSX`, `XLS`, `JSON`) with no forced retail or sales schema.
- Preserve original uploaded files immutably while producing separate cleaned copies with transparent before-and-after diffs.
- Provide reproducible, full-dataset statistics, forecasting, clustering, and drift monitoring that work even when external AI is unavailable.
- Enforce deny-by-default multi-tenant workspace isolation and role-based access control (`Owner`, `Admin`, `Analyst`, `Viewer`).
- Enable portable offline sharing via self-contained interactive HTML dashboards and authenticated report downloads.

## Target Users

- **Analysts & Data Practitioners** who need fast profiling, cleaning, correlation analysis, forecasting, and clustering without repetitive boilerplate.
- **Team Leads & Managers** who review workspace KPIs, drift alerts, executive presentations, and manual email digest summaries.
- **Small Teams & Students** looking for a structured, easy-to-follow workflow from raw file upload to documented insights.

## Implemented Feature Set

- **Onboarding & User Guide:** New registrations redirect directly to an interactive 12-step User Guide with a `Get Started` shortcut to Data Upload.
- **Multi-Format Ingestion & Data Doctor:** Extension, magic-byte/content, and configurable size-limit validation; CSV encoding/delimiter detection; multi-sheet Excel selection; automatic schema inference; duplicate/missing/type-mismatch profiling; transparent weighted Data Quality Score (`45%` completeness, `25%` uniqueness, `30%` type consistency); statistical outlier flagging without silent deletion.
- **Non-Destructive Cleaning & VisualDiff:** User-controlled duplicate removal, numeric/categorical imputation, whitespace trimming, and safe type conversion into a separate cleaned file copy with actual before-and-after statistics.
- **Interactive Analytics Dashboard & Custom Widgets:** Schema-driven KPI cards (neutral icons for non-financial metrics, currency formatting only when column names justify it), Recharts visualizations, cross-filtering, and database-persisted custom widgets.
- **Advanced Analytics & ML:** Full-dataset grouped aggregations, distributions, Pearson correlation matrix, chronological time-series forecasting with naive baseline comparison (`MAE`, `RMSE`, conditional `MAPE`) and hypothetical what-if simulation, plus reproducible `StandardScaler` K-Means clustering with silhouette score and 2D PCA projection.
- **Grounded AI Analyst & Narrative Insights:** Natural-language Q&A backed by Groq (`openai/gpt-oss-20b`) and strict backend operation allowlisting, follow-up chat context persistence, ambiguity clarification, deterministic fallback summaries, and anomaly root-cause review.
- **Data Drift Monitor:** Explicit baseline-vs-current comparisons using Kolmogorov-Smirnov (`KS`) tests for numeric columns and Chi-square / Total Variation Distance (`TVD`) for categorical columns, with near-zero p-value formatting (`< 0.0001`), same-dataset guard, and `Partially Comparable` schema indicators.
- **Reports & Offline Exports:** Authenticated PDF/HTML health reports (`WeasyPrint` with clearly labelled HTML fallback), formula-safe Excel (`openpyxl`) exports, PowerPoint (`python-pptx`) executive decks, and self-contained offline interactive HTML dashboards.
- **Sample Templates:** Clearly labelled `Sample / Demo` datasets (`templates` catalog) that can be cloned into an authorized workspace without mixing with real uploads.
- **Manual Email Digests:** Gmail SMTP integration supporting `SSL :465` and `STARTTLS :587` (`AUTH PLAIN`), live login testing, manual digest sending, and 10-minute duplicate-send protection.
- **Workspace Management & Security:** Atomic registration/workspace creation, multi-workspace membership, one-time expiring invitations, role management, authenticated WebSocket canvas events (`30s` single-use tickets), and audit logging with secret redaction.

## End-to-End Application Workflow

1. **Register or Sign In:** New users land on **User Guide**; returning users open **Dashboard**.
2. **Upload Dataset:** Drop or choose a `.csv`, `.xlsx`, `.xls`, or `.json` file (selecting an Excel sheet when multi-sheet).
3. **Inspect Quality & Clean:** Review the quality breakdown and optionally create a separate cleaned copy.
4. **Analyze & Visualize:** Explore Dashboard KPIs, charts, filters, persistent widgets, correlations, forecasting, and K-Means clustering.
5. **Ask Questions:** Query the selected dataset in plain English via the AI Analyst and inspect the verified backend metadata.
6. **Monitor Drift:** Compare a baseline dataset against a newer or cleaned version to detect distribution shifts.
7. **Export & Summarize:** Download PDF/HTML, XLSX, PPTX, or offline interactive HTML dashboards, and optionally send a manual email digest.

## Current Limitations & Future Scope

- **Local Database Runtime:** Local execution is verified on SQLite (`aiosqlite`). PostgreSQL (`asyncpg`) URL normalization and migrations exist, but PostgreSQL runtime verification has not yet been executed in a live Postgres instance.
- **Manual Email Digests:** Digest frequency labels are metadata for the email subject; there is no background scheduler.
- **Public Report Sharing Disabled:** Public unauthenticated share links were intentionally removed/disabled (`410 Gone`) to eliminate unauthenticated data exposure risks.
- **Single-Process Rate Limiting:** In-memory rate limiting and WebSocket ticket storage suit local single-worker runs; multi-worker production deployment requires a shared store (e.g., Redis).
- **PDF Rendering on Windows:** `WeasyPrint` requires system GTK/Pango libraries; when unavailable, report generation falls back explicitly to formatted HTML reports.
- **Future Scope:** Live PostgreSQL staging validation, Redis-backed rate limiting/tickets for horizontal scaling, optional scheduled digest worker, and CI/CD containerization.
