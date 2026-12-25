# Mafia Online

A real-time multiplayer Mafia game for 5–12 players that runs in the browser.
Create a room, wait to mother players, and play: the server runs the night and day phases on timers,
keeps every role secret, and updates all screens instantly over WebSocket.

## Screenshots

| Lobby | Room |
|---|---|
| ![Lobby](docs/lobby.jpg) | ![Room](docs/room.jpg) |
| **Night** | **Day voting** |
| ![Night](docs/night.jpg) | ![Voting](docs/voting.jpg) |
| **Winners** |
| ![Winners](docs/winners.jpg) |

## Features

- **Accounts and lobby**: registration, login, a list of open rooms that refreshes by itself every 5 seconds, create / join / leave / delete a room.
- **Real-time game**: the whole screen (phase, players, actions, event log, timer) is pushed from the server over WebSocket as ready-made HTML fragments.
- **Roles**: Mafia, Doctor, Commissar and Civilians. Role counts scale with the number of players.
- **Automatic phases**: night → day discussion → day voting → night. Phases end on a server timer even if every player closes the tab.
- **Chat with channels**: public, mafia-only and dead-only, with access rules, rate limiting and history on reconnect.
- **Secrets stay secret**: a civilian never receives other players' roles, mafia chat, check results or votes. Roles of dead players are revealed, all roles are revealed when the game ends.
- **Resilient**: reconnects restore the full state, a Celery "watchdog" catches lost timers, every action is idempotent and protected against races.

## How to play

| Phase | What happens |
|---|---|
| **Lobby** | The host waits for 5–12 players and presses **Start**. Roles are dealt secretly. |
| **Night** | Mafia choose a victim together. The Doctor heals one player (not the same person two nights in a row). The Commissar checks one player and learns whether they are mafia. The night ends early when everyone has acted. |
| **Day: discussion** | The survivors discuss in the public chat. |
| **Day: voting** | Everyone votes for a player or abstains. The player with a strict majority is eliminated, a tie eliminates nobody. |

**Win conditions**: the civilians win when all mafia are gone. The mafia win when they are at least as many as everyone else.

Players who go silent cannot block the game: no action means no effect, no vote means abstaining.

## Tech stack

| Area | Tools |
|---|---|
| Backend | Python 3.12, Django 5, Django Channels (ASGI), uvicorn |
| Real-time | WebSocket, `channels-redis` channel layer |
| Background jobs | Celery + Celery Beat, Redis broker |
| Database | PostgreSQL 16 |
| Frontend | Server-rendered templates, HTMX (+ ws extension), Alpine.js, plain CSS with design tokens |
| Tooling | Docker Compose, ruff, pre-commit |
| Static files | WhiteNoise |

HTMX, its WebSocket extension and Alpine.js are vendored in `static/vendor/`, so the game does not depend on a third-party CDN.

## Architecture

```text
Browser ── HTTP ───────► Django views (lobby, accounts, room page)
   │
   └─ WebSocket ───────► GameConsumer ──► services (state machine) ──► PostgreSQL
                              ▲                    │
                              │                    ├─► on_commit: notify via Redis channel layer
                       Redis channel layer         └─► on_commit: schedule Celery timer (eta)
                                      ▲
Celery worker ── advance_phase_task ──┘      Celery beat ── watchdog every 10 s
```

Key ideas:

- **`rules.py`** holds pure functions (role counts, night and vote resolution, winner check, chat access). No Django imports, so they are covered by fast unit tests.
- **`services.py`** is the only place that changes game state. Every function runs in one transaction and locks the game row first (`select_for_update`).
- **`selectors.py`** is the only place that decides what a given player is allowed to see.
- **`phase_version`** makes timers idempotent: a stale or duplicated timer sees a different version and does nothing.
- **Notifications** go through `transaction.on_commit` and carry only ids and event types, never secrets. Each consumer reads the data it is allowed to see.

## Project structure

```text
config/            settings, ASGI, Celery app, URLs
apps/
  accounts/        custom User, registration and login
  lobby/           room list, create room
  game/
    enums.py       phases, roles, teams, chat channels
    models.py      Game, Player, NightAction, Vote, ChatMessage, GameEvent
    rules.py       pure game logic
    services.py    state machine
    selectors.py   per-player view of the game
    consumers.py   WebSocket consumer
    realtime.py    channel groups and notifications
    tasks.py       Celery tasks (phase timer, watchdog, cleanup), timer scheduling     
templates/         base, lobby, accounts, game and HTMX partials
static/            css/ and vendor/ (htmx, ws extension, alpine)
```

## Run locally

Requirements: Docker Desktop. `make` is optional.

```bash
git clone https://github.com/alexandrasapula/mafia.git
cd mafia
copy .env.example .env
```

Fill in `.env` (see the table below), then:

```bash
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser   # optional, for /admin/
```

Open <http://localhost:8000>. To play alone, register several accounts in different browsers (or incognito windows).

### Environment variables

| Variable | Example | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | long random string | Django secret key (required) |
| `DJANGO_DEBUG` | `True` | debug mode, `False` in production |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | allowed hosts, also used for WebSocket origin checks |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `mafia` | database credentials |
| `POSTGRES_HOST`, `POSTGRES_PORT` | `db`, `5432` | database address inside Docker |
| `REDIS_BROKER_URL` | `redis://redis:6379/0` | Celery broker |
| `REDIS_CHANNEL_URL` | `redis://redis:6379/1` | Channels layer |
| `REDIS_CACHE_URL` | `redis://redis:6379/2` | cache (chat rate limit) |
| `DATABASE_URL` | `postgres://...` | optional, replaces the `POSTGRES_*` variables (used on Render) |

Generate a secret key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Services started by Compose: `db`, `redis`, `web` (uvicorn), `worker` (Celery) and `beat` (Celery Beat).

## Deploy to Render (free tier)

The repository contains a `render.yaml` Blueprint: **New → Blueprint** in the Render dashboard, pick the repo, and apply.
It creates a web service, PostgreSQL and Key Value. Celery worker and beat run inside the web service, because Render has no free worker type.

Free tier limitations to be aware of:

- the service spins down after 15 minutes without traffic and needs up to a minute to wake up; timers are paused while it sleeps and the watchdog catches up afterwards;
- the free PostgreSQL database expires 30 days after creation;
- free Key Value keeps data in memory only and loses it on restart;
- only one free Postgres and one free Key Value are allowed per workspace.

## Security notes

- Identity is always taken from the session, never from client data.
- WebSocket origins are checked with `AllowedHostsOriginValidator`; incoming frames are size-limited.
- Business errors are typed exceptions with non-revealing messages (for example, an invalid target never explains why).
- User text is auto-escaped by Django templates; `|safe` is never used on names or chat.
- Chat is rate limited (5 messages per 10 seconds).
- In production the session and CSRF cookies are secure-only and the proxy SSL header is trusted.
