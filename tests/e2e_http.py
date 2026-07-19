import json
import os
import urllib.error
import urllib.request


BASE_URL = os.environ.get("RESOLVEDESK_BASE_URL", "http://127.0.0.1:8080")


class Session:
    def __init__(self):
        self.cookie = ""

    def request(self, method, path, payload=None, expected=200):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        req = urllib.request.Request(f"{BASE_URL}{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                if response.headers.get("Set-Cookie"):
                    self.cookie = response.headers["Set-Cookie"].split(";", 1)[0]
                body = response.read().decode("utf-8")
                assert response.status == expected, f"{method} {path}: expected {expected}, got {response.status}"
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as error:
            if error.code == expected:
                return json.loads(error.read().decode("utf-8") or "{}")
            raise

    def login(self, email, password):
        payload = self.request("POST", "/api/auth/login", {"email": email, "password": password})
        return payload["user"]


def main():
    anonymous = Session()
    assert anonymous.request("GET", "/api/health")["ok"] is True
    anonymous.request("GET", "/api/me", expected=401)
    with urllib.request.urlopen(f"{BASE_URL}/", timeout=10) as response:
        assert response.status == 200
        assert "ResolveDesk" in response.read().decode("utf-8")

    admin = Session()
    assert admin.login("admin@resolvedesk.test", "Admin123!")["role"] == "admin"
    reset = admin.request("POST", "/api/admin/seed-reset")
    assert reset["ok"] is True
    admin.login("admin@resolvedesk.test", "Admin123!")

    users = admin.request("GET", "/api/users")["users"]
    customer = next(user for user in users if user["email"] == "customer@resolvedesk.test")
    agent = next(user for user in users if user["email"] == "agent@resolvedesk.test")

    created_user = admin.request(
        "POST",
        "/api/users",
        {
            "name": "Jordan Lee",
            "email": "jordan.customer@resolvedesk.test",
            "role": "customer",
            "password": "Customer123!",
            "isActive": True,
        },
        expected=201,
    )["user"]
    assert created_user["role"] == "customer"
    patched_user = admin.request("PATCH", f"/api/users/{created_user['id']}", {"name": "Jordan L."})["user"]
    assert patched_user["name"] == "Jordan L."

    created_ticket = admin.request(
        "POST",
        "/api/tickets",
        {
            "title": "Email delivery failure",
            "customerId": customer["id"],
            "assignedToId": agent["id"],
            "category": "Software",
            "priority": "high",
            "description": "Outbound customer emails are queued but not delivered.",
        },
        expected=201,
    )["ticket"]
    ticket_id = created_ticket["id"]
    assert created_ticket["ticketNumber"].startswith("TCK-")

    updated = admin.request("PATCH", f"/api/tickets/{ticket_id}", {"priority": "urgent"})["ticket"]
    assert updated["priority"] == "urgent"

    agent_session = Session()
    agent_session.login("agent@resolvedesk.test", "Agent123!")
    progressed = agent_session.request("PATCH", f"/api/tickets/{ticket_id}/status", {"status": "in progress"})["ticket"]
    assert progressed["status"] == "in progress"
    commented = agent_session.request(
        "POST",
        f"/api/tickets/{ticket_id}/comments",
        {"message": "Mail queue worker restarted and delivery is being monitored."},
        expected=201,
    )["ticket"]
    assert commented["comments"][-1]["author"]["email"] == "agent@resolvedesk.test"
    resolved = agent_session.request("PATCH", f"/api/tickets/{ticket_id}/status", {"status": "resolved"})["ticket"]
    assert resolved["status"] == "resolved"
    agent_session.request("DELETE", f"/api/tickets/{ticket_id}", expected=403)

    customer_session = Session()
    customer_session.login("customer@resolvedesk.test", "Customer123!")
    closed = customer_session.request("PATCH", f"/api/tickets/{ticket_id}/status", {"status": "closed"})["ticket"]
    assert closed["status"] == "closed"

    admin.request("DELETE", f"/api/tickets/{ticket_id}")
    remaining = admin.request("GET", "/api/tickets")["tickets"]
    assert all(ticket["id"] != ticket_id for ticket in remaining)

    admin.request("DELETE", f"/api/users/{created_user['id']}")
    disabled = admin.request("GET", "/api/users")["users"]
    assert next(user for user in disabled if user["id"] == created_user["id"])["isActive"] is False

    print("ResolveDesk HTTP lifecycle passed")


if __name__ == "__main__":
    main()
