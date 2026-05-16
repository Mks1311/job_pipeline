"""
skills_vocab.py — Curated tech skill vocabulary and Jaccard utilities.

~300 canonical skills with aliases; used by matcher.py and resume_parser.py.
"""

import re
from typing import Iterable

# Canonical skill names (lowercase, no duplicates)
SKILLS: tuple[str, ...] = (
    # Languages
    "python", "go", "golang", "typescript", "javascript", "rust", "java", "kotlin",
    "swift", "c", "cpp", "csharp", "ruby", "php", "scala", "elixir", "erlang",
    "haskell", "clojure", "dart", "r", "matlab", "lua", "perl", "objective-c",
  # Frameworks / web
    "fastapi", "django", "flask", "starlette", "rails", "spring", "spring boot",
    "express", "nestjs", "react", "nextjs", "vue", "nuxt", "svelte", "angular",
    "ember", "remix", "gin", "echo", "fiber", "actix", "rocket", "laravel",
    "symfony", "asp.net", "blazor", "htmx", "tailwind", "bootstrap", "graphql",
    "grpc", "rest", "websocket", "trpc", "solidjs", "qwik",
  # Databases / data stores
    "postgres", "postgresql", "mysql", "mariadb", "sqlite", "mongodb", "redis",
    "elasticsearch", "opensearch", "dynamodb", "cassandra", "couchdb", "neo4j",
    "supabase", "firebase", "snowflake", "bigquery", "redshift", "clickhouse",
    "duckdb", "timescaledb", "influxdb", "memcached", "cockroachdb", "planetscale",
  # Cloud / infra
    "aws", "gcp", "azure", "docker", "kubernetes", "k8s", "terraform", "pulumi",
    "ansible", "helm", "cloudformation", "serverless", "lambda", "ecs", "eks",
    "gke", "cloud run", "vercel", "netlify", "heroku", "digitalocean", "fly.io",
    "nomad", "consul", "vault", "istio", "nginx", "traefik", "caddy", "linux",
    "unix", "bash", "powershell",
  # ML / data
    "pytorch", "tensorflow", "keras", "scikit-learn", "sklearn", "pandas", "numpy",
    "scipy", "matplotlib", "seaborn", "plotly", "jupyter", "spark", "pyspark",
    "hadoop", "airflow", "dbt", "huggingface", "langchain", "llamaindex", "openai",
    "mlflow", "kubeflow", "xgboost", "lightgbm", "catboost", "opencv", "nltk",
    "spacy", "transformers", "vector database", "pinecone", "weaviate", "milvus",
    "rag", "fine-tuning", "nlp", "computer vision", "deep learning", "machine learning",
  # DevOps / observability / messaging
    "git", "github", "gitlab", "bitbucket", "github actions", "gitlab ci", "jenkins",
    "circleci", "travis ci", "argocd", "prometheus", "grafana", "datadog", "sentry",
    "new relic", "elk", "logstash", "kibana", "splunk", "kafka", "rabbitmq", "sqs",
    "sns", "nats", "pulsar", "celery", "redis streams", "zeromq",
  # APIs / auth / payments
    "oauth", "jwt", "openid", "stripe", "twilio", "sendgrid",
  # Testing / quality
    "pytest", "unittest", "jest", "mocha", "cypress", "playwright", "selenium",
    "postman", "insomnia", "sonarqube",
  # Mobile / desktop
    "react native", "flutter", "swiftui", "jetpack compose", "electron", "tauri",
  # Practices / paradigms
    "microservices", "event-driven", "serverless architecture", "ci/cd", "tdd", "bdd",
    "agile", "scrum", "kanban", "oop", "functional programming", "design patterns",
  # Security
    "oauth2", "ssl", "tls", "owasp", "penetration testing",
  # Other tools
    "figma", "jira", "confluence", "notion", "slack", "webpack", "vite", "rollup",
    "esbuild", "babel", "eslint", "prettier", "black", "mypy", "ruff", "poetry",
    "pip", "npm", "yarn", "pnpm", "cargo", "maven", "gradle", "make", "cmake",
    "protobuf", "avro", "parquet", "json", "yaml", "xml", "soap",
    "prisma", "sqlalchemy", "typeorm", "sequelize", "hibernate",
    "opencv", "tableau", "power bi", "looker", "databricks", "snowpipe",
    "socket.io", "redis pub/sub", "memcached",
)

