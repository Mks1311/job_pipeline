# Job Intelligence Pipeline — Project Context
> Paste this entire file at the start of any new AI conversation to give full context.
> Last updated: May 2026

---

## What This Project Is

A self-hosted, fully automated job scraping and matching pipeline. It:
1. Scrapes job postings from multiple sources (Greenhouse, Lever, HN, RemoteOK, YC)
2. Filters them against user preferences (title, location, experience level, blacklists)
3. Scores them against the user's resume using local AI (no API key needed)
4. Posts ranked results with apply links to a Telegram channel

**Zero paid APIs. Zero LLMs called per job. Runs entirely locally or on a free server.**

---

## Current Build Status

- [x] Week 1 prompt written — core pipeline
- [x] Refinement prompt written — removed LLM, upgraded matching
- [ ] Code not yet built — prompts are ready, building in progress

---

## Project Structure

```
job_pipeline/
├── .env                        # secrets, gitignored
├── .env.example                # template for secrets
├── .gitignore
├── config.yaml                 # all user preferences live here
├── resume.txt / resume.pdf     # user's resume, gitignored
├── requirements.txt
├── README.md
├── main.py                     # CLI entry point
├── pipeline.py                 # orchestrates a full run
├── config_loader.py            # loads + validates config.yaml
├── database.py                 # all SQLite operations (jobs.db)
├── models.py                   # Job and Company dataclasses
├── resume_parser.py            # reads resume.txt or resume.pdf via pdfplumber
├── skills_vocab.py             # ~300 hardcoded tech skills across categories
├── matcher.py                  # sentence-transformers embedding + weighted scoring
├── filter.py                   # blacklist, location, title, experience filtering
├── telegram_bot.py             # formats and posts job cards to Telegram
├── company_discovery.py        # auto-discovers Greenhouse/Lever company slugs
└── scrapers/
    ├── __init__.py
    ├── base.py                 # BaseScaper: retry, backoff, User-Agent, timeout
    ├── greenhouse.py
    ├── lever.py
    ├── hackernews.py
    ├── remoteok.py
    └── workatastartup.py
```

---

## What Each File Does

| File | Purpose |
|------|---------|
| `main.py` | CLI. Commands: `run`, `run --dry-run`, `discover`, `backfill`, `stats`, `test-telegram` |
| `pipeline.py` | Calls discover → scrape → filter → score → post in sequence |
| `config_loader.py` | Reads config.yaml, validates fields, exposes typed config object |
| `database.py` | SQLite via sqlite3. Tables: jobs, companies, runs. No ORM. |
| `models.py` | `Job` and `Company` dataclasses used across all modules |
| `resume_parser.py` | Reads .txt or .pdf resume, returns plain text |
| `skills_vocab.py` | Dict of ~300 skills: languages, frameworks, databases, cloud, ml, tools |
| `matcher.py` | Embeds resume once at startup. Scores each job using weighted formula |
| `filter.py` | Pre-scoring filter: title fuzzy match, location, blacklist, experience level |
| `telegram_bot.py` | Posts formatted job cards. Tracks posted_to_telegram in DB |
| `company_discovery.py` | Scrapes Greenhouse + Lever public indexes, YC list, RemoteOK for company slugs |
| `scrapers/base.py` | BaseScaper class: exponential backoff, jitter, 15s timeout, graceful 404 handling |
| `scrapers/greenhouse.py` | Hits `boards.greenhouse.io/{slug}/jobs.json` for each company slug |
| `scrapers/lever.py` | Hits `api.lever.co/v0/postings/{slug}?mode=json` for each company slug |
| `scrapers/hackernews.py` | Finds latest "Who's Hiring" thread via Algolia, parses all comments |
| `scrapers/remoteok.py` | Hits `remoteok.com/api` (JSON), extracts jobs |
| `scrapers/workatastartup.py` | Scrapes YC's job board via BeautifulSoup |

---

## Data Sources

| Source | Method | Auth needed |
|--------|--------|-------------|
| Greenhouse ATS | Public JSON API per company slug | None |
| Lever ATS | Public JSON API per company slug | None |
| Hacker News Who's Hiring | Algolia API + Firebase API | None |
| RemoteOK | Public JSON API | None |
| Work at a Startup (YC) | HTML scraping | None |

### Company Auto-Discovery Sources
- `boards.greenhouse.io` — paginate to get all Greenhouse companies
- `jobs.lever.co` — scrape to get all Lever companies
- `workatastartup.com/companies` — YC company list
- `remoteok.com/api` — extract unique companies from live jobs
- GitHub community-maintained ATS slug lists (fallback)

After discovery, companies are filtered: only keep ones with at least 1 job
matching the user's target_titles. Stored in `companies` table, re-checked weekly.

---

## Scoring System (No LLM, No API Key)

Three-component weighted formula, all computed locally:

```
title_score  = cosine_similarity(embed(job.title), embed(resume))        × 0.40
desc_score   = cosine_similarity(embed(job.description[:1000]), embed(resume)) × 0.45
skills_score = jaccard(resume_skills ∩ job_skills, resume_skills ∪ job_skills) × 0.15

final_score  = title_score + desc_score + skills_score
```

- **Embedding model**: `all-MiniLM-L6-v2` via sentence-transformers (local, free, fast)
- **Skills extraction**: simple lowercase string match against `skills_vocab.py` dictionary
- **Jaccard similarity**: exact skill keyword overlap between resume and job description
- Resume is embedded **once at startup**, not per job
- Processes ~500 jobs/second on CPU

---

## Filtering Pipeline (runs before scoring to save compute)

