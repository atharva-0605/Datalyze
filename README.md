# Datalyze AI

An AI-powered data analytics platform for data cleaning, interactive dashboards, machine learning, and conversational data analysis.

![Python](https://img.shields.io/badge/Python-3.12-059669?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0D9488?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-10B981?style=flat-square&logo=react&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-047857?style=flat-square&logo=postgresql&logoColor=white)

**[Live Demo](https://datalyze-w8g3.onrender.com/)**

*Hosted on Render's free tier. The first request after inactivity may take 50 seconds or more.*

## Overview

Datalyze helps users explore, clean, and analyze datasets without writing code. It combines automated data quality checks, interactive visualizations, machine learning, and an AI analyst in a single workspace.

The AI analyst converts natural-language questions into validated analytical operations. Python computes the actual results, while Groq interprets questions and explains the results without executing arbitrary SQL or Python code.

## Key Features

- **Data Ingestion:** Upload CSV, Excel, and JSON files with automatic schema detection and data quality profiling.
- **Data Cleaning:** Clean datasets while preserving original files and tracking changes.
- **Interactive Dashboards:** Explore KPIs, charts, correlations, filters, and custom widgets.
- **Machine Learning:** Time-series forecasting and K-Means clustering with evaluation metrics.
- **Drift Monitoring:** Compare datasets to identify statistical and schema changes.
- **AI Analyst:** Ask questions about datasets and receive grounded analytical responses.
- **Reports & Exports:** Generate PDF/HTML reports and PowerPoint decks, export Excel files, and download fully interactive offline HTML dashboards with cross-filtering, drill-down, and dynamic KPIs.
- **Email Digests:** Generate executive workspace summaries with support for the Brevo HTTPS API in production and Gmail SMTP locally.
- **Analytics Templates:** Four domain-specific sample datasets, each containing 36 records and six interactive charts.
- **Secure Workspaces:** Role-based access, team invitations, and isolated dataset storage.

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Recharts
- **Backend:** Python, FastAPI, SQLAlchemy, Alembic
- **Data & ML:** Pandas, NumPy, SciPy, scikit-learn
- **AI:** Groq Cloud (GPT-OSS 20B)
- **Database & Storage:** Neon PostgreSQL, Supabase Storage
- **Email Integration:** Brevo HTTPS API (Production), Gmail SMTP (Local)
- **Deployment:** Docker, Render

## Screenshots

| Landing Page | Analytics Dashboard |
| :---: | :---: |
| ![Landing Page](docs/screenshots/01_landing_page.png) | ![Dashboard](docs/screenshots/02_dashboard.png) |

| Data Upload & Quality | Advanced Analytics |
| :---: | :---: |
| ![Data Upload](docs/screenshots/03_data_upload.png) | ![Advanced Analytics](docs/screenshots/04_advanced_analytics.png) |

| AI Analyst | Drift Monitor |
| :---: | :---: |
| ![AI Analyst](docs/screenshots/05_ai_analyst.png) | ![Drift Monitor](docs/screenshots/06_drift_monitor.png) |

| Insights & Reports |
| :---: |
| ![Insights and Reports](docs/screenshots/07_insights_reports.png) |

*Screenshots use sample data in a demonstration workspace.*

## Architecture

![System Architecture](docs/architecture/system_architecture.png)

[Interactive Architecture](docs/architecture/architecture.html)

Download and open the interactive architecture HTML file in your browser to explore the system components and data flow.

## Local Setup

Prerequisites: Python 3.12 and Node.js 22 recommended.

Clone the repository and configure the backend:

```bash
git clone https://github.com/atharva-0605/Datalyze.git
cd Datalyze/backend

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

For Windows PowerShell, use the following commands instead:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure `.env` using the provided template. Generate a secure `SECRET_KEY` and add a Groq API key to enable AI features.

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Apply database migrations and start the backend:

```bash
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open a second terminal from the project root:

```bash
cd frontend
npm ci
npm run dev
```

Open the URL displayed by Vite.

Backend API documentation: http://127.0.0.1:8000/docs

## Testing & Evaluation

| Verification | Result |
| :--- | :--- |
| Backend regression tests | 79/79 passed |
| TypeScript compilation | Passed |
| Frontend production build | Passed |
| Analytics templates | 24/24 charts verified locally |
| Interactive dashboard export | Passed locally |
| Report generation, archival and download | Passed locally |
| Email authorization and concurrency tests | Passed |
| PostgreSQL migrations | Passed |
| Production health checks | Passed |

See [Testing & Evaluation](docs/evaluation.md) for detailed results.

## Deployment

The application runs as a single Docker service on Render, backed by Neon PostgreSQL and private Supabase Storage.

To deploy your own instance:

1. Connect the repository to Render using `render.yaml`.
2. Configure the required environment variables in the Render dashboard.
3. Create a private Supabase Storage bucket.
4. Optionally configure the Brevo API key, verified sender, and approved email recipients.
5. Trigger a manual deployment.

Database migrations run automatically during startup.

Health check: `/api/v1/health/live`

## Limitations

- Free-tier hosting may experience cold starts.
- Production uploads are limited to 25 MB per file, with 50 MB per workspace and 800 MB total storage.
- Email digests are restricted to pre-approved recipient addresses in the public portfolio deployment to prevent misuse and protect free-tier quotas.
- Native PDF rendering requires system dependencies; an HTML fallback is available.
- AI-generated explanations should be reviewed before use.
- Final hosted verification of the updated workflows and Brevo email delivery is pending.

## Author

**Atharva Pawar** — AI & Data Science Undergraduate

[GitHub](https://github.com/atharva-0605)