# Map alternate spellings / brands to canonical names used in scoring output
ALIASES: dict[str, str] = {
    "golang": "go",
    "postgresql": "postgres",
    "k8s": "kubernetes",
    "sklearn": "scikit-learn",
    "node.js": "nodejs",
    "node": "nodejs",
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "c++": "cpp",
    "c#": "csharp",
    ".net": "asp.net",
    "amazon web services": "aws",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "microsoft azure": "azure",
    "amazon dynamodb": "dynamodb",
    "amazon sqs": "sqs",
    "amazon sns": "sns",
    "amazon lambda": "lambda",
    "react.js": "react",
    "vue.js": "vue",
    "next.js": "nextjs",
    "nuxt.js": "nuxt",
    "express.js": "express",
    "nest.js": "nestjs",
    "springboot": "spring boot",
    "ci cd": "ci/cd",
    "cicd": "ci/cd",
    "ml": "machine learning",
    "ai": "machine learning",
    "llm": "langchain",
    "postgres sql": "postgres",
    "pg": "postgres",
    "mongo": "mongodb",
    "k8": "kubernetes",
    "tf": "terraform",
    "gh actions": "github actions",
    "github-actions": "github actions",
    "gitlab-ci": "gitlab ci",
    "objective c": "objective-c",
    "obj-c": "objective-c",
    "ruby on rails": "rails",
    "ror": "rails",
    "apache spark": "spark",
    "apache kafka": "kafka",
    "apache airflow": "airflow",
    "hugging face": "huggingface",
    "open ai": "openai",
    "chatgpt": "openai",
    "gpt": "openai",
    "vector db": "vector database",
    "vector databases": "vector database",
    "fine tuning": "fine-tuning",
    "finetuning": "fine-tuning",
    "event driven": "event-driven",
    "serverless arch": "serverless architecture",
    "rest api": "rest",
    "rest apis": "rest",
    "graphql api": "graphql",
    "powerbi": "power bi",
    "power-bi": "power bi",
    "flyio": "fly.io",
    "traefik proxy": "traefik",
    "react-native": "react native",
    "jetpack": "jetpack compose",
    "compose ui": "jetpack compose",
    "swift ui": "swiftui",
    "amazon ecs": "ecs",
    "amazon eks": "eks",
    "google kubernetes engine": "gke",
    "amazon redshift": "redshift",
    "google bigquery": "bigquery",
    "elasticsearch opensearch": "opensearch",
    "elastic search": "elasticsearch",
    "postgre": "postgres",
    "postgre sql": "postgres",
    "ms sql": "mysql",
    "sql server": "mysql",
    "amazon rds": "postgres",
    "dynamo db": "dynamodb",
    "rabbit mq": "rabbitmq",
    "zero mq": "zeromq",
    "apache pulsar": "pulsar",
    "apache pulsar mq": "pulsar",
    "celery task": "celery",
    "pytest framework": "pytest",
    "playwright test": "playwright",
    "cypress e2e": "cypress",
    "webpack bundler": "webpack",
    "vite bundler": "vite",
    "eslint linter": "eslint",
    "prettier formatter": "prettier",
    "black formatter": "black",
    "mypy typing": "mypy",
    "ruff linter": "ruff",
    "poetry python": "poetry",
    "cargo rust": "cargo",
    "maven java": "maven",
    "gradle build": "gradle",
    "protobuf schema": "protobuf",
    "apache avro": "avro",
    "apache parquet": "parquet",
    "prisma orm": "prisma",
    "sql alchemy": "sqlalchemy",
    "type orm": "typeorm",
    "socketio": "socket.io",
    "socket io": "socket.io",
    "redis pubsub": "redis pub/sub",
    "pub sub": "redis pub/sub",
    "mem cache": "memcached",
    "mem cache d": "memcached",
    "amazon s3": "aws",
    "s3": "aws",
    "ec2": "aws",
    "cloud watch": "aws",
    "cloudwatch": "aws",
    "route53": "aws",
    "iam": "aws",
    "gcs": "gcp",
    "cloud storage": "gcp",
    "azure devops": "azure",
    "azure pipelines": "azure",
    "helm charts": "helm",
    "terraform hcl": "terraform",
    "pulumi iac": "pulumi",
    "ansible playbook": "ansible",
    "consul service mesh": "consul",
    "vault secrets": "vault",
    "istio mesh": "istio",
    "linux admin": "linux",
    "unix shell": "unix",
    "bash scripting": "bash",
    "zsh": "bash",
    "sh": "bash",
}

