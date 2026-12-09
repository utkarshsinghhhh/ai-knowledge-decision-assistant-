"""Assistant token lifecycle.

A token is a bearer credential for one organization. It must be unguessable,
stored hashed at rest, re-displayable only through the admin session, and
invalidated the moment it is regenerated.
"""

from __future__ import annotations

import json

from app.db import connect
from app.security import decrypt_token, sha256_hex


def error_code(response) -> str | None:
    try:
        return (response.json().get("error") or {}).get("code")
    except ValueError:
        return None


def ask(client, token: str, question: str = "hello"):
    return client.post("/api/ask", json={"token": token, "question": question})


def test_token_is_stored_hashed_and_encrypted(make_org):
    org = make_org()
    token = org["token"]
    assert len(token) >= 40

    conn = connect()
    try:
        row = conn.execute(
            "SELECT * FROM organizations WHERE id = ?", (org["id"],)
        ).fetchone()
    finally:
        conn.close()

    assert row["assistant_token_hash"] == sha256_hex(token)
    assert row["assistant_token_hash"] != token
    assert row["assistant_token_enc"] != token
    assert decrypt_token(row["assistant_token_enc"]) == token
    assert row["assistant_token_prefix"] == token[:8]
    # The plaintext credential must not appear anywhere in the stored row.
    assert token not in json.dumps(dict(row))


def test_tokens_are_unique_per_org(make_org):
    first = make_org("Alpha University")
    second = make_org("Beta Institute")
    assert first["token"] != second["token"]
    assert first["token"][:8] != second["token"][:8]


def test_assistant_payload_contains_url_iframe_and_script(client, make_org):
    org = make_org(login=True)
    response = client.get("/api/assistant")
    assert response.status_code == 200
    body = response.json()

    assert body["assistant_url"] == f"http://testserver/embed/{org['token']}"
    assert body["token_masked"] == org["token"][:8] + "…"
    assert body["embed_snippet"].startswith("<iframe")
    assert org["token"] in body["embed_snippet"]
    assert body["script_snippet"].startswith("<script")
    assert "/static/js/embed.js" in body["script_snippet"]
    assert f'data-token="{org["token"]}"' in body["script_snippet"]

    page = client.get(f"/embed/{org['token']}")
    assert page.status_code == 200
    assert "assistant" in page.text.lower()


def test_embed_page_rejects_unknown_token(client):
    client.cookies.clear()
    response = client.get("/embed/" + "x" * 40)
    assert response.status_code == 404


def test_regenerate_invalidates_the_previous_token_immediately(client, make_org):
    org = make_org(login=True)
    old_token = org["token"]

    response = client.post("/api/assistant/regenerate")
    assert response.status_code == 200, response.text
    body = response.json()
    new_token = body["assistant_url"].rsplit("/", 1)[-1]
    assert new_token != old_token
    assert body["token_masked"] == new_token[:8] + "…"
    assert "regenerated_at" in body

    client.cookies.clear()
    old = ask(client, old_token)
    assert old.status_code == 401
    assert error_code(old) == "INVALID_TOKEN"

    current = ask(client, new_token)
    assert current.status_code == 200, current.text
    assert current.json()["status"] in ("answered", "insufficient")

    conn = connect()
    try:
        row = conn.execute(
            "SELECT * FROM organizations WHERE id = ?", (org["id"],)
        ).fetchone()
    finally:
        conn.close()
    assert row["assistant_token_hash"] == sha256_hex(new_token)
    assert decrypt_token(row["assistant_token_enc"]) == new_token
    assert row["assistant_token_hash"] != sha256_hex(old_token)


def test_regenerating_twice_invalidates_each_previous_token(client, make_org):
    org = make_org(login=True)
    tokens = [org["token"]]

    for _ in range(2):
        response = client.post("/api/assistant/regenerate")
        assert response.status_code == 200
        tokens.append(response.json()["assistant_url"].rsplit("/", 1)[-1])

    assert len(set(tokens)) == 3
    client.cookies.clear()
    for stale in tokens[:-1]:
        response = ask(client, stale)
        assert response.status_code == 401
        assert error_code(response) == "INVALID_TOKEN"
    assert ask(client, tokens[-1]).status_code == 200


def test_token_cannot_be_used_as_an_admin_session(client, make_org):
    org = make_org()
    client.cookies.clear()
    for path in ("/api/documents", "/api/assistant", "/api/usage/summary"):
        response = client.get(
            path,
            headers={"Authorization": f"Bearer {org['token']}"},
            cookies={"sid": org["token"]},
        )
        assert response.status_code == 401, response.text
        assert error_code(response) == "UNAUTHORIZED"
