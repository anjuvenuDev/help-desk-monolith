import json
import os
import urllib.error
import urllib.request


BASE_URL = os.environ.get("HELPDESK_BASE_URL", "http://127.0.0.1:8080")


def request(method, path, payload=None, expected=200):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            body = response.read().decode("utf-8")
            assert response.status == expected, f"{method} {path}: expected {expected}, got {response.status}"
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as error:
        if error.code == expected:
            return json.loads(error.read().decode("utf-8") or "{}")
        raise


def main():
    assert request("GET", "/api/health")["ok"] is True
    original_state = request("GET", "/api/export")

    try:
        with urllib.request.urlopen(f"{BASE_URL}/", timeout=10) as response:
            assert response.status == 200
            assert "Help Desk Ticketing System" in response.read().decode("utf-8")
        with urllib.request.urlopen(f"{BASE_URL}/app.js", timeout=10) as response:
            assert response.status == 200
            app_js = response.read().decode("utf-8")
            assert "syncTicketFormForRole" in app_js
            assert "/api/tickets" in app_js

        state = request("POST", "/api/reset", {})
        assert len(state["state"]["tickets"]) == 4

        hidden_bug_case = request(
            "POST",
            "/api/tickets",
            {
                "role": "customer",
                "title": "Customer-created visibility check",
                "customer": "Different Name",
                "category": "Account",
                "priority": "medium",
                "description": "This verifies customer-created tickets stay visible to the customer role.",
            },
            expected=201,
        )
        hidden_bug_ticket = hidden_bug_case["ticket"]
        assert hidden_bug_ticket["customer"] == "Maya Rao"
        assert hidden_bug_ticket["assignedTo"] == "Maya Rao"
        assert find_ticket(hidden_bug_case, hidden_bug_ticket["id"])["customer"] == "Maya Rao"
        visible_to_customer = [
            ticket
            for ticket in hidden_bug_case["state"]["tickets"]
            if ticket["customer"] == hidden_bug_case["users"]["customer"]["name"]
        ]
        assert any(ticket["id"] == hidden_bug_ticket["id"] for ticket in visible_to_customer)

        deleted_bug_case = request(
            "DELETE",
            f"/api/tickets/{hidden_bug_ticket['id']}",
            {"role": "supervisor"},
        )
        assert all(ticket["id"] != hidden_bug_ticket["id"] for ticket in deleted_bug_case["state"]["tickets"])

        created = request(
            "POST",
            "/api/tickets",
            {
                "role": "customer",
                "title": "Email delivery failure",
                "customer": "Maya Rao",
                "category": "Software",
                "priority": "high",
                "description": "Outbound customer emails are queued but not delivered.",
            },
            expected=201,
        )
        ticket_id = created["ticket"]["id"]
        assert ticket_id.startswith("TCK-")
        assert created["ticket"]["customer"] == "Maya Rao"
        assert created["ticket"]["assignedTo"] == "Maya Rao"

        progressed = request(
            "PATCH",
            f"/api/tickets/{ticket_id}/status",
            {"role": "agent", "status": "in progress"},
        )
        ticket = find_ticket(progressed, ticket_id)
        assert ticket["status"] == "in progress"
        assert ticket["assignedTo"] == "Noah Chen"

        commented = request(
            "POST",
            f"/api/tickets/{ticket_id}/comments",
            {"role": "agent", "message": "Mail queue worker restarted and delivery is being monitored."},
        )
        assert find_ticket(commented, ticket_id)["comments"][-1]["by"] == "Noah Chen"

        resolved = request(
            "PATCH",
            f"/api/tickets/{ticket_id}/status",
            {"role": "agent", "status": "resolved"},
        )
        assert find_ticket(resolved, ticket_id)["status"] == "resolved"

        closed = request(
            "PATCH",
            f"/api/tickets/{ticket_id}/status",
            {"role": "customer", "status": "closed"},
        )
        assert find_ticket(closed, ticket_id)["status"] == "closed"

        request(
            "PATCH",
            f"/api/tickets/{ticket_id}/status",
            {"role": "customer", "status": "open"},
            expected=403,
        )

        exported = request("GET", "/api/export")
        assert "tickets" in exported

        deleted = request(
            "DELETE",
            f"/api/tickets/{ticket_id}",
            {"role": "supervisor"},
        )
        assert all(ticket["id"] != ticket_id for ticket in deleted["state"]["tickets"])

        request(
            "DELETE",
            "/api/tickets/TCK-1001",
            {"role": "agent"},
            expected=403,
        )
    finally:
        restored = request("POST", "/api/import", {"role": "supervisor", "state": original_state})
        assert restored["state"]["tickets"] == original_state["tickets"]

    print("E2E HTTP lifecycle passed")


def find_ticket(payload, ticket_id):
    return next(ticket for ticket in payload["state"]["tickets"] if ticket["id"] == ticket_id)


if __name__ == "__main__":
    main()
