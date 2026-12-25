# CycleSwap — Multi-Person Exchange Platform

A backend project built with **Python, FastAPI, MySQL, and pytest** (with a small HTML/CSS/JS frontend) that matches people who want to trade items even when a direct 2-way swap isn't possible.

## Screenshots

### Directed Trade Graph & Matched Cycles
![CycleSwap Dashboard](docs/screenshots/dashboard.png)

### Swagger API Docs (JWT Protected Routes)
![CycleSwap API Docs](docs/screenshots/api-docs.png)

## What Problem It Solves

Suppose:
- Alice has a **Guitar** and wants Bob's **Camera**.
- Bob has the **Camera** and wants Carol's **Bike**.
- Carol has the **Bike** and wants Alice's **Guitar**.

A normal swap app finds zero matches because no two people want each other's item. Here, offers are modeled as a **directed graph** (`offered_item -> wanted_item`), and a DFS search detects closed cycles (2-way, 3-way, and optionally up to 5-way):

```text
Alice (Guitar) -> Bob (Camera) -> Carol (Bike) -> Alice (Guitar)
```

Note on item transfer: when the cycle completes, Alice's Guitar goes to **Carol** (the person who asked for it), Bob's Camera goes to **Alice**, and Carol's Bike goes to **Bob**.

## What I Focused On

- **JWT Authentication (`app/auth.py`, `app/routers/auth.py`):**
  - Passwords are salted and hashed using `PBKDF2-SHA256` (`hmac.compare_digest` for verification) and never returned by any endpoint.
  - All write actions (`POST /api/items`, `/api/offers`, `/api/offers/{id}/cancel`, `/api/exchanges`, `/confirm`, `/cancel`) require `Authorization: Bearer <token>`. The server reads the acting user from the signed JWT instead of trusting a user ID from the request body.
  - Demo accounts (`alice`, `bob`, `carol`, `david`, `eve`, `frank`) use password `password123` for quick testing.
- **Cycle detection (`app/graph.py`):** Bounded DFS starting from each node in sorted order so rotated duplicates (`A-B-C`, `B-C-A`, `C-A-B`) are only returned once. Every item and user in a cycle must be distinct.
- **Handling simultaneous requests (`app/services/exchange_service.py`):**
  - Offers and items are locked in sorted ID order to avoid deadlocks (`SELECT ... FOR UPDATE` on MySQL InnoDB, `BEGIN IMMEDIATE` + WAL on SQLite).
  - Status updates check both the previous `status` and `version` (`WHERE status = ? AND version = ?`). If another request modifies the row first, the transaction rolls back and returns `409 Conflict`.
- **Cancellations & cleanup:**
  - Cancelling an `OPEN` offer removes it from the graph right away.
  - Cancelling a `PENDING` exchange unlocks everyone's items and restores other users' offers back to `OPEN` (or passes `withdraw_offer: true` to also cancel your own offer).
  - When an exchange completes, any competing `OPEN` offers involving the traded items are automatically cancelled and logged in `exchange_events`.
  - Pending exchanges have an expiry time (`expires_at`, default 30 min via `EXCHANGE_TTL_MINUTES`). Stale unconfirmed locks are released via `POST /api/exchanges/expire` (or lazily if someone tries to confirm after expiry).
- **Tests (`tests/`):** Unit tests for the graph logic, API lifecycle tests, cancellation edge cases, and multi-threaded race tests using `threading.Barrier`.

## Folder Structure

```text
multi-person-exchange-platform/
├── app/
│   ├── main.py              # FastAPI app and static frontend mount
│   ├── config.py            # Settings from env / .env
│   ├── database.py          # SQLAlchemy engine (MySQL & SQLite)
│   ├── models.py            # Database tables
│   ├── schemas.py           # Pydantic models
│   ├── graph.py             # Directed graph and DFS cycle finder
│   ├── seed.py              # Demo data loader
│   ├── services/
│   │   └── exchange_service.py
│   ├── routers/             # users, items, offers, graph, exchanges
│   └── static/              # Simple HTML/CSS/JS UI with SVG graph
├── sql/
│   ├── schema.sql           # MySQL 8.0 tables and constraints
│   └── seed.sql             # Sample data for MySQL
├── tests/                   # pytest suite (graph, API, cancel, concurrency)
├── postman/                 # Postman collection
├── .github/workflows/ci.yml # Runs pytest on SQLite and MySQL 8.0
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## How to Run

### Local (SQLite, no extra setup)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

(On Linux/macOS use `.venv/bin/python -m uvicorn app.main:app --reload`.)

Open:
- Web UI: http://127.0.0.1:8000/
- Swagger docs: http://127.0.0.1:8000/docs

### With Docker + MySQL 8.0

```bash
docker compose up --build
```

MySQL starts on port `3306` using `sql/schema.sql` and `sql/seed.sql`, and FastAPI connects to it on port `8000`.

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest --cov=app --cov-report=term-missing
```

To run the same tests against MySQL 8.0:

```powershell
$env:TEST_DATABASE_URL="mysql+pymysql://exchange_user:exchange_pass@127.0.0.1:3306/exchange_db"
.\.venv\Scripts\python.exe -m pytest -v
```

## Main API Endpoints

| Method | Endpoint | What it does |
|--------|----------|--------------|
| `GET` | `/api/health` | Check API and DB connection |
| `POST` | `/api/auth/register` | Create account (returns JWT) |
| `POST` | `/api/auth/login` | Log in with username/password (returns JWT) |
| `GET` | `/api/auth/me` | Return current user (Bearer token required) |
| `GET` | `/api/users` | List users (never exposes password hash) |
| `POST` / `GET` | `/api/items` | Add item (auth) or list items |
| `POST` / `GET` | `/api/offers` | Create offer (auth) or list offers |
| `POST` | `/api/offers/{id}/cancel` | Cancel your open offer (auth) |
| `GET` | `/api/graph?max_cycle_length=3` | Nodes, edges, cycles, and counts |
| `GET` | `/api/cycles?min_cycle_length=2&max_cycle_length=3` | List matched cycles |
| `POST` | `/api/exchanges` | Lock a cycle as a pending exchange (`201` or `409`, auth) |
| `POST` | `/api/exchanges/{id}/confirm` | Confirm participation (swaps ownership once all confirm, auth) |
| `POST` | `/api/exchanges/{id}/cancel` | Cancel pending exchange and unlock items (auth) |
| `POST` | `/api/exchanges/expire` | Expire stale pending exchanges and release locked items |
| `GET` | `/api/exchanges` | List exchanges with history |

You can also import [postman/Multi-Person-Exchange-Platform.postman_collection.json](postman/Multi-Person-Exchange-Platform.postman_collection.json) into Postman.

## Notes / Things Left for Later

- Set a strong `JWT_SECRET_KEY` environment variable and disable `ALLOW_DEMO_RESET` before deploying anywhere public.
- Schedule `POST /api/exchanges/expire` automatically with cron/Celery instead of triggering it manually.
- Switch from `create_all` to Alembic migrations.
- Disable `ALLOW_DEMO_RESET` before deploying anywhere public.
