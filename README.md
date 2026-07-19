# ResolveDesk

ResolveDesk is a FastAPI help desk monolith for support ticket intake, assignment, SLA tracking, comments, audit history, authentication, and role-based access control.

The app ships as one Python service that serves both the REST API and the browser UI. SQLite is the default database, so it runs locally without a separate database server.

## What Is Included

- Database-backed users, tickets, comments, sessions, and audit history
- Password login with HttpOnly session cookies
- RBAC for `customer`, `agent`, `supervisor`, and `admin`
- Ticket CRUD, assignment, status transitions, comments, and SLA indicators
- Admin user CRUD with account disabling
- Dashboard metrics, workload, SLA risk, and recent activity
- Static HTML/CSS/JS UI served by FastAPI
- Pytest API coverage and an external HTTP lifecycle script

## Demo Accounts

The database seeds these accounts on first startup:

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@resolvedesk.test` | `Admin123!` |
| Supervisor | `supervisor@resolvedesk.test` | `Supervisor123!` |
| Agent | `agent@resolvedesk.test` | `Agent123!` |
| Customer | `customer@resolvedesk.test` | `Customer123!` |
| Customer | `ravi.customer@resolvedesk.test` | `Customer123!` |
| Agent | `ava.agent@resolvedesk.test` | `Agent123!` |

## Run Locally

```bash
git clone https://github.com/anjuvenuDev/help-desk-monolith.git
cd help-desk-monolith
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --host 127.0.0.1 --port 8080
```

Open:

```text
http://127.0.0.1:8080
```

The default database is created at:

```text
data/resolvedesk.db
```

To use a different SQLite file:

```bash
DATABASE_URL=sqlite:///data/my-local.db uvicorn main:app --reload --host 127.0.0.1 --port 8080
```

## Run Tests

```bash
. .venv/bin/activate
python -m pytest -q
```

To run the external HTTP lifecycle test, start the app first:

```bash
uvicorn main:app --host 127.0.0.1 --port 8080
python tests/e2e_http.py
```

If the app is running elsewhere:

```bash
RESOLVEDESK_BASE_URL=http://127.0.0.1:8090 python tests/e2e_http.py
```

## Docker

```bash
docker build -t resolvedesk .
docker run --rm -p 8080:8080 -v "$PWD/data:/app/data" resolvedesk
```

Open `http://127.0.0.1:8080`.

## App Structure

```text
.
├── main.py              # FastAPI app, SQLite schema, auth, RBAC, CRUD APIs
├── index.html           # Browser shell and login screen
├── app.js               # UI state, API calls, ticket/user workflows
├── styles.css           # ResolveDesk responsive console styling
├── tests/
│   ├── test_api.py      # ASGI API tests for auth, RBAC, CRUD
│   └── e2e_http.py      # External HTTP lifecycle test
├── data/                # Runtime SQLite database location
├── Dockerfile           # Container runtime
├── requirements.txt     # Python dependencies
└── .env.example         # Local environment template
```

## API Summary

Auth:

- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/me`

Tickets:

- `GET /api/tickets`
- `POST /api/tickets`
- `GET /api/tickets/{id}`
- `PATCH /api/tickets/{id}`
- `DELETE /api/tickets/{id}`
- `PATCH /api/tickets/{id}/status`
- `PATCH /api/tickets/{id}/assignment`

Comments:

- `POST /api/tickets/{id}/comments`
- `DELETE /api/tickets/{id}/comments/{comment_id}`

Users:

- `GET /api/users`
- `POST /api/users`
- `PATCH /api/users/{id}`
- `DELETE /api/users/{id}`

System:

- `GET /api/health`
- `GET /api/dashboard`
- `POST /api/admin/seed-reset`

## RBAC Scope

- Customers can create tickets, view their own tickets, edit open tickets they own, comment on active owned tickets, and close resolved owned tickets.
- Agents can view unassigned tickets and tickets assigned to them, claim unassigned open tickets, move assigned tickets through work states, and comment.
- Supervisors can view all tickets, assign or reassign active tickets, manage status transitions, delete tickets, delete comments, and view users.
- Admins can do everything supervisors can do and can create, update, disable, and delete users.

## Database Reset

From the UI, sign in as admin and use **Reset Demo Data** on the Users screen.

From Python:

```bash
python - <<'PY'
import main
main.reset_database()
PY
```

## Pull Latest Changes

```bash
git remote -v
git pull origin main
pip install -r requirements.txt
python -m pytest -q
```
