from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB = DATA_DIR / "resolvedesk.db"
SESSION_COOKIE = "resolvedesk_session"
SESSION_HOURS = 12

def load_env_file() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()

Role = Literal["customer", "agent", "supervisor", "admin"]
Status = Literal["open", "in progress", "resolved", "closed"]
Priority = Literal["low", "medium", "high", "urgent"]
Category = Literal["Account", "Billing", "Hardware", "Software", "Network", "Access", "Other"]

PRIORITY_HOURS = {"low": 72, "medium": 48, "high": 24, "urgent": 8}
STATUSES = ["open", "in progress", "resolved", "closed"]
ROLES = ["customer", "agent", "supervisor", "admin"]

TRANSITIONS: dict[str, dict[str, list[str]]] = {
    "customer": {"resolved": ["closed"]},
    "agent": {"open": ["in progress"], "in progress": ["resolved"], "resolved": ["closed"]},
    "supervisor": {
        "open": ["in progress", "closed"],
        "in progress": ["resolved", "closed"],
        "resolved": ["in progress", "closed"],
        "closed": ["open"],
    },
    "admin": {
        "open": ["in progress", "closed"],
        "in progress": ["resolved", "closed"],
        "resolved": ["in progress", "closed"],
        "closed": ["open"],
    },
}


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return normalize_email(value)


class TicketCreate(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    category: Category
    priority: Priority
    description: str = Field(min_length=1, max_length=2000)
    customerId: int | None = None
    assignedToId: int | None = None


class TicketUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=140)
    category: Category | None = None
    priority: Priority | None = None
    description: str | None = Field(default=None, min_length=1, max_length=2000)


class StatusUpdate(BaseModel):
    status: Status


class AssignmentUpdate(BaseModel):
    assignedToId: int | None = None


class CommentCreate(BaseModel):
    message: str = Field(min_length=1, max_length=1200)


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    role: Role
    password: str = Field(min_length=8, max_length=200)
    isActive: bool = True

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return normalize_email(value)


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    role: Role | None = None
    password: str | None = Field(default=None, min_length=8, max_length=200)
    isActive: bool | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        return normalize_email(value) if value is not None else None


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="ResolveDesk", version="1.0.0", lifespan=lifespan)


async def current_user(session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> sqlite3.Row:
    if not session_token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    with connect() as db:
        row = db.execute(
            """
            SELECT users.*
            FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token = ? AND sessions.expires_at > ? AND users.is_active = 1
            """,
            (session_token, now()),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    return row


async def require_admin(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "service": "resolvedesk", "database": str(database_path())}


@app.post("/api/auth/login")
async def login(payload: LoginRequest, response: Response) -> dict:
    user = get_user_by_email(payload.email)
    if not user or not user["is_active"] or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_session(user["id"])
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=SESSION_HOURS * 60 * 60,
    )
    return {"user": public_user(user)}


@app.post("/api/auth/logout")
async def logout(response: Response, session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE)) -> dict:
    if session_token:
        with connect() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (session_token,))
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/api/me")
async def me(user: sqlite3.Row = Depends(current_user)) -> dict:
    return {"user": public_user(user)}


@app.get("/api/dashboard")
async def dashboard(user: sqlite3.Row = Depends(current_user)) -> dict:
    tickets = visible_tickets(user)
    active = [ticket for ticket in tickets if ticket["status"] != "closed"]
    breached = [ticket for ticket in active if sla_state(ticket)["state"] == "breached"]
    unassigned = [ticket for ticket in active if ticket["assignedTo"] is None]
    agents = list_users_by_roles(["agent", "supervisor", "admin"])
    workload = [
        {
            "agent": public_user(agent),
            "active": sum(1 for ticket in active if ticket["assignedTo"] and ticket["assignedTo"]["id"] == agent["id"]),
        }
        for agent in agents
    ]
    return {
        "metrics": {
            "active": len(active),
            "breached": len(breached),
            "unassigned": len(unassigned),
            "total": len(tickets),
        },
        "slaRisk": sorted(active, key=ticket_risk_key, reverse=True)[:6],
        "workload": workload,
        "activity": recent_activity(user),
    }


