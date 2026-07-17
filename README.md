# Lavello — Self-Hosted Kanban with Built-In Analytics

**Own your team's data. Track your project the way *you* want.**

Lavello is a Trello-style task board you run on your own server — so every card,
every move, and every hour of work stays in *your* database, never a third
party's. On top of that data, Lavello turns your team's day-to-day activity into
the dashboards that actually matter to you: cycle time, throughput, bottlenecks,
workload, and overdue work — updated live as the board moves.

> Stop renting your workflow data. Collect it yourself, and watch your project's
> progress through dashboards you control.

## Why Lavello

- **Your data, your server.** Self-hosted on MySQL. Nothing leaves your
  infrastructure.
- **A board your team already knows.** Drag-and-drop Kanban in the browser —
  create, assign, prioritize, and move cards just like Trello.
- **Analytics that come for free.** Every action is recorded with full history,
  so the metrics are always there when you need them — no extra tracking tools.
- **Meet your team where they are.** A Telegram bot pings assignees the moment a
  card lands on them, and drops a live stats image into your channel on demand.

## What you get

- **Web panel** (FastAPI + SortableJS + Chart.js) — the main workspace: a
  drag-and-drop Kanban board plus a live analytics dashboard.
- **Telegram bot** (aiogram) — two focused jobs: (1) notify a user (and the
  channel) the instant a card is **assigned** to them; (2) send the current
  stats as a **PNG image** to your channel via the `/dashboard` command.
- **MySQL** — the single source of truth; every change is stored with history.
  (You can switch to SQLite for a quick local trial — no MySQL required.)

## Architecture

```
Browser (Kanban UI + charts) ─► FastAPI (CRUD + stats API) ─┬─► MySQL
                                     │                        │
                          on card assignment                  │
                                     └─► notifier ─► Telegram API (DM + channel)

Telegram bot ──/dashboard──► matplotlib PNG ─► channel image
```

Key files:
| File | Role |
|------|------|
| `src/db/models.py` | Data model (★ the foundation of the analytics) |
| `src/web/templates/app.html` | Kanban board (drag-and-drop UI) |
| `src/web/api.py` | REST API (board/card CRUD + assignment) |
| `src/web/main.py` | FastAPI app + dashboard page |
| `src/services/stats_service.py` | Analytics computations |
| `src/services/notifier.py` | Sends notifications to Telegram |
| `src/services/chart_render.py` | Renders the dashboard as a PNG image |
| `src/bot/main.py` | Telegram bot (/start, /dashboard) |

## Requirements

- **Python 3.11+**
- **A Telegram bot token** — from [@BotFather](https://t.me/BotFather)
- **MySQL 8+** (for production) — or SQLite for a quick local trial (nothing to install)

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/kinleee/lavello.git
cd lavello
```

### 2. Virtual environment and dependencies

```bash
python -m venv .venv

# Windows:
.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Configuration (.env)

```bash
cp .env.example .env      # then edit the file
```

Fields you need to fill in:

| Variable | Description |
|----------|-------------|
| `BOT_TOKEN` | Token from @BotFather (required) |
| `SECRET_KEY` | Session signing key — **must be changed to a long random string in production** |
| `DB_*` | MySQL connection details |
| `NOTIFY_CHAT_ID` | Channel ID for notifications/dashboards (e.g. `-1001234567890`) |
| `BOT_USERNAME` | Bot username for the login-page hint (without @) |
| `ADMIN_TELEGRAM_IDS` | Telegram IDs of the initial admin(s), comma-separated |

Generate a random `SECRET_KEY`:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 4. Database

**Option A — MySQL (production):**
```sql
CREATE DATABASE lavello CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'lavello'@'%' IDENTIFIED BY 'change_me';
GRANT ALL PRIVILEGES ON lavello.* TO 'lavello'@'%';
FLUSH PRIVILEGES;
```
Make sure `DB_USER`, `DB_PASSWORD`, and `DB_NAME` in `.env` match.

**Option B — SQLite (local trial, no MySQL):**
Add this line to `.env`:
```
DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./lavello_local.db
```

Tables are created automatically on first run — no separate migration step.

### 5. Run

**Web panel** (the main workspace):
```bash
uvicorn src.web.main:app --host 0.0.0.0 --port 8000
```
Open in your browser: http://localhost:8000

**Telegram bot** (in a separate terminal — for notifications and `/dashboard`):
```bash
python -m src.bot.main
```

## First login and notifications

1. Each user must send **/start** to the bot once (to register their telegram_id).
2. To let the first admin in, add their telegram_id to `ADMIN_TELEGRAM_IDS` in `.env`.
3. For channel notifications, set `NOTIFY_CHAT_ID` in `.env` and add the bot as an
   **admin** to that channel.
4. In the web UI, pick who you're acting as from the "Actor (you)" selector — the
   analytics are attributed accordingly.

## Metrics you get

| Metric | What it shows |
|--------|---------------|
| **Cycle time** | Average time from card creation to completion |
| **Throughput** | Number of cards completed per day (flow) |
| **Bottleneck** | Average time cards spend in each column |
| **Workload** | Number of open tasks per assignee (load balance) |
| **Overdue** | Past-deadline, uncompleted cards |

To add a new metric, write a function in `stats_service.py` and wire it into the web API.

## License

See [LICENSE](LICENSE) (if not included, contact the repository owner).
