# SF Bay Area SWE & Senior SWE Jobs

Automated daily tracker of open **Software Engineer** and **Senior Software Engineer** roles across **160+ San Francisco Bay Area tech companies** — powered by public ATS APIs, GitHub Actions (runs every 24 hours), and GitHub Pages.

**Live GitHub Page:** `https://aayushyaa.github.io/bay-area-swe-jobs/`

## Architecture

```
GitHub Actions (cron every 24h)
        │
        ▼
Python Backend (backend/fetch_jobs.py — stdlib only, zero pip deps)
  ├── Greenhouse API       (Stripe, Anthropic, Databricks, Airbnb, Coinbase, Figma, ...)
  ├── Ashby API            (OpenAI, Snowflake, Ramp, Notion, Perplexity, Linear, ...)
  ├── Lever API            (Palantir, Zoox, Spotify, Wealthfront, ...)
  ├── Workday CXS API      (NVIDIA, Salesforce, Intel, Broadcom, Marvell, Cadence, ...)
  ├── Eightfold API        (Netflix, Microsoft, PayPal, Qualcomm)
  ├── SmartRecruiters API  (Western Digital, Bosch)
  └── Amazon Jobs API      (Amazon / AWS Bay Area)
        │
        ├── Role Filter      (Software Engineer & Senior Software Engineer; excludes Staff/Principal/EM/Intern/Non-SWE)
        ├── Location Filter  (All 9 SF Bay Area counties with disambiguation vs Dublin IE, Newark NJ, etc.)
        └── 24h Diff Engine  (Tracks first_seen_at across runs; carries forward jobs on transient API errors)
        │
        ▼
docs/data/{jobs.json, meta.json, history.json}
        │
        ▼
GitHub Pages Frontend (docs/index.html)
  • Filter by New (24h), Last 7 Days, SWE vs Senior SWE, Company, Sub-Region, Industry
  • Instant search, bookmarking & applied tracking (localStorage), CSV export, API health modal
```

## Quick Start (Local)

Requires Python 3.9+ (no external packages needed):

```bash
# Fetch live jobs from all configured companies and write docs/data/*.json
python3 -m backend.fetch_jobs

# Or test a small subset
python3 -m backend.fetch_jobs --companies Stripe OpenAI Netflix NVIDIA

# Preview the GitHub Page locally
python3 -m http.server 8000 --directory docs
# Open http://localhost:8000

# Run unit tests
python3 -m unittest discover -s tests -v
```

## Deploying to Your GitHub Account (`aayushyaa`)

1. Create a public repo named `bay-area-swe-jobs` under `https://github.com/aayushyaa` and push this code to `main`.
2. In GitHub: **Settings → Pages → Build and deployment → Source**, select **GitHub Actions**.
3. In **Settings → Actions → General → Workflow permissions**, ensure **Read and write permissions** is enabled.
4. Go to **Actions → Daily Bay Area SWE Job Sync & Deploy Pages → Run workflow** to trigger your first live deployment (or wait for the next 24h scheduled run at `14:00 UTC`).

## Adding More Companies

Edit `config/companies.json` and add an entry — no Python changes required:

```json
{"name": "Acme AI", "ats": "greenhouse", "slug": "acmeai", "category": "AI / ML", "careers_url": "https://acme.ai/careers"}
```

Supported `ats` values: `greenhouse`, `ashby`, `lever`, `smartrecruiters`, `workday`, `eightfold`, `amazon`.