@app.get("/api/tickets")
async def list_tickets(
    user: sqlite3.Row = Depends(current_user),
    search: str = "",
    status: str = "all",
    priority: str = "all",
) -> dict:
    tickets = visible_tickets(user)
    query = search.strip().lower()
    filtered = []
    for ticket in tickets:
        if status != "all" and ticket["status"] != status:
            continue
        if priority != "all" and ticket["priority"] != priority:
            continue
        haystack = " ".join(
            [
                ticket["ticketNumber"],
                ticket["title"],
                ticket["category"],
                ticket["customer"]["name"],
                ticket["assignedTo"]["name"] if ticket["assignedTo"] else "",
            ]
        ).lower()
        if query and query not in haystack:
            continue
        filtered.append(ticket)
    return {"tickets": sorted(filtered, key=ticket_risk_key, reverse=True), "meta": platform_meta(user)}


@app.post("/api/tickets", status_code=201)
async def create_ticket(payload: TicketCreate, user: sqlite3.Row = Depends(current_user)) -> dict:
    if user["role"] == "customer":
        customer_id = user["id"]
        assigned_to_id = None
    else:
        customer_id = payload.customerId
        assigned_to_id = payload.assignedToId
        if customer_id is None:
            raise HTTPException(status_code=400, detail="A customer is required.")
        require_user_role(customer_id, ["customer"])
        if assigned_to_id is not None:
            require_user_role(assigned_to_id, ["agent", "supervisor", "admin"])

    now_value = now()
    with connect() as db:
        ticket_number = next_ticket_number(db)
        cursor = db.execute(
            """
            INSERT INTO tickets
                (ticket_number, title, category, priority, status, customer_id, assigned_to_id, description, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)
            """,
            (
                ticket_number,
                payload.title.strip(),
                payload.category,
                payload.priority,
                customer_id,
                assigned_to_id,
                payload.description.strip(),
                now_value,
                now_value,
            ),
        )
        ticket_id = cursor.lastrowid
        add_history(db, ticket_id, user["id"], f"Created {payload.priority} priority ticket")
        if assigned_to_id:
            assignee = get_user_by_id(assigned_to_id, db)
            add_history(db, ticket_id, user["id"], f"Assigned ticket to {assignee['name']}")
    return {"ticket": get_ticket_for_user(ticket_id, user), "meta": platform_meta(user)}


