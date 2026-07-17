from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATE_FILE = DATA_DIR / "helpdesk_state.json"

Role = Literal["customer", "agent", "supervisor"]
Status = Literal["open", "in progress", "resolved", "closed"]
Priority = Literal["low", "medium", "high", "urgent"]

USERS = {
    "customer": {
        "name": "Maya Rao",
        "summary": "Create requests, follow progress, add context, and close resolved work.",
    },
    "agent": {
        "name": "Noah Chen",
        "summary": "Pick up tickets, progress work, resolve issues, and maintain customer updates.",
    },
    "supervisor": {
        "name": "Priya Shah",
        "summary": "Assign ownership, override queues, reopen work, and govern service quality.",
    },
}

AGENTS = ["Noah Chen", "Ava Patel", "Liam Brooks", "Sofia Gomez"]
STATUSES = ["open", "in progress", "resolved", "closed"]
PRIORITY_HOURS = {"low": 72, "medium": 48, "high": 24, "urgent": 8}

TRANSITIONS = {
    "customer": {"resolved": ["closed"]},
    "agent": {"open": ["in progress"], "in progress": ["resolved"], "resolved": ["closed"]},
    "supervisor": {
        "open": ["in progress", "closed"],
        "in progress": ["resolved", "closed"],
        "resolved": ["closed", "in progress"],
        "closed": ["open"],
    },
}


class RoleRequest(BaseModel):
    role: Role


class TicketCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    customer: str = Field(min_length=1, max_length=80)
    category: Literal["Account", "Billing", "Hardware", "Software", "Network"]
    priority: Priority
    description: str = Field(min_length=1, max_length=1200)
    role: Role = "customer"


class StatusUpdate(BaseModel):
    role: Role
    status: Status


class AssignmentUpdate(BaseModel):
    role: Role
    assignedTo: str = ""


class CommentCreate(BaseModel):
    role: Role
    message: str = Field(min_length=1, max_length=1000)


class DeleteRequest(BaseModel):
    role: Role


class StateImport(BaseModel):
    role: Role = "supervisor"
    state: dict


app = FastAPI(title="Help Desk Ticketing System", version="2.0.0")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "help-desk-ticketing-system"}


@app.get("/api/state")
def get_state() -> dict:
    state = read_state()
    return {
        "users": USERS,
        "agents": AGENTS,
        "statuses": STATUSES,
        "priorityHours": PRIORITY_HOURS,
        "transitions": TRANSITIONS,
        "state": state,
    }


@app.post("/api/role")
def set_role(payload: RoleRequest) -> dict:
    state = read_state()
    state["role"] = payload.role
    write_state(state)
    return get_state()


@app.post("/api/reset")
def reset_state() -> dict:
    write_state(seed_state())
    return get_state()


@app.get("/api/export")
def export_state() -> JSONResponse:
    return JSONResponse(read_state(), headers={"Content-Disposition": 'attachment; filename="helpdesk-state.json"'})


@app.post("/api/import")
def import_state(payload: StateImport) -> dict:
    if payload.role != "supervisor":
        raise HTTPException(status_code=403, detail="Only supervisors can import workspace state.")
    normalized = repair_state(payload.state)
    if not isinstance(normalized.get("tickets"), list):
        raise HTTPException(status_code=400, detail="Imported state must include a tickets list.")
    write_state(normalized)
    return get_state()


@app.post("/api/tickets", status_code=201)
def create_ticket(payload: TicketCreate) -> dict:
    state = read_state()
    requester = USERS["customer"]["name"] if payload.role == "customer" else payload.customer.strip()
    initial_owner = requester if payload.role == "customer" else ""
    ticket = {
        "id": next_ticket_id(state["tickets"]),
        "title": payload.title.strip(),
        "customer": requester,
        "category": payload.category,
        "priority": payload.priority,
        "status": "open",
        "assignedTo": initial_owner,
        "description": payload.description.strip(),
        "createdAt": now(),
        "updatedAt": now(),
        "comments": [],
        "history": [history(current_user(payload.role), f"Created {payload.priority} priority ticket")],
    }
    state["tickets"].insert(0, ticket)
    state["role"] = payload.role
    write_state(state)
    return {"ticket": ticket, **get_state()}


@app.delete("/api/tickets/{ticket_id}")
def delete_ticket(ticket_id: str, payload: DeleteRequest) -> dict:
    state = read_state()
    if payload.role != "supervisor":
        raise HTTPException(status_code=403, detail="Only supervisors can delete tickets.")

    before = len(state["tickets"])
    state["tickets"] = [ticket for ticket in state["tickets"] if ticket["id"] != ticket_id]
    if len(state["tickets"]) == before:
        raise HTTPException(status_code=404, detail="Ticket not found.")

    state["role"] = payload.role
    write_state(state)
    return get_state()


