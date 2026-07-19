import asyncio
import os

import httpx

import main


def run(coro):
    return asyncio.run(coro)


async def client_for(tmp_path, reset=True):
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'resolvedesk-test.db'}"
    if reset:
        main.reset_database()
    else:
        main.init_db()
    transport = httpx.ASGITransport(app=main.app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


async def login(client, email, password):
    response = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["user"]


def test_authentication_and_session_lifecycle(tmp_path):
    async def scenario():
        async with await client_for(tmp_path) as client:
            assert (await client.get("/api/me")).status_code == 401
            bad = await client.post("/api/auth/login", json={"email": "admin@resolvedesk.test", "password": "wrong"})
            assert bad.status_code == 401
            user = await login(client, "admin@resolvedesk.test", "Admin123!")
            assert user["role"] == "admin"
            assert (await client.get("/api/me")).json()["user"]["email"] == "admin@resolvedesk.test"
            assert (await client.post("/api/auth/logout")).status_code == 200
            assert (await client.get("/api/me")).status_code == 401

    run(scenario())


def test_customer_ticket_crud_and_visibility(tmp_path):
    async def scenario():
        async with await client_for(tmp_path) as customer:
            await login(customer, "customer@resolvedesk.test", "Customer123!")
            created = await customer.post(
                "/api/tickets",
                json={
                    "title": "Monitor flickers after wake",
                    "category": "Hardware",
                    "priority": "medium",
                    "description": "The external display flickers for several minutes after the laptop wakes.",
                },
            )
            assert created.status_code == 201, created.text
            ticket = created.json()["ticket"]
            assert ticket["customer"]["email"] == "customer@resolvedesk.test"

            updated = await customer.patch(
                f"/api/tickets/{ticket['id']}",
                json={"title": "External monitor flickers", "description": "Flicker happens after sleep.", "priority": "high"},
            )
            assert updated.status_code == 200, updated.text
            assert updated.json()["ticket"]["priority"] == "high"

            own_tickets = (await customer.get("/api/tickets")).json()["tickets"]
            assert all(row["customer"]["email"] == "customer@resolvedesk.test" for row in own_tickets)

        async with await client_for(tmp_path, reset=False) as other_customer:
            await login(other_customer, "ravi.customer@resolvedesk.test", "Customer123!")
            hidden = await other_customer.get(f"/api/tickets/{ticket['id']}")
            assert hidden.status_code == 404

    run(scenario())


def test_agent_supervisor_ticket_workflow(tmp_path):
    async def scenario():
        async with await client_for(tmp_path) as agent:
            await login(agent, "agent@resolvedesk.test", "Agent123!")
            tickets = (await agent.get("/api/tickets")).json()["tickets"]
            unassigned = next(ticket for ticket in tickets if ticket["assignedTo"] is None)
            claimed = await agent.patch(f"/api/tickets/{unassigned['id']}/status", json={"status": "in progress"})
            assert claimed.status_code == 200, claimed.text
            assert claimed.json()["ticket"]["assignedTo"]["email"] == "agent@resolvedesk.test"

            commented = await agent.post(
                f"/api/tickets/{unassigned['id']}/comments",
                json={"message": "I reproduced the VPN disconnect and am checking client logs."},
            )
            assert commented.status_code == 201
            resolved = await agent.patch(f"/api/tickets/{unassigned['id']}/status", json={"status": "resolved"})
            assert resolved.status_code == 200
            forbidden_delete = await agent.delete(f"/api/tickets/{unassigned['id']}")
            assert forbidden_delete.status_code == 403

        async with await client_for(tmp_path, reset=False) as supervisor:
            await login(supervisor, "supervisor@resolvedesk.test", "Supervisor123!")
            reopened = await supervisor.patch(f"/api/tickets/{unassigned['id']}/status", json={"status": "in progress"})
            assert reopened.status_code == 200
            deleted = await supervisor.delete(f"/api/tickets/{unassigned['id']}")
            assert deleted.status_code == 200

    run(scenario())


def test_admin_user_crud_and_rbac(tmp_path):
    async def scenario():
        async with await client_for(tmp_path) as supervisor:
            await login(supervisor, "supervisor@resolvedesk.test", "Supervisor123!")
            assert (await supervisor.get("/api/users")).status_code == 200
            denied = await supervisor.post(
                "/api/users",
                json={
                    "name": "Sam Rivera",
                    "email": "sam.agent@resolvedesk.test",
                    "role": "agent",
                    "password": "Agent123!",
                },
            )
            assert denied.status_code == 403

        async with await client_for(tmp_path, reset=False) as admin:
            await login(admin, "admin@resolvedesk.test", "Admin123!")
            created = await admin.post(
                "/api/users",
                json={
                    "name": "Sam Rivera",
                    "email": "sam.agent@resolvedesk.test",
                    "role": "agent",
                    "password": "Agent123!",
                },
            )
            assert created.status_code == 201, created.text
            user = created.json()["user"]
            assert user["role"] == "agent"

            patched = await admin.patch(f"/api/users/{user['id']}", json={"name": "Samuel Rivera", "isActive": True})
            assert patched.status_code == 200
            assert patched.json()["user"]["name"] == "Samuel Rivera"

            disabled = await admin.delete(f"/api/users/{user['id']}")
            assert disabled.status_code == 200
            users = (await admin.get("/api/users")).json()["users"]
            assert next(row for row in users if row["id"] == user["id"])["isActive"] is False

    run(scenario())