@app.get("/api/tickets/{ticket_id}")
async def ticket_detail(ticket_id: int, user: sqlite3.Row = Depends(current_user)) -> dict:
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.patch("/api/tickets/{ticket_id}")
async def update_ticket(ticket_id: int, payload: TicketUpdate, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    if not can_edit_ticket(ticket, user):
        raise HTTPException(status_code=403, detail="You cannot edit this ticket.")

    fields = []
    values = []
    changes = []
    for api_name, column in [("title", "title"), ("category", "category"), ("priority", "priority"), ("description", "description")]:
        value = getattr(payload, api_name)
        if value is None:
            continue
        clean_value = value.strip() if isinstance(value, str) else value
        if clean_value != ticket[column]:
            fields.append(f"{column} = ?")
            values.append(clean_value)
            changes.append(api_name)

    if not fields:
        return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}

    values.extend([now(), ticket_id])
    with connect() as db:
        db.execute(f"UPDATE tickets SET {', '.join(fields)}, updated_at = ? WHERE id = ?", values)
        add_history(db, ticket_id, user["id"], f"Updated ticket fields: {', '.join(changes)}")
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.delete("/api/tickets/{ticket_id}")
async def delete_ticket(ticket_id: int, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    if user["role"] not in {"supervisor", "admin"}:
        raise HTTPException(status_code=403, detail="Only supervisors and admins can delete tickets.")
    with connect() as db:
        add_history(db, ticket_id, user["id"], f"Deleted ticket {ticket['ticket_number']}")
        db.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
    return {"ok": True}


@app.patch("/api/tickets/{ticket_id}/status")
async def update_status(ticket_id: int, payload: StatusUpdate, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    allowed = allowed_transitions(ticket, user)
    if payload.status not in allowed:
        raise HTTPException(status_code=403, detail="This status transition is not allowed.")

    assigned_to_id = ticket["assigned_to_id"]
    history_entries = []
    if user["role"] == "agent" and payload.status == "in progress" and assigned_to_id is None:
        assigned_to_id = user["id"]
        history_entries.append(f"Assigned ticket to {user['name']}")

    now_value = now()
    closed_at = now_value if payload.status == "closed" else None
    with connect() as db:
        db.execute(
            "UPDATE tickets SET status = ?, assigned_to_id = ?, updated_at = ?, closed_at = ? WHERE id = ?",
            (payload.status, assigned_to_id, now_value, closed_at, ticket_id),
        )
        for entry in history_entries:
            add_history(db, ticket_id, user["id"], entry)
        add_history(db, ticket_id, user["id"], f"Moved status from {ticket['status']} to {payload.status}")
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.patch("/api/tickets/{ticket_id}/assignment")
async def update_assignment(ticket_id: int, payload: AssignmentUpdate, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    if not can_assign_ticket(ticket, user):
        raise HTTPException(status_code=403, detail="You cannot assign this ticket.")
    if payload.assignedToId is not None:
        require_user_role(payload.assignedToId, ["agent", "supervisor", "admin"])
    if user["role"] == "agent" and payload.assignedToId not in {None, user["id"]}:
        raise HTTPException(status_code=403, detail="Agents can only assign tickets to themselves.")

    with connect() as db:
        db.execute("UPDATE tickets SET assigned_to_id = ?, updated_at = ? WHERE id = ?", (payload.assignedToId, now(), ticket_id))
        if payload.assignedToId:
            assignee = get_user_by_id(payload.assignedToId, db)
            add_history(db, ticket_id, user["id"], f"Assigned ticket to {assignee['name']}")
        else:
            add_history(db, ticket_id, user["id"], "Removed assignment")
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.post("/api/tickets/{ticket_id}/comments", status_code=201)
async def create_comment(ticket_id: int, payload: CommentCreate, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    if not can_comment(ticket, user):
        raise HTTPException(status_code=403, detail="You cannot comment on this ticket.")
    with connect() as db:
        db.execute(
            "INSERT INTO comments (ticket_id, author_id, message, created_at, is_deleted) VALUES (?, ?, ?, ?, 0)",
            (ticket_id, user["id"], payload.message.strip(), now()),
        )
        db.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now(), ticket_id))
        add_history(db, ticket_id, user["id"], "Added a comment")
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.delete("/api/tickets/{ticket_id}/comments/{comment_id}")
async def delete_comment(ticket_id: int, comment_id: int, user: sqlite3.Row = Depends(current_user)) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    if user["role"] not in {"supervisor", "admin"}:
        raise HTTPException(status_code=403, detail="Only supervisors and admins can delete comments.")
    with connect() as db:
        result = db.execute(
            "UPDATE comments SET is_deleted = 1, message = '[deleted]' WHERE id = ? AND ticket_id = ?",
            (comment_id, ticket_id),
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Comment not found.")
        add_history(db, ticket_id, user["id"], "Deleted a comment")
    return {"ticket": get_ticket_for_user(ticket_id, user, include_detail=True), "meta": platform_meta(user)}


@app.get("/api/users")
async def list_users(user: sqlite3.Row = Depends(current_user)) -> dict:
    if user["role"] not in {"supervisor", "admin"}:
        raise HTTPException(status_code=403, detail="You cannot view users.")
    users = [public_user(row) for row in list_users_by_roles(ROLES)]
    return {"users": users, "meta": platform_meta(user)}


@app.post("/api/users", status_code=201)
async def create_user(payload: UserCreate, user: sqlite3.Row = Depends(require_admin)) -> dict:
    if get_user_by_email(payload.email):
        raise HTTPException(status_code=409, detail="Email is already in use.")
    with connect() as db:
        cursor = db.execute(
            """
            INSERT INTO users (name, email, role, password_hash, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.email.lower(),
                payload.role,
                hash_password(payload.password),
                int(payload.isActive),
                now(),
                now(),
            ),
        )
        created = get_user_by_id(cursor.lastrowid, db)
    return {"user": public_user(created), "meta": platform_meta(user)}


@app.patch("/api/users/{user_id}")
async def update_user(user_id: int, payload: UserUpdate, user: sqlite3.Row = Depends(require_admin)) -> dict:
    target = get_user_by_id(user_id)
    fields = []
    values = []
    if payload.name is not None:
        fields.append("name = ?")
        values.append(payload.name.strip())
    if payload.email is not None:
        existing = get_user_by_email(payload.email)
        if existing and existing["id"] != user_id:
            raise HTTPException(status_code=409, detail="Email is already in use.")
        fields.append("email = ?")
        values.append(payload.email.lower())
    if payload.role is not None:
        fields.append("role = ?")
        values.append(payload.role)
    if payload.password is not None:
        fields.append("password_hash = ?")
        values.append(hash_password(payload.password))
    if payload.isActive is not None:
        if target["id"] == user["id"] and payload.isActive is False:
            raise HTTPException(status_code=400, detail="Admins cannot disable their own account.")
        fields.append("is_active = ?")
        values.append(int(payload.isActive))
    if fields:
        values.extend([now(), user_id])
        with connect() as db:
            db.execute(f"UPDATE users SET {', '.join(fields)}, updated_at = ? WHERE id = ?", values)
            target = get_user_by_id(user_id, db)
    return {"user": public_user(target), "meta": platform_meta(user)}


@app.delete("/api/users/{user_id}")
async def delete_user(user_id: int, user: sqlite3.Row = Depends(require_admin)) -> dict:
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="Admins cannot delete their own account.")
    target = get_user_by_id(user_id)
    with connect() as db:
        db.execute("UPDATE users SET is_active = 0, updated_at = ? WHERE id = ?", (now(), target["id"]))
        db.execute("DELETE FROM sessions WHERE user_id = ?", (target["id"],))
    return {"ok": True}


@app.post("/api/admin/seed-reset")
async def seed_reset(user: sqlite3.Row = Depends(require_admin)) -> dict:
    reset_database()
    fresh_user = get_user_by_email(user["email"])
    return {"ok": True, "user": public_user(fresh_user)}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")


def database_path() -> Path:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return DEFAULT_DB
    if database_url.startswith("sqlite:///"):
        raw_path = database_url.replace("sqlite:///", "", 1)
        return Path(raw_path) if raw_path.startswith("/") else BASE_DIR / raw_path
    raise RuntimeError("Only sqlite:/// DATABASE_URL values are supported by this monolith.")


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK (role IN ('customer', 'agent', 'supervisor', 'admin')),
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_number TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                customer_id INTEGER NOT NULL REFERENCES users(id),
                assigned_to_id INTEGER REFERENCES users(id),
                description TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                closed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
                author_id INTEGER NOT NULL REFERENCES users(id),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                is_deleted INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS ticket_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id INTEGER REFERENCES tickets(id) ON DELETE CASCADE,
                actor_id INTEGER REFERENCES users(id),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            """
        )
        count = db.execute("SELECT COUNT(*) AS total FROM users").fetchone()["total"]
        if count == 0:
            seed_database(db)


def reset_database() -> None:
    path = database_path()
    if path.exists():
        path.unlink()
    init_db()


def seed_database(db: sqlite3.Connection) -> None:
    now_value = now()
    users = [
        ("Maya Rao", "customer@resolvedesk.test", "customer", "Customer123!"),
        ("Noah Chen", "agent@resolvedesk.test", "agent", "Agent123!"),
        ("Priya Shah", "supervisor@resolvedesk.test", "supervisor", "Supervisor123!"),
        ("Alex Morgan", "admin@resolvedesk.test", "admin", "Admin123!"),
        ("Ravi Menon", "ravi.customer@resolvedesk.test", "customer", "Customer123!"),
        ("Ava Patel", "ava.agent@resolvedesk.test", "agent", "Agent123!"),
    ]
    ids: dict[str, int] = {}
    for name, email, role, password in users:
        cursor = db.execute(
            """
            INSERT INTO users (name, email, role, password_hash, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (name, email, role, hash_password(password), now_value, now_value),
        )
        ids[email] = cursor.lastrowid

    seed_tickets = [
        (
            "TCK-1001",
            "Cannot access payroll portal",
            "Account",
            "urgent",
            "in progress",
            ids["customer@resolvedesk.test"],
            ids["agent@resolvedesk.test"],
            "Login succeeds, but the payroll dashboard returns a permission error for every payroll period.",
            hours_ago(7.2),
        ),
        (
            "TCK-1002",
            "VPN disconnects during large file upload",
            "Network",
            "high",
            "open",
            ids["ravi.customer@resolvedesk.test"],
            None,
            "The VPN client disconnects after two or three minutes when uploading design archives larger than 500 MB.",
            hours_ago(19.5),
        ),
        (
            "TCK-1003",
            "Invoice email has wrong tax label",
            "Billing",
            "medium",
            "resolved",
            ids["ravi.customer@resolvedesk.test"],
            ids["ava.agent@resolvedesk.test"],
            "Automated invoices show an outdated tax label for enterprise customers in the southern region.",
            hours_ago(33),
        ),
        (
            "TCK-1004",
            "Laptop replacement request",
            "Hardware",
            "low",
            "closed",
            ids["customer@resolvedesk.test"],
            ids["ava.agent@resolvedesk.test"],
            "Battery health is below standard and replacement hardware has been delivered.",
            hours_ago(80),
        ),
    ]
    for row in seed_tickets:
        cursor = db.execute(
            """
            INSERT INTO tickets
                (ticket_number, title, category, priority, status, customer_id, assigned_to_id, description, created_at, updated_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*row, row[8], row[8] if row[4] == "closed" else None),
        )
        ticket_id = cursor.lastrowid
        add_history(db, ticket_id, row[5], f"Created {row[3]} priority ticket", row[8])
        if row[6]:
            add_history(db, ticket_id, row[6], "Accepted assignment", row[8])

    db.execute(
        "INSERT INTO comments (ticket_id, author_id, message, created_at, is_deleted) VALUES (1, ?, ?, ?, 0)",
        (ids["customer@resolvedesk.test"], "Payroll approval is blocked for today's run.", hours_ago(7.1)),
    )
    db.execute(
        "INSERT INTO comments (ticket_id, author_id, message, created_at, is_deleted) VALUES (1, ?, ?, ?, 0)",
        (ids["agent@resolvedesk.test"], "I found the role sync failure and am refreshing the entitlement cache.", hours_ago(0.7)),
    )


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    created = datetime.now(timezone.utc)
    expires = created + timedelta(hours=SESSION_HOURS)
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now(),))
        db.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_id, created.isoformat(), expires.isoformat()),
        )
    return token


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000).hex()
    return f"pbkdf2_sha256$200000${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        int(iterations),
    ).hex()
    return hmac.compare_digest(candidate, digest)


