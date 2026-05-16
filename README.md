# 🔍 Job Intelligence Pipeline

Scrapes jobs from Greenhouse, Lever, HN, RemoteOK, and YC WaaS — scores them against your resume using **100% local AI** (no API keys, no cost) — and posts ranked results to Telegram every 6 hours.

---

## Prerequisites

- Python 3.11+
- A Telegram account

---

## Setup in 5 Steps

### Step 1 — Install

```bash
cd job_pipeline
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate

pip install -r requirements.txt
```

> **First run:** sentence-transformers downloads `all-MiniLM-L6-v2` (~90 MB). Only happens once.

### Step 2 — Add your resume

Drop your resume into the project root as `resume.txt` (recommended) or `resume.pdf`.  
At startup, the pipeline prints a skill summary — verify it looks correct.

### Step 3 — Create your Telegram bot

1. Open Telegram → search **@BotFather**
2. `/newbot` → follow prompts → get token `123456789:AAF...`
3. Create a channel → **Manage → Administrators → add bot** with "Post Messages" permission
4. Get your channel ID:
   - Public: `@your_channel_name`
   - Private: forward any channel message to [@userinfobot](https://t.me/userinfobot)

### Step 4 — Configure

```bash
cp .env.example .env
```

Edit `.env`:
```
TELEGRAM_BOT_TOKEN=123456789:AAF...
TELEGRAM_CHANNEL_ID=@your_channel_name
```

Edit `config.yaml` to set your target job titles and locations.

### Step 5 — Run

```bash
python main.py test-telegram      # verify bot works
python main.py run --dry-run      # preview matches, no posting
python main.py run --run-once     # run once then exit
python main.py run                # run + schedule every 6h
```

---

## How Scoring Works

Every job gets a **weighted 3-component score** — no API calls, runs fully offline:

```
score = (title_weight  × title_cosine)
      + (desc_weight   × description_cosine)
      + (skills_weight × jaccard_skill_overlap)
```

| Component | Default Weight | What it measures |
|---|---|---|
| `title_cosine` | 40% | How similar the job title is to your resume (via sentence-transformers) |
| `description_cosine` | 45% | How similar the full job description is to your resume |
| `jaccard_skill_overlap` | 15% | Exact skill keyword overlap between your resume and the job |

**Tuning:** Change `title_weight`, `description_weight`, `skills_weight` in `config.yaml`. They will be auto-normalised if they don't sum to 1.0.

---

## How Skills Matching Works

The pipeline uses a hand-curated vocabulary of ~300 tech skills (in `skills_vocab.py`) grouped into categories:

- **Languages:** python, go, typescript, rust, java, kotlin, swift, c++, ...
- **Frameworks:** fastapi, django, react, nextjs, vue, svelte, gin, spring, ...
- **Databases:** postgres, mongodb, redis, elasticsearch, supabase, snowflake, ...
- **Cloud:** aws, gcp, azure, docker, kubernetes, terraform, vercel, ...
- **ML:** pytorch, tensorflow, huggingface, langchain, pandas, spark, ...
- **Tools:** git, kafka, rabbitmq, github actions, grafana, sentry, ...

**Resume skills** are extracted once at startup. **Job skills** are extracted per-job from the title + description. The **Jaccard similarity** (intersection ÷ union) of the two sets becomes the `skills_weight` component.

The top 5 overlapping skills are shown in each Telegram message:
```
🛠 Skills: python, fastapi, postgres, redis, docker
```

---

## CLI Commands

| Command | Description |
|---|---|
| `python main.py run` | Full run + scheduler |
| `python main.py run --dry-run` | Print top matches to console, no Telegram |
| `python main.py run --run-once` | Run once then exit |
| `python main.py discover` | Company auto-discovery only |
| `python main.py backfill` | Re-score all DB jobs, post newly qualifying |
| `python main.py stats` | DB stats: skills, score distribution, avg by source |
| `python main.py test-telegram` | Send test message |

---

## config.yaml — Every Field Explained

```yaml
user:
  target_titles:          # Fuzzy-matched against job titles (threshold 60/100)
    - "Backend Engineer"

  target_locations:       # Empty [] = accept ALL locations
    - "Remote"            # Always matches "remote", "anywhere", "worldwide"
    - "India"

  experience_level:       # junior | mid | senior | any
    - "mid"               # Filters out pure entry-level jobs when set
    - "senior"

  blacklist_companies: [] # Never show jobs from these companies
  blacklist_keywords:  [] # Skip if any keyword appears in title or description

sources:
  greenhouse: true        # boards.greenhouse.io/{slug}/jobs.json
  lever: true             # api.lever.co/v0/postings/{slug}
  hackernews: true        # Monthly "Ask HN: Who is Hiring?"
  remoteok: true          # remoteok.com/api
  workatastartup: true    # YC Work at a Startup

scoring:
  similarity_threshold: 0.45  # Min score to store/consider a job
  title_weight: 0.40          # Weight for title-vs-resume cosine
  description_weight: 0.45    # Weight for description-vs-resume cosine
  skills_weight: 0.15         # Weight for Jaccard skill overlap
  experience_level_filter: true  # Filter out junior-only jobs

companies:
  mode: "manual"          # manual | auto | both
  custom_list:            # Always scraped slugs (Greenhouse + Lever)
    - stripe

telegram:
  enabled: true
  max_jobs_per_batch: 25  # Max jobs posted per run
  min_score_to_post: 0.50 # Score threshold to actually post (≥ similarity_threshold)

pipeline:
  run_every_hours: 6
  dry_run: false
  log_level: "INFO"
```

---

## Adding Custom Companies

**Greenhouse:** Test with `curl https://boards.greenhouse.io/SLUG/jobs.json`. Add slug to `custom_list`.

**Lever:** Test with `curl https://api.lever.co/v0/postings/SLUG?mode=json`. Add slug to `custom_list`.

---

## Tuning the Threshold

| Threshold | Effect |
|---|---|
| `0.30` | Very permissive — many results |
| `0.45` | Default — good balance |
| `0.55` | Strict — only close matches |

After changing threshold, run `python main.py backfill --dry-run` to preview, then `python main.py backfill` to post.

---

## FAQ: Why Am I Getting 0 Results?

**No resume file found**  
→ Drop `resume.txt` or `resume.pdf` into the `job_pipeline/` folder.

**Threshold too high**  
→ Lower `similarity_threshold` and `min_score_to_post` in `config.yaml`, then run `backfill`.

**Target titles too specific**  
→ Add variants: `"Engineer"`, `"Developer"`, `"SWE"`. Matching is fuzzy but needs some word overlap.

**All locations filtered**  
→ Add the job's location to `target_locations`, or set `target_locations: []` to accept all.

**Score is 0 for everything**  
→ Resume text might not be loading. At startup, look for the "RESUME ANALYSIS" box and check if skills were detected. If the box shows 0 skills, the resume file may not be readable.

**Telegram posting skipped silently**  
→ Run `python main.py test-telegram` to verify credentials.

**Scraper 404 errors**  
→ That company switched ATS. Remove the slug from `custom_list`.

---

## Running on a Free Server

### Railway.app
1. Push to GitHub (`.env` in `.gitignore`)
2. New Project → Deploy from GitHub
3. Add env vars: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL_ID`
4. Start command: `python main.py run`

### Render.com
1. New **Background Worker** service
2. Build: `pip install -r requirements.txt`
3. Start: `python main.py run`
4. Add env vars in the dashboard

### Local (persistent)
```bash
nohup python main.py run > pipeline.log 2>&1 &
```

---

## Zero-Cost Architecture

| Component | Tool | Cost |
|---|---|---|
| Job embedding | `sentence-transformers` (local) | Free |
| Skill matching | Vocabulary + Jaccard (local) | Free |
| Scraping | `httpx` + `beautifulsoup4` | Free |
| Storage | SQLite | Free |
| Notifications | Telegram Bot API | Free |
| Hosting | Railway/Render free tier | Free |

**No API keys required to run the core pipeline.**

---

## Project Structure

```
job_pipeline/
├── .env.example             # copy to .env
├── config.yaml              # your preferences
├── resume.txt               # drop your resume here
├── requirements.txt
│
├── main.py                  # CLI entry point
├── pipeline.py              # orchestration
├── config_loader.py         # config.yaml → AppConfig
├── database.py              # SQLite (jobs, companies, runs)
├── models.py                # Job + Company dataclasses
├── resume_parser.py         # PDF/txt loading + skill extraction
├── skills_vocab.py          # ~300 skill keywords + Jaccard utilities
├── matcher.py               # sentence-transformers + weighted scoring
├── filter.py                # title/location/blacklist/experience filtering
├── telegram_bot.py          # Telegram posting
├── company_discovery.py     # 5-source auto-discovery engine
│
└── scrapers/
    ├── base.py              # BaseScraper: retry, backoff, jitter
    ├── greenhouse.py
    ├── lever.py
    ├── hackernews.py
    ├── remoteok.py
    └── workatastartup.py
```