Order of filters applied to each job:
1. Already in DB? → skip (deduped by apply_url)
2. Title fuzzy-matches any `target_titles`? (rapidfuzz, threshold 60) → keep if yes
3. Location matches `target_locations`? (if list is non-empty) → keep if yes
4. Company in `blacklist_companies`? → drop
5. Description/title contains `blacklist_keywords`? → drop
6. Experience level signals match `experience_level` config? → drop mismatches

---

## Database Schema

### jobs table
```sql
id TEXT PRIMARY KEY,           -- hash of source + job_id
source TEXT,                   -- greenhouse / lever / hn / remoteok / yc
company TEXT,
title TEXT,
location TEXT,
department TEXT,
description TEXT,
apply_url TEXT,
posted_at TEXT,                -- ISO datetime
score REAL DEFAULT 0.0,        -- final weighted score (0.0 to 1.0)
posted_to_telegram INTEGER DEFAULT 0,
is_relevant INTEGER DEFAULT 1,
created_at TEXT DEFAULT CURRENT_TIMESTAMP
```

### companies table
```sql
slug TEXT PRIMARY KEY,
name TEXT,
ats_type TEXT,                 -- greenhouse / lever
source TEXT,                   -- where discovered
relevant INTEGER DEFAULT 0,
last_checked TEXT,
job_count INTEGER DEFAULT 0
```

### runs table
```sql
id INTEGER PRIMARY KEY AUTOINCREMENT,
started_at TEXT,
finished_at TEXT,
jobs_scraped INTEGER,
jobs_new INTEGER,
jobs_posted INTEGER,
companies_checked INTEGER,
error TEXT
```

---

## Config (config.yaml) — All Fields

```yaml
user:
  target_titles:               # fuzzy matched against job titles
    - "Backend Engineer"
  target_locations:            # empty = accept all locations
    - "Remote"
  experience_level:            # junior / mid / senior / any
    - "mid"
  blacklist_companies: []
  blacklist_keywords:
    - "10+ years"
    - "US only"

sources:
  greenhouse: true
  lever: true
  hackernews: true
  remoteok: true
  workatastartup: true

scoring:
  similarity_threshold: 0.45   # minimum score to post to Telegram
  title_weight: 0.40
  description_weight: 0.45
  skills_weight: 0.15
  experience_level_filter: true

companies:
  mode: "auto"                 # auto / manual / both
  custom_list: []              # extra slugs to always include

telegram:
  enabled: true
  post_interval_hours: 6
  max_jobs_per_batch: 25
  min_score_to_post: 0.50

pipeline:
  run_every_hours: 6
  dry_run: false
  log_level: "INFO"
```

---

## Environment Variables (.env)

```
TELEGRAM_BOT_TOKEN=       # from @BotFather on Telegram
TELEGRAM_CHANNEL_ID=      # @channelname or -100xxxxxxxxxx
```

No other API keys required.

---

## Telegram Message Format

**Batch header:**
```
━━━━━━━━━━━━━━━━━━━━━
🔍 Job Scan — {datetime}
📊 {N} new matches | {total} checked
━━━━━━━━━━━━━━━━━━━━━
```

**Each job card:**
```
🎯 *87% match*
*Senior Backend Engineer*
🏢 Stripe · Remote
📂 Infrastructure
🛠 Skills: python, postgres, docker, redis, aws
🔗 [Apply Here](https://...)
📅 Greenhouse · 2 days ago
```

---

## Tech Stack

| Layer | Library | Version | Why |
|-------|---------|---------|-----|
| HTTP | httpx | 0.27.0 | async-ready, better than requests |
| HTML parsing | beautifulsoup4 | 4.12.3 | scraping YC/HN |
| Embeddings | sentence-transformers | 3.0.1 | local, free, fast |
| Telegram | python-telegram-bot | 21.3 | official wrapper |
| Scheduler | APScheduler | 3.10.4 | cron-style scheduling |
| Config | pyyaml | 6.0.1 | config.yaml parsing |
| PDF reading | pdfplumber | 0.11.0 | resume PDF extraction |
| Fuzzy match | rapidfuzz | 3.9.3 | title + location matching |
| DB | sqlite3 | stdlib | no ORM, simple, portable |

---

## CLI Commands

```bash
python main.py run              # full pipeline
python main.py run --dry-run    # print top 10 to console, skip Telegram
python main.py discover         # only run company discovery
python main.py backfill         # re-score all existing DB jobs
python main.py stats            # print DB stats + score distribution
python main.py test-telegram    # send test message to verify bot
```

---

## What Has Been Decided / Do Not Redo

1. **No LLM calls per job** — sentence-transformers handles all scoring locally
2. **No Gemini / OpenAI / any paid API** — zero cost requirement is firm
3. **reranker.py does not exist** — was planned, then dropped
4. **No ORM** — raw sqlite3 only
5. **Skills matching uses Jaccard on exact keywords** — not embedding, more precise
6. **Resume embedded once at startup** — not per job

---

## What Is Not Built Yet (Future Weeks)

- **Cold email pipeline** — harvest recruiter emails from Telegram groups, send via Gmail API
- **X (Twitter) job scraper** — monitor job-posting accounts, extract JD links
- **Reddit monitor** — watch r/forhire, r/remotework, surface posts to Telegram
- **Web UI / dashboard** — view all jobs, rescore, mark applied
- **Apply tracking** — track which jobs you applied to, response rate

---

## How To Give This Context To A New AI

Paste this entire file and then say exactly what you want changed or built next.
The AI has everything it needs: structure, schema, decisions made, stack, and status.
```