def get_user_by_email(email: str, db: sqlite3.Connection | None = None) -> sqlite3.Row | None:
    own = db is None
    db = db or connect()
    try:
        return db.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
    finally:
        if own:
            db.close()


def get_user_by_id(user_id: int, db: sqlite3.Connection | None = None) -> sqlite3.Row:
    own = db is None
    db = db or connect()
    try:
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        if own:
            db.close()
    if not row:
        raise HTTPException(status_code=404, detail="User not found.")
    return row


def list_users_by_roles(roles: list[str]) -> list[sqlite3.Row]:
    placeholders = ", ".join(["?"] * len(roles))
    with connect() as db:
        return db.execute(
            f"SELECT * FROM users WHERE role IN ({placeholders}) ORDER BY role, name",
            roles,
        ).fetchall()


def require_user_role(user_id: int, roles: list[str]) -> sqlite3.Row:
    user = get_user_by_id(user_id)
    if user["role"] not in roles or not user["is_active"]:
        raise HTTPException(status_code=400, detail=f"Selected user must be one of: {', '.join(roles)}.")
    return user


def get_ticket_row(ticket_id: int, db: sqlite3.Connection | None = None) -> sqlite3.Row:
    own = db is None
    db = db or connect()
    try:
        row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    finally:
        if own:
            db.close()
    if not row:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return row


