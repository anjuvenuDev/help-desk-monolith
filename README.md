# Help Desk Ticketing System

Full-stack help desk prototype with a FastAPI backend and browser-based operations console.

## Features

- Roles: customer, agent, supervisor
- API-backed ticket creation, tracking, assignment, comments, and audit history
- Enforced status flow: open, in progress, resolved, closed
- Role-specific behavior on the same ticket record
- Priority levels with SLA countdown, risk, and breach indicators
- JSON persistence in `data/helpdesk_state.json`
- Export and reset endpoints

## Run Locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8080
```

Open:

```text
http://127.0.0.1:8080
```

## API

- `GET /api/health`
- `GET /api/state`
- `POST /api/role`
- `POST /api/reset`
- `GET /api/export`
- `POST /api/tickets`
- `PATCH /api/tickets/{ticket_id}/status`
- `PATCH /api/tickets/{ticket_id}/assignment`
- `POST /api/tickets/{ticket_id}/comments`
- `DELETE /api/tickets/{ticket_id}`

## Run With Docker

```bash
docker build -t help-desk-ticketing-system .
docker run --rm -p 8080:8080 help-desk-ticketing-system
```
