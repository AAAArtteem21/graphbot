# GraphBot

A Telegram bot that turns a plain-text question into a **chain of connected facts** and lets you take the whole thing with you as an **Obsidian vault**.

Ask about a topic, get a short answer in chat. Want the full picture? Export it as linked Markdown notes and explore it as a graph in Obsidian.

> **Status:** early development. See the [roadmap](#roadmap) for what already works.

---

## What it does

1. You send a query to the bot, e.g. `how did transformers evolve`.
2. An LLM turns the text into a structured search filter (entities, relation types, depth). It does **not** invent facts.
3. The engine finds matching nodes in the database and walks the graph of relations around them.
4. You get a **mini answer** in Telegram: the top connections, each with its source.
5. With a subscription you can download the **full graph** as a zip of `.md` files with `[[wikilinks]]`, ready to open in Obsidian.

## Why it is built this way

- **The graph comes from the database, not from the model.** The LLM only parses the question and phrases short captions over facts that were already found. Every relation stores its `source`, so any link can be checked.
- **The engine is domain-agnostic.** It only knows `entity`, `relation` and `event`. A domain (science, history, game lore...) is a plugin, so switching topics does not touch the core.
- **Heavy work stays off the request path.** The Telegram webhook answers fast; exports run in a background queue.

## How it works

```mermaid
flowchart TD
    U[User in Telegram] --> L{Within daily limit?}
    L -- no --> P[Show plans]
    L -- yes --> Q[LLM parses query to JSON filter]
    Q -- invalid JSON --> F[Fallback: full-text search]
    Q --> S[Find start nodes and walk relations]
    F --> S
    S -- nothing found --> N[Ask to refine the query]
    S --> M[Mini answer with sources]
    M --> D{Download full graph?}
    D -- yes --> B{Active subscription?}
    B -- no --> I[Invoice: Telegram Stars]
    B -- yes --> E[Background job: expand graph, build .md files, zip]
    E --> Z[Vault archive sent to chat]
```

## Architecture

| Layer | Modules |
|---|---|
| Client | Telegram bot, accounts and limits, subscription |
| Core | Query parser (LLM), graph search and ranking, Obsidian exporter |
| Data | Source adapters (import), storage, scheduled refresh |
| Support | Admin, analytics, monitoring |

### Data model

- `entity` — id, type, name, JSONB `properties`, optional date, search vector
- `relation` — from, to, type, `source_id`, confidence
- `source` — name, URL, license, import time
- `users`, `payments`, `queries`, `exports` — product side, independent from the graph

### Domain plugins

Everything domain-specific lives in one folder:

```
app/domains/<name>/
  adapter.py      # imports a data source into entity / relation
  types.yaml      # allowed entity and relation types
  prompts.py      # query-parsing and caption prompts
  ranking.py      # what counts as "important" in this domain
  templates/      # Markdown templates for the Obsidian export
```

The first demo domain is **science**: papers, topics and venues from OpenAlex (open scholarly metadata), connected by citations and topic links.

## Tech stack

Python 3.12 · FastAPI · aiogram 3 · PostgreSQL 16 (`tsvector`, `pg_trgm`) · SQLAlchemy 2 (async) · Alembic · Redis · Celery · Pydantic · Docker Compose

## Quick start

```bash
git clone <repo-url> graphbot && cd graphbot
cp .env.example .env        # fill in BOT_TOKEN and LLM_API_KEY
docker compose up --build
```

Check it is alive: <http://localhost:8000/health> should return `{"status": "ok"}`.

## CI checks

GitHub Actions checks Python syntax and names, applies database migrations,
runs the test suite against PostgreSQL, and builds the Docker image on pushes
and pull requests.

To enable administrator payment tools, set `ADMIN_USER_IDS` in `.env` to a
comma-separated list of Telegram user IDs. Admins can use `/payments` to inspect
the latest payments and `/refund <charge_id>` to refund a specific Stars payment.

## Project structure

```
app/
  main.py          # FastAPI app and Telegram webhook
  bot/             # aiogram handlers
  core/            # config, database, redis
  models/          # SQLAlchemy models
  services/        # parser, search, graph, export
  domains/         # domain plugins
  tasks/           # Celery jobs
migrations/        # Alembic
tests/
```

## Data and privacy

GraphBot is a general-purpose knowledge-graph engine. The demo uses open, non-personal data only, and no real datasets or credentials are stored in this repository. The project is not designed or intended for collecting or profiling personal data about individuals.

## Roadmap

- [x] Project skeleton, Docker Compose, health check
- [x] Database models and migrations (`entity`, `relation`, `source`)
- [x] OpenAlex importer for the science demo
- [x] Search and graph traversal (no LLM yet)
- [x] Telegram bot with mini answers
- [x] LLM query parsing with fallback
- [x] Obsidian export in a background job
- [x] Accounts, limits, subscriptions via Telegram Stars
- [x] Second domain (history or game lore) to prove the plugin model

## License

MIT