# Build canonical vocabulary: skills + alias targets
_CANONICAL: frozenset[str] = frozenset(
    {ALIASES.get(s, s) for s in SKILLS} | set(ALIASES.values())
)

# Search terms: every pattern maps to its canonical skill name
_SEARCH_TERMS: list[tuple[str, str]] = []
_seen_patterns: set[str] = set()

for skill in SKILLS:
    canonical = ALIASES.get(skill, skill)
    for term in (skill, canonical):
        key = term.lower().strip()
        if key and key not in _seen_patterns:
            _seen_patterns.add(key)
            _SEARCH_TERMS.append((key, canonical))

for alias, canonical in ALIASES.items():
    key = alias.lower().strip()
    if key and key not in _seen_patterns:
        _seen_patterns.add(key)
        _SEARCH_TERMS.append((key, canonical))

# Longest phrases first so "github actions" wins over "git"
_SEARCH_TERMS.sort(key=lambda x: len(x[0]), reverse=True)

_COMPILED: list[tuple[re.Pattern[str], str]] = []
for pattern, canonical in _SEARCH_TERMS:
    if re.match(r"^[a-z0-9]+$", pattern):
        regex = rf"\b{re.escape(pattern)}\b"
    else:
        regex = re.escape(pattern)
    _COMPILED.append((re.compile(regex, re.IGNORECASE), canonical))


def extract_skills_from_text(text: str) -> set[str]:
    """
    Return canonical skill names found in *text* via vocabulary + alias matching.

    Args:
        text: Job description, resume, or any free-form string.

    Returns:
        Set of canonical lowercase skill identifiers.
    """
    if not text or not text.strip():
        return set()

    found: set[str] = set()
    for regex, canonical in _COMPILED:
        if regex.search(text):
            found.add(canonical)
    return found


def jaccard_similarity(a: Iterable[str], b: Iterable[str]) -> float:
    """
    Jaccard index: |A ∩ B| / |A ∪ B|. Returns 0.0 if both sets are empty.

    Args:
        a: First skill set (e.g. resume skills).
        b: Second skill set (e.g. job skills).

    Returns:
        Similarity in [0.0, 1.0].
    """
    set_a = set(a)
    set_b = set(b)
    if not set_a and not set_b:
        return 0.0
    union = set_a | set_b
    if not union:
        return 0.0
    return len(set_a & set_b) / len(union)


def matched_skills_str(
    resume_skills: Iterable[str],
    job_skills: Iterable[str],
    max_n: int = 5,
) -> str:
    """
    Comma-separated top overlapping skills for display (e.g. Telegram).

    Args:
        resume_skills: Skills from the user's resume.
        job_skills:    Skills extracted from a job posting.
        max_n:         Maximum number of skills to return.

    Returns:
        Comma-separated string, or "" if no overlap.
    """
    overlap = sorted(set(resume_skills) & set(job_skills))
    if not overlap or max_n <= 0:
        return ""
    return ", ".join(overlap[:max_n])