@app.patch("/api/tickets/{ticket_id}/status")
def update_status(ticket_id: str, payload: StatusUpdate) -> dict:
    state = read_state()
    ticket = find_ticket(state, ticket_id)
    allowed = allowed_transitions(ticket, payload.role)
    if payload.status not in allowed:
        raise HTTPException(status_code=403, detail="State transition is not allowed for this role and ticket.")

    if payload.role == "agent" and not is_agent_owned(ticket):
        ticket["assignedTo"] = USERS["agent"]["name"]
        ticket["history"].append(history(USERS["agent"]["name"], f"Assigned ticket to {USERS['agent']['name']}"))

    previous = ticket["status"]
    ticket["status"] = payload.status
    ticket["updatedAt"] = now()
    ticket["history"].append(history(current_user(payload.role), f"Moved status from {previous} to {payload.status}"))
    state["role"] = payload.role
    write_state(state)
    return get_state()


@app.patch("/api/tickets/{ticket_id}/assignment")
def update_assignment(ticket_id: str, payload: AssignmentUpdate) -> dict:
    state = read_state()
    ticket = find_ticket(state, ticket_id)
    if not can_assign(ticket, payload.role):
        raise HTTPException(status_code=403, detail="Assignment is not allowed for this role and ticket.")
    if payload.assignedTo and payload.assignedTo not in AGENTS:
        raise HTTPException(status_code=400, detail="Unknown agent.")
    if payload.role == "agent" and payload.assignedTo and payload.assignedTo != USERS["agent"]["name"]:
        raise HTTPException(status_code=403, detail="Agents can only assign tickets to themselves.")

    owner = USERS["agent"]["name"] if payload.role == "agent" else payload.assignedTo
    ticket["assignedTo"] = owner
    ticket["updatedAt"] = now()
    message = f"Assigned ticket to {owner}" if owner else "Removed assignment"
    ticket["history"].append(history(current_user(payload.role), message))
    state["role"] = payload.role
    write_state(state)
    return get_state()


@app.post("/api/tickets/{ticket_id}/comments")
def add_comment(ticket_id: str, payload: CommentCreate) -> dict:
    state = read_state()
    ticket = find_ticket(state, ticket_id)
    if not can_comment(ticket, payload.role):
        raise HTTPException(status_code=403, detail="Commenting is not allowed for this role and ticket.")

    ticket["comments"].append(
        {"by": current_user(payload.role), "role": payload.role, "message": payload.message.strip(), "at": now()}
    )
    ticket["updatedAt"] = now()
    ticket["history"].append(history(current_user(payload.role), "Added a comment"))
    state["role"] = payload.role
    write_state(state)
    return get_state()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")


def read_state() -> dict:
    if not STATE_FILE.exists():
        state = seed_state()
        write_state(state)
        return state
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        original = deepcopy(state)
        repaired = repair_state(state)
        if repaired != original:
            write_state(repaired)
        return repaired
    except json.JSONDecodeError:
        state = seed_state()
        write_state(state)
        return state


def write_state(state: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp_file = STATE_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp_file, STATE_FILE)


def repair_state(state: dict) -> dict:
    state.setdefault("role", "customer")
    state.setdefault("tickets", [])
    for ticket in state["tickets"]:
        created_by_customer = any(
            entry.get("by") == USERS["customer"]["name"] and entry.get("message", "").startswith("Created ")
            for entry in ticket.get("history", [])
        )
        if created_by_customer and ticket.get("customer") != USERS["customer"]["name"]:
            ticket["customer"] = USERS["customer"]["name"]
            ticket.setdefault("history", []).append(
                history(USERS["supervisor"]["name"], "Reconciled requester with customer role ownership")
            )
            ticket["updatedAt"] = now()
    return state


def seed_state() -> dict:
    return {"role": "customer", "tickets": seed_tickets()}


