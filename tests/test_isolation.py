"""Multi-tenant isolation.

Everything that touches storage is keyed by org_id: retrieval, the document
list, delete-by-id, usage history and the assistant token. These tests use two
organizations with deliberately identical source text so that a leak would be
visible in the cited filename as well as in the answer.
"""

from __future__ import annotations

from app.db import connect


def error_code(response) -> str | None:
    try:
        return (response.json().get("error") or {}).get("code")
    except ValueError:
        return None


def login(client, org: dict) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": org["email"], "password": org["password"]},
    )
    assert response.status_code == 200, response.text


def ask(client, token: str, question: str):
    return client.post("/api/ask", json={"token": token, "question": question})


CURFEW_TEXT = (
    "What time is hostel curfew? The hostel curfew is 22:30. Late entry after "
    "curfew requires written approval from the warden and is recorded in the "
    "hostel register."
)


def test_retrieval_and_answers_stay_inside_the_org(client, make_org, add_chunks):
    org_a = make_org("Alpha University")
    org_b = make_org("Beta Institute")
    add_chunks(org_a["id"], "alpha-hostel.pdf", [(1, CURFEW_TEXT)])
    add_chunks(org_b["id"], "beta-hostel.pdf", [(1, CURFEW_TEXT)])

    client.cookies.clear()
    response = ask(client, org_a["token"], "What time is hostel curfew?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "answered"
    assert body["references"], body
    assert {ref["document"] for ref in body["references"]} == {"alpha-hostel.pdf"}
    assert "22:30" in body["answer"]
    assert all(ref["page"] == 1 for ref in body["references"])

    response = ask(client, org_b["token"], "What time is hostel curfew?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "answered"
    assert {ref["document"] for ref in body["references"]} == {"beta-hostel.pdf"}
    assert "22:30" in body["answer"]


def test_admin_document_list_and_usage_are_scoped(client, make_org, add_chunks):
    org_a = make_org("Alpha University")
    org_b = make_org("Beta Institute")
    add_chunks(org_a["id"], "alpha-policy.pdf", [(1, CURFEW_TEXT)])
    add_chunks(org_b["id"], "beta-only.pdf", [(1, "Beta refunds are processed in 21 days.")])

    login(client, org_a)
    documents = client.get("/api/documents").json()["documents"]
    assert {row["filename"] for row in documents} == {"alpha-policy.pdf"}

    # A question asked with org A's token appears only in org A's usage.
    ask(client, org_a["token"], "What time is hostel curfew?")
    login(client, org_a)
    summary = client.get("/api/usage/summary").json()
    assert summary["questions_total"] >= 1
    assert all("hostel curfew" in row["question"] for row in summary["recent"])

    login(client, org_b)
    documents = client.get("/api/documents").json()["documents"]
    assert {row["filename"] for row in documents} == {"beta-only.pdf"}
    summary = client.get("/api/usage/summary").json()
    assert summary["answered"] == 0
    assert summary["insufficient"] == 0


def test_cannot_delete_another_orgs_document(client, make_org, add_chunks):
    org_a = make_org("Alpha University")
    org_b = make_org("Beta Institute")
    add_chunks(org_a["id"], "alpha-policy.pdf", [(1, CURFEW_TEXT)])
    beta_document = add_chunks(
        org_b["id"], "beta-policy.pdf", [(1, "Beta scholarship rules are separate.")]
    )

    login(client, org_a)
    response = client.delete(f"/api/documents/{beta_document}")
    assert response.status_code == 404
    assert error_code(response) == "DOCUMENT_NOT_FOUND"

    login(client, org_b)
    documents = client.get("/api/documents").json()["documents"]
    assert [row["id"] for row in documents] == [beta_document]


def test_assistant_token_cannot_authenticate_admin_endpoints(client, make_org):
    org = make_org("Alpha University")
    client.cookies.clear()

    for response in (
        client.get("/api/documents", headers={"Authorization": f"Bearer {org['token']}"}),
        client.get(f"/api/documents?token={org['token']}"),
        client.get(f"/api/assistant?token={org['token']}"),
        client.get(f"/api/usage/summary?token={org['token']}"),
    ):
        assert response.status_code == 401, response.text
        assert error_code(response) == "UNAUTHORIZED"

    # The public embed page is reachable, the admin dashboard is not.
    assert client.get(f"/embed/{org['token']}").status_code == 200
    dashboard = client.get("/dashboard", follow_redirects=False)
    assert dashboard.status_code == 303
    assert dashboard.headers["location"] == "/login"


def test_admin_session_cannot_ask_without_a_valid_assistant_token(
    client, make_org, add_chunks
):
    org_a = make_org("Alpha University")
    org_b = make_org("Beta Institute")
    add_chunks(org_a["id"], "alpha-hostel.pdf", [(1, CURFEW_TEXT)])
    add_chunks(
        org_b["id"],
        "beta-refund.pdf",
        [(1, "Beta refund policy: a full refund is available before 15 July.")],
    )

    login(client, org_a)

    # No token: the ask endpoint requires one even for a logged-in admin.
    response = client.post("/api/ask", json={"question": "What time is hostel curfew?"})
    assert response.status_code == 422
    assert error_code(response) == "VALIDATION_ERROR"

    # Garbage token is rejected.
    response = ask(client, "x" * 40, "What time is hostel curfew?")
    assert response.status_code == 401
    assert error_code(response) == "INVALID_TOKEN"

    # A valid token always selects the token's org, not the admin's session.
    response = ask(
        client, org_b["token"], "What is the deadline for a full fee refund?"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert {ref["document"] for ref in body["references"]} == {"beta-refund.pdf"}


def test_organization_rows_are_not_shared(client, make_org):
    org_a = make_org("Alpha University")
    org_b = make_org("Beta Institute")
    conn = connect()
    try:
        emails = {
            row["email"]
            for row in conn.execute("SELECT email FROM organizations").fetchall()
        }
        assert org_a["email"] in emails
        assert org_b["email"] in emails
        assert conn.execute(
            "SELECT COUNT(*) FROM organizations WHERE id = ? AND email = ?",
            (org_a["id"], org_b["email"]),
        ).fetchone()[0] == 0
    finally:
        conn.close()
