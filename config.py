"""
config.py — Loads environment variables and defines all constants / company slug lists.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ─── Telegram ────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID: str = os.getenv("TELEGRAM_CHANNEL_ID", "")

# ─── Pipeline tuning ─────────────────────────────────────────────────────────
SIMILARITY_THRESHOLD: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.45"))
RUN_INTERVAL_HOURS: int = int(os.getenv("RUN_INTERVAL_HOURS", "6"))
TOP_JOBS_PER_RUN: int = 20          # max jobs posted per scheduler run
DRY_RUN_PRINT_TOP: int = 10         # jobs printed on --dry-run

# ─── Embedding model ─────────────────────────────────────────────────────────
EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"

# ─── Database ─────────────────────────────────────────────────────────────────
DB_PATH: str = "jobs.db"
LOG_FILE: str = "pipeline.log"

# ─── Scraper retry settings ──────────────────────────────────────────────────
MAX_RETRIES: int = 3
RETRY_BASE_DELAY: float = 1.0       # seconds; doubles each retry
REQUEST_TIMEOUT: float = 15.0       # seconds

# ─── Company slugs ───────────────────────────────────────────────────────────

GREENHOUSE_SLUGS: list[str] = [
    "stripe",
    "notion",
    "figma",
    "linear",
    "vercel",
    "supabase",
    "openai",
    "anthropic",
    "scale",
    "huggingface",
    "mistral",
    "perplexity",
    "cohere",
    "together",
    "replicate",
    "airbnb",
    "coinbase",
    "brex",
    "rippling",
    "retool",
    "clerk",
    "resend",
    "planetscale",
]

LEVER_SLUGS: list[str] = [
    "netflix",
    "spotify",
    "discord",
    "canva",
    "databricks",
    "snowflake",
    "airtable",
    "loom",
    "miro",
    "zapier",
    "webflow",
    "framer",
    "descript",
    "benchling",
    "anduril",
    "palantir",
    "ramp",
    "carta",
    "lattice",
]

# ─── Resume text ─────────────────────────────────────────────────────────────
RESUME_TEXT: str = """
Manish Kumar Singh
+91-9198171021 | manish31311@gmail.com | LinkedIn | GitHub | LeetCode | Codechef

Experience

Software Developer  April 2025 – April 2026
Gun Made (Brady's Blogs LLC) · Remote (US)
• Architected a high-performance search and retrieval system using Elasticsearch, engineering complex
  queries for full-text search, multi-faceted filtering, and dynamic sorting across a 1+ billion item
  database reducing average retrieval time by 30% and enabling real-time product discovery at scale.
• Engineered a domain-aware consensus voting pipeline in .NET that reconciles product data across
  multiple retailer sources, enforcing domain-level deduplication to eliminate duplicate votes from
  multi-location stores and produce authoritative UPC-to-brand/model mappings across a 1B+ item catalog.
• Rebuilt the frontend of GunMade.com using Svelte and JavaScript shipped a reusable component library,
  implemented SEO best practices, and drove Google PageSpeed scores from 60 → 90 across multiple pages
  through targeted performance optimizations.
• Developed a full-stack content management system using Django and Python, delivering REST APIs that
  enabled dynamic updates to blog author profiles, bios, profile pictures, and social links replacing
  manual workflows with a scalable, self-serve editorial backend.
• Maintained and extended a Django + SQL worker pipeline responsible for backend data processing,
  writing and optimizing SQL queries and API endpoints to support product ingestion and catalog
  management workflows.

Full Stack Intern  July 2024 – April 2025
Whatbytes (Certificate) · Bangalore, India
• Built and deployed high-performance web applications using Next.js, Svelte, and Angular for platforms
  like LoginRadius.com and EnrichlyHealth.com, leading to a 30%+ increase in engagement and reduced
  system latencies by 25%-35%.
• Architected scalable backend solutions with Django, integrating AWS S3 for cloud storage and Stripe
  for payments on InPixr.com, boosting transaction success rates by 25% and improving overall
  efficiency by 40%.

Projects

Poolify: API Gateway | Go, Gin, PostgreSQL, Redis, GORM, Next.js
• Architected an AI API Gateway in Go + Gin proxying requests to upstream LLM providers, handling full
  SSE streaming pipelines via native Goroutines and a configurable concurrent Worker Pool.
• Engineered a Per-User Round-Robin Fair-Queue Scheduler to prevent request starvation across concurrent
  users, and a Redis Token Bucket rate limiter with deferred token deduction post-SSE stream completion.
• Built an automated API Key Pool with round-robin rotation, self-healing 429 fallback with 60s Redis
  cooldowns, and a SHA-256 response cache serving repeated prompts at zero token cost.

Connect: Social Media App | React, JavaScript, Appwrite, Tailwind
• Developed a feature-rich social media application with React, integrating Appwrite for secure user
  authentication, post management, and personalized profile customization.
• Enhanced content exploration with debounced search functionality, infinite scrolling, and interactive
  engagement features like post liking and saving.

Technical Skills
Languages: JavaScript, Go, C#, C++, Python, SQL (Postgres), TypeScript
Frameworks: React, Next.js, Svelte, Django REST Framework, .NET, Gin, Redux, Django, Node.js, Angular
Libraries: Framer Motion, GSAP, Shadcn, Appwrite, Tailwind CSS
Tools & Databases: Redis, PostgreSQL, Elasticsearch, GORM, Docker, AWS S3, Amazon DynamoDB

Education
Dr. A.P.J Abdul Kalam Technical University  Prayagraj, Uttar Pradesh
Bachelor of Technology in Electronics  Sep 2021 – June 2025
"""