def get_ticket_for_user(ticket_id: int, user: sqlite3.Row, include_detail: bool = True) -> dict:
    ticket = get_ticket_row(ticket_id)
    ensure_can_view(ticket, user)
    return serialize_ticket(ticket, include_detail=include_detail)


def visible_tickets(user: sqlite3.Row) -> list[dict]:
    with connect() as db:
        if user["role"] == "customer":
            rows = db.execute("SELECT * FROM tickets WHERE customer_id = ?", (user["id"],)).fetchall()
        elif user["role"] == "agent":
            rows = db.execute(
                "SELECT * FROM tickets WHERE assigned_to_id = ? OR assigned_to_id IS NULL",
                (user["id"],),
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM tickets").fetchall()
    return [serialize_ticket(row, include_detail=False) for row in rows]


def serialize_ticket(ticket: sqlite3.Row, include_detail: bool = True) -> dict:
    customer = public_user(get_user_by_id(ticket["customer_id"]))
    assigned = public_user(get_user_by_id(ticket["assigned_to_id"])) if ticket["assigned_to_id"] else None
    payload = {
        "id": ticket["id"],
        "ticketNumber": ticket["ticket_number"],
        "title": ticket["title"],
        "category": ticket["category"],
        "priority": ticket["priority"],
        "status": ticket["status"],
        "customer": customer,
        "assignedTo": assigned,
        "description": ticket["description"],
        "createdAt": ticket["created_at"],
        "updatedAt": ticket["updated_at"],
        "closedAt": ticket["closed_at"],
        "sla": sla_state(ticket),
    }
    if include_detail:
        with connect() as db:
            comments = db.execute(
                """
                SELECT comments.*, users.name AS author_name, users.role AS author_role, users.email AS author_email
                FROM comments
                JOIN users ON users.id = comments.author_id
                WHERE ticket_id = ?
                ORDER BY created_at ASC
                """,
                (ticket["id"],),
            ).fetchall()
            history = db.execute(
                """
                SELECT ticket_history.*, users.name AS actor_name
                FROM ticket_history
                LEFT JOIN users ON users.id = ticket_history.actor_id
                WHERE ticket_id = ?
                ORDER BY created_at ASC
                """,
                (ticket["id"],),
            ).fetchall()
        payload["comments"] = [
            {
                "id": row["id"],
                "message": row["message"],
                "createdAt": row["created_at"],
                "isDeleted": bool(row["is_deleted"]),
                "author": {
                    "id": row["author_id"],
                    "name": row["author_name"],
                    "email": row["author_email"],
                    "role": row["author_role"],
                },
            }
            for row in comments
        ]
        payload["history"] = [
            {
                "id": row["id"],
                "message": row["message"],
                "createdAt": row["created_at"],
                "actor": row["actor_name"] or "System",
            }
            for row in history
        ]
    return payload


def public_user(user: sqlite3.Row | None) -> dict | None:
    if user is None:
        return None
    return {
        "id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "isActive": bool(user["is_active"]),
        "createdAt": user["created_at"],
        "updatedAt": user["updated_at"],
    }


def platform_meta(user: sqlite3.Row) -> dict:
    if user["role"] == "customer":
        users = [user]
    elif user["role"] == "agent":
        users = list_users_by_roles(["customer", "agent", "supervisor"])
    else:
        users = list_users_by_roles(ROLES)
    return {
        "currentUser": public_user(user),
        "roles": ROLES,
        "statuses": STATUSES,
        "priorities": list(PRIORITY_HOURS.keys()),
        "categories": ["Account", "Billing", "Hardware", "Software", "Network", "Access", "Other"],
        "priorityHours": PRIORITY_HOURS,
        "transitions": TRANSITIONS,
        "users": [public_user(row) for row in users],
    }


def ensure_can_view(ticket: sqlite3.Row, user: sqlite3.Row) -> None:
    if user["role"] == "customer" and ticket["customer_id"] != user["id"]:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    if user["role"] == "agent" and ticket["assigned_to_id"] not in {None, user["id"]}:
        raise HTTPException(status_code=404, detail="Ticket not found.")


def can_edit_ticket(ticket: sqlite3.Row, user: sqlite3.Row) -> bool:
    if user["role"] in {"supervisor", "admin"}:
        return True
    if user["role"] == "customer":
        return ticket["customer_id"] == user["id"] and ticket["status"] == "open"
    return False


def can_assign_ticket(ticket: sqlite3.Row, user: sqlite3.Row) -> bool:
    if ticket["status"] == "closed":
        return False
    if user["role"] in {"supervisor", "admin"}:
        return True
    return user["role"] == "agent" and ticket["assigned_to_id"] in {None, user["id"]} and ticket["status"] == "open"


def can_comment(ticket: sqlite3.Row, user: sqlite3.Row) -> bool:
    if ticket["status"] == "closed":
        return user["role"] in {"supervisor", "admin"}
    if user["role"] == "customer":
        return ticket["customer_id"] == user["id"]
    if user["role"] == "agent":
        return ticket["assigned_to_id"] in {None, user["id"]}
    return True


def allowed_transitions(ticket: sqlite3.Row, user: sqlite3.Row) -> list[str]:
    if user["role"] == "customer" and ticket["customer_id"] != user["id"]:
        return []
    if user["role"] == "agent":
        if ticket["assigned_to_id"] not in {None, user["id"]}:
            return []
        if ticket["status"] == "open" and ticket["assigned_to_id"] is None:
            return ["in progress"]
    return TRANSITIONS.get(user["role"], {}).get(ticket["status"], [])


def next_ticket_number(db: sqlite3.Connection) -> str:
    row = db.execute("SELECT ticket_number FROM tickets ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return "TCK-1001"
    try:
        value = int(row["ticket_number"].replace("TCK-", ""))
    except ValueError:
        value = 1000
    return f"TCK-{value + 1}"


def add_history(
    db: sqlite3.Connection,
    ticket_id: int,
    actor_id: int | None,
    message: str,
    created_at: str | None = None,
) -> None:
    db.execute(
        "INSERT INTO ticket_history (ticket_id, actor_id, message, created_at) VALUES (?, ?, ?, ?)",
        (ticket_id, actor_id, message, created_at or now()),
    )


def recent_activity(user: sqlite3.Row) -> list[dict]:
    tickets = visible_tickets(user)
    ticket_ids = [ticket["id"] for ticket in tickets]
    if not ticket_ids:
        return []
    placeholders = ", ".join(["?"] * len(ticket_ids))
    with connect() as db:
        rows = db.execute(
            f"""
            SELECT ticket_history.*, tickets.ticket_number, tickets.title, users.name AS actor_name
            FROM ticket_history
            JOIN tickets ON tickets.id = ticket_history.ticket_id
            LEFT JOIN users ON users.id = ticket_history.actor_id
            WHERE ticket_id IN ({placeholders})
            ORDER BY ticket_history.created_at DESC
            LIMIT 10
            """,
            ticket_ids,
        ).fetchall()
    return [
        {
            "id": row["id"],
            "ticketId": row["ticket_id"],
            "ticketNumber": row["ticket_number"],
            "ticketTitle": row["title"],
            "message": row["message"],
            "actor": row["actor_name"] or "System",
            "createdAt": row["created_at"],
        }
        for row in rows
    ]


def ticket_risk_key(ticket: dict) -> tuple[int, int, str]:
    sla_weight = {"breached": 4, "risk": 3, "healthy": 2, "closed": 0}
    priority_weight = {"urgent": 4, "high": 3, "medium": 2, "low": 1}
    return (sla_weight[ticket["sla"]["state"]], priority_weight[ticket["priority"]], ticket["updatedAt"])


def sla_state(ticket: sqlite3.Row | dict) -> dict:
    status = ticket["status"]
    if status == "closed":
        return {"state": "closed", "text": "SLA stopped", "dueAt": None}
    due_at = datetime.fromisoformat(ticket["created_at"] if isinstance(ticket, sqlite3.Row) else ticket["createdAt"]) + timedelta(
        hours=PRIORITY_HOURS[ticket["priority"]]
    )
    remaining_hours = (due_at - datetime.now(timezone.utc)).total_seconds() / 3600
    if remaining_hours <= 0:
        return {"state": "breached", "text": f"{abs(remaining_hours):.1f}h overdue", "dueAt": due_at.isoformat()}
    if remaining_hours <= max(2, PRIORITY_HOURS[ticket["priority"]] * 0.25):
        return {"state": "risk", "text": f"{remaining_hours:.1f}h left", "dueAt": due_at.isoformat()}
    return {"state": "healthy", "text": f"{remaining_hours:.1f}h left", "dueAt": due_at.isoformat()}


def hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise ValueError("Enter a valid email address.")
    return email
