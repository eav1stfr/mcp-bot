# Couple Bot

A private Telegram bot for two people (the owner and his girlfriend) to manage their shared lists: wishlists, movies, places and date ideas. You can use slash commands, or just talk to it in plain language. An LLM (OpenAI, via the Responses API) works out what you want and calls the right operation.

> **Status:** all three phases are built and merged, and the bot runs locally behind a tunnel. The Vercel deploy is still to come.

| Phase | Scope | State |
|---|---|---|
| 1. Backend | Scaffold, tables, services, REST API | ✅ done |
| 2. Telegram bot | aiogram webhook, slash commands, `processed_updates` dedupe | ✅ done |
| 3. Agent | Tool-use loop over the phase 1 services, `chat_history`, delete confirmations (`pending_confirmations`) | ✅ done |
| 4. Deploy | Daily cleanup cron (built), Vercel + Neon (see [Deploying](#deploying-to-vercel)) | in progress |

## Features

| Area | What it does |
|---|---|
| **Wishlists** | Each person keeps their own wishlist, and each can see the other's. |
| **Movies** | A shared list of movies to watch. Once a movie is watched, each person can give their own grade. |
| **Places** | A shared list of places to visit. Once a place is visited, each person can give their own grade and optional short feedback. |
| **Actions** | A shared list of **date ideas**: things to do together, optionally tagged indoor/outdoor and cheap/medium/expensive. An idea is just marked done; there's no assignee, due date or review. |

Example messages:

- *"what is her wishlist?"*
- *"add Dune 2 to our movies"*
- *"I give Dune 2 an 8"*
- *"what places haven't we visited yet?"*
- *"we want to be outside and have no money, any ideas?"*

For quick reads without the LLM there are slash commands: `/wishlist` (`/wishlist partner` for the partner's), `/movies`, `/places`, `/actions`.

Only the operations that are actually needed get built, not full CRUD for everything (see [Operations](#operations)).

**Out of scope for v1:** reminders, important dates, scheduled notifications (see [Later / ideas](#later--ideas)).

## Tech stack

| Topic | Choice |
|---|---|
| Language | Python 3.12+ |
| Tooling | uv (dependencies, `uv.lock`), mise (Python version, tasks), ruff (`select = ["ALL"]`) |
| Backend | FastAPI, plain `def` routes |
| Database | PostgreSQL 17: docker compose locally, Neon free tier in production (planned) |
| ORM | **Sync SQLModel** (SQLAlchemy 2.1) with the **psycopg 3** driver |
| Migrations | Alembic, run by hand or in CI |
| Telegram library | aiogram 3.x (phase 2; the FastAPI webhook endpoint passes each update into the aiogram dispatcher, and async handlers call the sync services through `run_in_threadpool`) |
| Hosting | Vercel Hobby (free), FastAPI as a Vercel Function, bot in **webhook mode** (no long polling) |
| LLM | OpenAI Responses API, model `gpt-5.4-mini` with low reasoning effort by default, via the official `openai` Python SDK (`app/agent/service.py`) |

**LLM billing:** a ChatGPT subscription does **not** include API access. API usage is billed separately on platform.openai.com (pay-as-you-go). At this scale the cost is very low (see [Cost](#llm-cost-estimate)).

## Key design decisions

- **Layering:** router → service → repository → database. Business logic lives only in the services; REST routes, slash commands and LLM tool handlers are thin layers over them.
- **Direct tool calling.** The bot defines the tools, the model picks one, and the bot runs it by calling the services directly, not over HTTP.
- **No MCP in v1.** Later the same services could be exposed as a remote MCP server and added as a custom connector in an AI chat app.
- **No auth tokens; the `users` table is the allowlist.** Only two people use the app. A REST request names its user with the `X-Telegram-User-Id` header, and an unknown ID gets 401. The bot checks the sender the same way and ignores everyone else without replying.
- **Identity is relative.** Services take the acting user plus `me` / `partner`, never raw user IDs from input, so the REST API and the LLM tools mean the same thing. Each user record has a `partner_id`, so the app always knows who "me" and "partner" are.
- **Destructive actions:** deletes made through the bot need explicit confirmation with Telegram inline buttons (see [Delete confirmations](#delete-confirmations)).

## Architecture

```
Telegram (2 users)
      │  HTTPS webhook (secret token header)
      ▼
Vercel Function: FastAPI app
  ├─ POST /telegram/webhook ─► aiogram dispatcher
  │       ├─ allowlist check (users table)
  │       ├─ slash commands ───────────────┐
  │       ├─ inline-button callbacks ──────┤
  │       └─ free text ─► agent loop ──────┤──► services ──► repositories ──► Postgres (Neon)
  │                         ▲   │          │
  │                         │   ▼          │
  │                    OpenAI API (tools)  │
  └─ /api/* REST routes ───────────────────┘
```

### Serverless constraints (Vercel)

- **No long-lived process:** no polling, no in-process scheduler, no in-memory state. Chat history and pending confirmations are stored in Postgres.
- **Webhook handling:** process the update inside the request and **always return HTTP 200**, even after an internal error (a non-200 makes Telegram re-deliver the update). Deduplicate by `update_id` (table `processed_updates`).
- Verify the `X-Telegram-Bot-Api-Secret-Token` header against `TELEGRAM_WEBHOOK_SECRET`, which is set via `setWebhook(secret_token=...)`.
- Send `sendChatAction("typing")` before calling the LLM.
- Vercel Hobby allows up to 300 s per invocation. An agent turn should take a few seconds, but the loop is still capped at 5 tool iterations.
- **DB connections:** use Neon's **pooled** connection string. The engine uses `NullPool` and `connect_args={"prepare_threshold": None}`, which turns off psycopg's automatic prepared statements because the transaction-mode pooler doesn't support them.
- **Migrations** run locally or in CI against `DATABASE_URL`, not during the Vercel build or on startup (`RUN_MIGRATIONS_UPON_LAUNCH` is off by default).
- Vercel Hobby is for non-commercial personal use only, which fits this project.

### Request flow (free text)

1. A Telegram update arrives. Check the secret header, dedupe `update_id`, and drop the update if `from_user.id` is not in `users`. Any text that doesn't start with `/` goes to the agent.
2. Send the "typing" chat action, then build the system prompt (`app/agent/prompts.py`): fixed rules first (reply in the user's language, keep answers short and plain, never guess list contents, call delete tools right away), then the sender's name, the partner's name and today's date (Almaty time). The rules come first and never change, so OpenAI's automatic prompt caching can reuse them.
3. Load the last `CHAT_HISTORY_LIMIT` (20) messages of `chat_history` for this chat.
4. Call the OpenAI Responses API with the history, the new message and the 18 tool definitions (`store=False`: nothing is kept on OpenAI's side; the encrypted reasoning is sent back within the turn).
5. For each `function_call`, run the tool as the sender (resolving `me` / `partner`) and send back a `function_call_output` (compact JSON with item IDs). Errors go back as text starting with `Error:` instead of crashing the loop. Loop, up to `AGENT_MAX_ITERATIONS` (5) model calls.
6. Once the response has no tool calls, send its text to Telegram and save the turn (user text and reply only, not the tool calls) to `chat_history`.
7. Delete tools don't delete anything (see below).

### Delete confirmations

The model never deletes anything itself. A delete tool (`delete_movie` etc.) checks that the item exists and that the user may delete it, then stores a row in `pending_confirmations`: who it was proposed to, the action (`delete_movie`, ...), the target ID, a description such as *Delete the movie "Dune" and its ratings?*, and an expiry (`CONFIRMATION_TTL_MINUTES`, 30). After the reply, the bot sends that description with **Delete** and **Cancel** buttons, whose callback data is just the row's ID.

When a button is pressed, the callback handler loads the row. It shows "expired or isn't yours" if the row is gone, belongs to the other person, or is past its expiry. Otherwise it deletes the row, and on Delete calls the regular service delete. Then it edits the message so the buttons disappear and can't be pressed twice.

This keeps a misunderstood message ("delete Dune" when there are two) from destroying data: the user always sees what will go and has to press the button. The table is in Postgres because a serverless function keeps no memory between the message and the button press.

## Data model

Built in phase 1:

```
users
  id PK, telegram_id BIGINT UNIQUE NOT NULL, name,
  partner_id FK users NULL (SET NULL), created_at

wishlist_items
  id, owner_id FK users (CASCADE), title, link NULL, price NUMERIC NULL,
  note NULL, created_at, updated_at

movies
  id, title, year INT NULL, note NULL, added_by FK users NULL (SET NULL),
  status ENUM('to_watch','watched') DEFAULT 'to_watch', watched_at NULL,
  created_at

movie_ratings
  id, movie_id FK movies (CASCADE), user_id FK users (CASCADE),
  score SMALLINT CHECK (1..10), comment NULL, created_at, updated_at
  UNIQUE (movie_id, user_id)

places
  id, title, location NULL (city / address), link NULL (maps URL), note NULL,
  added_by FK users NULL (SET NULL),
  status ENUM('want_to_visit','visited') DEFAULT 'want_to_visit',
  visited_at NULL, created_at

place_reviews
  id, place_id FK places (CASCADE), user_id FK users (CASCADE),
  score SMALLINT CHECK (1..10), feedback TEXT NULL, created_at, updated_at
  UNIQUE (place_id, user_id)

actions                                  -- date ideas
  id, title, note NULL, created_by FK users NULL (SET NULL),
  setting ENUM('indoor','outdoor') NULL,
  price ENUM('cheap','medium','expensive') NULL,
  status ENUM('todo','done') DEFAULT 'todo', done_at NULL, created_at
```

Postgres enums store the member names (`TO_WATCH`); the API speaks the values (`to_watch`).

Built in phase 2:

```
processed_updates                        -- webhook dedupe
  update_id BIGINT PK, created_at        -- deleted after 3 days by the cleanup cron
```

Built in phase 3:

```
chat_history                             -- context replayed to the model
  id, chat_id BIGINT (indexed), role ENUM('user','assistant'),
  content TEXT, created_at               -- deleted after 7 days by the cleanup cron

pending_confirmations                    -- deletes awaiting a button press
  id, user_id FK users (CASCADE),
  action ENUM('delete_wishlist_item','delete_movie','delete_place','delete_action'),
  target_id INT, description VARCHAR(300), expires_at, created_at
                                         -- deleted once expired by the cleanup cron
```

The two `users` rows are created with `scripts/seed_users.py`. There's no sign-up flow.

### Permission rules

- **Wishlists:** only the owner can add, edit or delete their items. The partner can only read them.
- **Movies, places, actions:** shared. Either person can add, edit or delete.
- **Ratings and reviews:** each person can only create or change their own. Both people's ratings are visible to both.
- Rating a movie automatically sets it to `watched`; reviewing a place sets it to `visited`. Marking an action `done` stamps `done_at`, and setting it back to `todo` clears it.

## Operations

### REST API (built)

All routes are under `/api` and need the `X-Telegram-User-Id` header of a known user. `/docs` and `/openapi.json` are served only when `DEBUG` is on. The REST API exists for debugging, a future Telegram Mini App, or an MCP server; the bot and the agent call the services directly.

```
GET    /health                                  (no header needed)

GET    /api/users/me                            caller and partner

GET    /api/wishlist?person=me|partner          POST   /api/wishlist
PATCH  /api/wishlist/{item_id}                  DELETE /api/wishlist/{item_id}

GET    /api/movies?status=                      POST   /api/movies
PATCH  /api/movies/{movie_id}                   DELETE /api/movies/{movie_id}
PUT    /api/movies/{movie_id}/rating            (upsert own rating)

GET    /api/places?status=                      POST   /api/places
PATCH  /api/places/{place_id}                   DELETE /api/places/{place_id}
PUT    /api/places/{place_id}/review            (upsert own review)

GET    /api/actions?status=&setting=&price=     POST   /api/actions
PATCH  /api/actions/{action_id}                 DELETE /api/actions/{action_id}
```

List filters combine with AND, and a filter left out matches everything. An action with no `setting` or `price` only shows up when that filter is left out. Lists aren't paginated (they're small).

Known caveat: Telegram IDs aren't secret, so don't serve `/api` publicly without revisiting auth. The current idea is to serve it only when `DEBUG` is on.

`GET /cron/cleanup` (outside `/api`, hidden from `/docs`) is called once a day by Vercel's cron; see [Daily cleanup](#daily-cleanup-cron).

`POST /telegram/webhook` (outside `/api`, hidden from `/docs`) takes Telegram updates. It needs the `X-Telegram-Bot-Api-Secret-Token` header, answers 401 without it, and 200 to everything else.

### LLM tools (`app/agent/tools.py`)

| Area | Tool | Params |
|---|---|---|
| Wishlist | `get_wishlist` | `person: me\|partner` |
| | `add_wishlist_item` | `title`, `link?`, `price?`, `note?` (always the sender's own list) |
| | `update_wishlist_item` | `item_id`, `title?`, `link?`, `price?`, `note?` |
| | `delete_wishlist_item` | `item_id` (needs confirmation) |
| Movies | `list_movies` | `status?: to_watch\|watched\|all` (includes both ratings) |
| | `add_movie` | `title`, `year?`, `note?` |
| | `update_movie` | `movie_id`, `title?`, `status?`, `note?` |
| | `delete_movie` | `movie_id` (needs confirmation) |
| | `rate_movie` | `movie_id`, `score: 1-10`, `comment?` (sender's own rating) |
| Places | `list_places` | `status?: want_to_visit\|visited\|all` (includes both reviews) |
| | `add_place` | `title`, `location?`, `link?`, `note?` |
| | `update_place` | `place_id`, `title?`, `location?`, `link?`, `status?`, `note?` |
| | `delete_place` | `place_id` (needs confirmation) |
| | `review_place` | `place_id`, `score: 1-10`, `feedback?` (sender's own review) |
| Actions | `list_actions` | `status?: todo\|done\|all`, `setting?: indoor\|outdoor`, `price?: cheap\|medium\|expensive` |
| | `add_action` | `title`, `note?`, `setting?`, `price?` |
| | `update_action` | `action_id`, `title?`, `note?`, `setting?`, `price?`, `status?` |
| | `delete_action` | `action_id` (needs confirmation) |

Tool descriptions say when to use each tool (e.g. "use `list_movies` first to find a `movie_id` when the user names a movie"). Tools aren't `strict`: strict mode needs every field to be required, and update tools have to tell a missing field from `null` (which clears it). Picking *which* date idea fits ("anniversary", "cozy") is the LLM's job: it lists ideas filtered by setting and price, then chooses. Since `price` matches a single value, "medium or cheaper" means listing without `price` (or calling twice).

## Configuration

Set these in a local `.env` (see `.env.example`) and later in the Vercel project settings. Never commit `.env`.

Used now:

```
DATABASE_URL=postgresql://user:password@localhost:5432/couple_bot
                                # production: Neon's *pooled* string, ...?sslmode=require
DEBUG=true                      # false in production: hides /docs and /openapi.json
RUN_MIGRATIONS_UPON_LAUNCH=false  # keep off on Vercel
# Optional: APP_VERSION, DEFAULT_PAGE_SIZE, GLOBAL_API_PREFIX (/api),
#           PLACE_MIN_SCORE, PLACE_MAX_SCORE (changing these needs a new migration)
```

Telegram bot (required):

```
TELEGRAM_BOT_TOKEN=             # from @BotFather
TELEGRAM_WEBHOOK_SECRET=        # random string, also passed to setWebhook
```

Agent (`app/config/agent_config.py`):

```
OPENAI_API_KEY=                 # from platform.openai.com (separate from ChatGPT);
                                # unset, free text fails but commands still work
# Optional: LLM_MODEL (gpt-5.4-mini), LLM_REASONING_EFFORT (none|low|medium|high; low),
#           AGENT_MAX_ITERATIONS (5), CHAT_HISTORY_LIMIT (20),
#           CONFIRMATION_TTL_MINUTES (30)
```

Cleanup cron (`app/config/cron_config.py`):

```
CRON_SECRET=                    # required; `openssl rand -hex 32`
# Optional: CHAT_HISTORY_RETENTION_DAYS (7), PROCESSED_UPDATES_RETENTION_DAYS (3)
```

There's no `ALLOWED_TELEGRAM_IDS` or `API_TOKEN`: the `users` table is the allowlist.

## Running locally

```sh
mise install                                  # Python 3.12
uv sync
cp .env.example .env
mise run db                                   # Postgres 17 on :5432 (docker compose)
mise run migrate                              # alembic upgrade head
uv run python -m scripts.seed_users \
    --user <telegram_id> <name> --user <telegram_id> <name>
mise run dev                                  # http://localhost:8000/docs
```

To talk to the bot locally, expose the app with a tunnel and point Telegram at it (the tunnel URL changes on every restart, so set it again each time):

```sh
cloudflared tunnel --url http://localhost:8000      # brew install cloudflared
uv run python -m scripts.set_webhook https://<tunnel host>
uv run python -m scripts.set_webhook --info         # last delivery error, if any
uv run python -m scripts.set_webhook --delete       # when you're done
```

In `/docs`, send the `X-Telegram-User-Id` header with one of the seeded IDs.

Checks (there are no automated tests; this is a personal project):

```sh
uv run ruff check .
uv run python scripts/check_migrations.py     # migration chain stays linear
uv run alembic downgrade base && uv run alembic upgrade head
uv run alembic check                          # models match the DB
```

## Project layout

```
app/
  main.py              FastAPI app, lifespan, /health, router registration
  database.py          sync engine (NullPool, prepare_threshold=None)
  config/
    base.py            CONFIG (pydantic-settings), fastapi_config
    places_config.py   per-feature settings (place score bounds)
    bot_config.py      Telegram token and webhook secret
  common/              base classes only: Model, AbstractSchema,
                       ModelRepository, exceptions, get_session, time utils
  users/               each feature package has: models, constants,
  wishlists/           schemas, repository, service, router,
  movies/              dependencies (and utils where needed)
  places/
  actions/
  bot/                 webhook route, its dependencies (secret check,
                       sender lookup), aiogram dispatcher, command,
                       free-text and button handlers, list formatting
  agent/               agent loop (service), tool schemas and handlers,
                       system prompt, chat_history and
                       pending_confirmations models
  cron/                daily cleanup endpoint, its secret check,
                       service and response schema
  config/agent_config.py  OpenAI key, model, loop limits
  config/cron_config.py   cron secret, retention days
alembic/               env.py, versions/
vercel.json            daily cron schedule
scripts/
  seed_users.py        create/update the two users and link them
  check_migrations.py  verify the migration chain is linear
  set_webhook.py       point Telegram at a URL, set the command menu
docker-compose.yml     local Postgres only
mise.toml / pyproject.toml / uv.lock / alembic.ini / .env.example
```

The bot has no aiogram middleware: FastAPI dependencies on the webhook route check the secret and look up the sender, and `dp.feed_update(..., actor=..., session=...)` hands both to the handlers. Vercel finds the app by itself: it looks for a top-level `app` in `app/main.py`.

## Daily cleanup cron

Vercel has no always-on process, so instead of a background worker, Vercel itself calls an endpoint once a day:

- `vercel.json` declares the schedule: `GET /cron/cleanup` at `0 22 * * *`, which is UTC, so 03:00 in Almaty. On the Hobby plan a cron runs at most once a day and fires sometime within that hour.
- Vercel sends `Authorization: Bearer <CRON_SECRET>`; anything else gets 401.
- In one transaction, the endpoint deletes `chat_history` older than `CHAT_HISTORY_RETENTION_DAYS`, `pending_confirmations` past their expiry, and `processed_updates` older than `PROCESSED_UPDATES_RETENTION_DAYS`. It returns and logs the counts.
- Vercel doesn't retry a failed run and may occasionally skip or repeat one. Deleting "everything older than N days" gives the same result however often it runs, so the next night catches up.
- Crons run only on the production deployment. Locally, call it yourself:

```sh
curl -H "Authorization: Bearer $CRON_SECRET" http://localhost:8000/cron/cleanup
```

The path in `vercel.json` must match the route exactly (no trailing slash): Vercel's cron doesn't follow redirects.

## Deploying to Vercel

Vercel runs the FastAPI app as a serverless function: no server or Docker to manage, and nothing runs between requests. The database lives on Neon. Docker is only for the local Postgres.

1. **Database (Neon).** Create a free project on neon.tech. Copy two connection strings from *Connect*: the **pooled** one (host contains `-pooler`) for the app, and the **direct** one for migrations. Then from your machine:

   ```sh
   DATABASE_URL='<direct string>' uv run alembic upgrade head
   DATABASE_URL='<direct string>' uv run python -m scripts.seed_users \
       --user <telegram_id> <name> --user <telegram_id> <name>
   ```

2. **Project (Vercel).** On vercel.com/new, import the GitHub repo. Vercel detects FastAPI from `pyproject.toml` and `app/main.py`; leave the build settings at their defaults.
3. **Environment variables.** Under *Project → Settings → Environment Variables*, add these for **Production**:
   `DATABASE_URL` (pooled string), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `OPENAI_API_KEY`, `CRON_SECRET`, `DEBUG=false`. Mark the secrets as sensitive. A deployment keeps the values it was built with, so after changing a variable, redeploy (*Deployments → ⋯ → Redeploy*).
4. **Deploy (CD).** Importing the repo connects it to Vercel, and from then on every push or merge to `master` deploys to production by itself. Other branches get preview builds; set *Settings → Build and Deployment → Ignored Build Step* to **Only build production** to skip them. Previews have no environment variables (and must never get the production database), so they'd only fail anyway. Don't put an `ignoreCommand` in `vercel.json`: a `$VERCEL_ENV` check there canceled production builds too. There's no separate CI; run the checks from [Running locally](#running-locally) before merging. The production URL looks like `https://<project>-<account>.vercel.app`. Check `https://<url>/health`.
5. **Webhook.** Point Telegram at production (this replaces the tunnel):

   ```sh
   uv run python -m scripts.set_webhook https://<project>-<account>.vercel.app
   uv run python -m scripts.set_webhook --info
   ```

   This uses `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET` from your local `.env`, so they must match the values on Vercel.
6. **Cron.** After the first production deploy, the job shows under *Observability → Schedules → Cron Jobs*, with its logs. To try it right away: `curl -H "Authorization: Bearer <CRON_SECRET>" https://<url>/cron/cleanup`.

Logs from the app (agent calls, tool calls, cleanup counts) are under *Logs* in the project. New migrations are applied by hand the same way as step 1, before merging code that needs them.

## LLM cost estimate

A typical turn sends about 3–5K input tokens (system prompt + 18 tool schemas + history) and makes 1–3 calls; with a mini model that's a fraction of a cent per message, so a couple's use stays around a dollar a month. Check current `gpt-5.4-mini` prices on OpenAI's pricing page. The rules and tools come first and are the same every time, so most input tokens are billed at the cached rate after the first call (all calls share one `prompt_cache_key`). Every call logs its token counts (`in`, `cached`, `out`, `reasoning`) at INFO level, so real usage shows in the logs.

## Later / ideas

- **Reminders & important dates.** On Vercel Hobby, cron jobs run at most once a day, so a daily digest is possible ("today: anniversary"). Exact-time reminders would need an external pinger (e.g. a free cron service hitting a protected endpoint) or a different host.
- **MCP server:** expose the services as a remote MCP server and add it as a custom connector in an AI chat app, so you can ask "what's on her wishlist?" from there too.
- Telegram Mini App for browsing lists visually.
- Movie metadata (posters, year) from TMDB. Map links for places.
- A "reserved" flag on wishlist items, hidden from the owner (surprise mode).
- Replace `HTTPException` in services with app-level exceptions, mapped to HTTP in routers and to tool errors in the agent.

## Open questions

- Which language(s) will you chat in? (The system prompt tells the model to reply in the user's language.)