def seed_tickets() -> list[dict]:
    return [
        {
            "id": "TCK-1001",
            "title": "Cannot access payroll portal",
            "customer": "Maya Rao",
            "category": "Account",
            "priority": "urgent",
            "status": "in progress",
            "assignedTo": "Noah Chen",
            "description": "Login succeeds, but the payroll dashboard returns a permission error for every payroll period.",
            "createdAt": hours_ago(7.2),
            "updatedAt": hours_ago(0.7),
            "comments": [
                comment("Maya Rao", "customer", "Payroll approval is blocked for today's run.", hours_ago(7.1)),
                comment("Noah Chen", "agent", "I found the role sync failure and am refreshing the entitlement cache.", hours_ago(0.7)),
            ],
            "history": [
                history_at("Maya Rao", "Created urgent ticket", hours_ago(7.2)),
                history_at("Priya Shah", "Assigned ticket to Noah Chen", hours_ago(6.8)),
                history_at("Noah Chen", "Moved status from open to in progress", hours_ago(6.5)),
            ],
        },
        {
            "id": "TCK-1002",
            "title": "VPN disconnects during large file upload",
            "customer": "Ravi Menon",
            "category": "Network",
            "priority": "high",
            "status": "open",
            "assignedTo": "",
            "description": "The VPN client disconnects after two or three minutes when uploading design archives larger than 500 MB.",
            "createdAt": hours_ago(19.5),
            "updatedAt": hours_ago(19.5),
            "comments": [comment("Ravi Menon", "customer", "This started after the endpoint client update.", hours_ago(19.4))],
            "history": [history_at("Ravi Menon", "Created high priority ticket", hours_ago(19.5))],
        },
        {
            "id": "TCK-1003",
            "title": "Invoice email has wrong tax label",
            "customer": "Lena Ortiz",
            "category": "Billing",
            "priority": "medium",
            "status": "resolved",
            "assignedTo": "Ava Patel",
            "description": "Automated invoices show an outdated tax label for enterprise customers in the southern region.",
            "createdAt": hours_ago(33),
            "updatedAt": hours_ago(2.5),
            "comments": [comment("Ava Patel", "agent", "Template corrected and verified against the billing preview.", hours_ago(2.5))],
            "history": [
                history_at("Lena Ortiz", "Created medium priority ticket", hours_ago(33)),
                history_at("Ava Patel", "Moved status from open to in progress", hours_ago(27)),
                history_at("Ava Patel", "Moved status from in progress to resolved", hours_ago(2.5)),
            ],
        },
        {
            "id": "TCK-1004",
            "title": "Laptop replacement request",
            "customer": "Chris Walker",
            "category": "Hardware",
            "priority": "low",
            "status": "closed",
            "assignedTo": "Sofia Gomez",
            "description": "Battery health is below standard and replacement hardware has been delivered.",
            "createdAt": hours_ago(80),
            "updatedAt": hours_ago(4),
            "comments": [
                comment("Sofia Gomez", "agent", "Replacement completed and old asset returned to inventory.", hours_ago(4.5)),
                comment("Chris Walker", "customer", "Confirmed. The new laptop is working.", hours_ago(4)),
            ],
            "history": [
                history_at("Chris Walker", "Created low priority ticket", hours_ago(80)),
                history_at("Sofia Gomez", "Moved status from open to in progress", hours_ago(72)),
                history_at("Sofia Gomez", "Moved status from in progress to resolved", hours_ago(6)),
                history_at("Chris Walker", "Moved status from resolved to closed", hours_ago(4)),
            ],
        },
    ]


def find_ticket(state: dict, ticket_id: str) -> dict:
    for ticket in state["tickets"]:
        if ticket["id"] == ticket_id:
            return ticket
    raise HTTPException(status_code=404, detail="Ticket not found.")


def allowed_transitions(ticket: dict, role: Role) -> list[str]:
    allowed = TRANSITIONS.get(role, {}).get(ticket["status"], [])
    if role == "customer" and ticket["customer"] != USERS["customer"]["name"]:
        return []
    if role == "agent" and is_agent_owned(ticket) and ticket["assignedTo"] != USERS["agent"]["name"]:
        return []
    if role == "agent" and ticket["status"] == "open" and not is_agent_owned(ticket):
        return ["in progress"]
    return allowed


def can_assign(ticket: dict, role: Role) -> bool:
    if role == "supervisor":
        return ticket["status"] != "closed"
    if role == "agent":
        return ticket["status"] == "open" and (not is_agent_owned(ticket) or ticket["assignedTo"] == USERS["agent"]["name"])
    return False


def can_comment(ticket: dict, role: Role) -> bool:
    if ticket["status"] == "closed":
        return role == "supervisor"
    if role == "customer":
        return ticket["customer"] == USERS["customer"]["name"]
    if role == "agent":
        return not is_agent_owned(ticket) or ticket["assignedTo"] == USERS["agent"]["name"]
    return True


def is_agent_owned(ticket: dict) -> bool:
    return ticket.get("assignedTo") in AGENTS


def next_ticket_id(tickets: list[dict]) -> str:
    highest = 1000
    for ticket in tickets:
        try:
            highest = max(highest, int(ticket["id"].replace("TCK-", "")))
        except ValueError:
            continue
    return f"TCK-{highest + 1}"


def current_user(role: Role) -> str:
    return USERS[role]["name"]


def comment(by: str, role: Role, message: str, at: str) -> dict:
    return {"by": by, "role": role, "message": message, "at": at}


def history(by: str, message: str) -> dict:
    return history_at(by, message, now())


def history_at(by: str, message: str, at: str) -> dict:
    return {"by": by, "message": message, "at": at}


def hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()
