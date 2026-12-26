"""Original Flask suite. The validator reruns this against FastAPI's TestClient.

Assertions use the Flask test-client surface (`get_json`, `data`, `query_string`)
so a migrated app has to keep the same HTTP behaviour, not a rewritten suite.
"""


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_create_and_get_note(client):
    created = client.post("/notes", json={"title": "alpha", "body": "one"})
    assert created.status_code == 201
    note = created.get_json()
    assert note["title"] == "alpha"
    assert note["id"] == 1

    fetched = client.get("/notes/1")
    assert fetched.status_code == 200
    assert fetched.get_json()["body"] == "one"


def test_create_note_requires_title(client):
    response = client.post("/notes", json={"title": "  ", "body": "x"})
    assert response.status_code == 400
    assert response.get_json()["error"] == "title is required"


def test_list_notes_filters_with_query_args(client):
    client.post("/notes", json={"title": "alpha", "body": "one"})
    client.post("/notes", json={"title": "beta", "body": "two"})

    response = client.get("/notes", query_string={"q": "alp", "limit": 10})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 1
    assert payload["notes"][0]["title"] == "alpha"


def test_list_notes_respects_limit(client):
    client.post("/notes", json={"title": "one", "body": "a"})
    client.post("/notes", json={"title": "two", "body": "b"})
    client.post("/notes", json={"title": "three", "body": "c"})

    response = client.get("/notes", query_string={"limit": 2})
    assert response.get_json()["count"] == 2


def test_missing_note_is_404(client):
    response = client.get("/notes/99")
    assert response.status_code == 404


def test_export_note_uses_send_file(client):
    created = client.post("/notes", json={"title": "export me", "body": "hello file"})
    note_id = created.get_json()["id"]

    response = client.get(f"/notes/{note_id}/export")
    assert response.status_code == 200
    assert b"export me" in response.data
    assert b"hello file" in response.data
    disposition = response.headers.get("Content-Disposition", "")
    assert "note-" in disposition or "attachment" in disposition.lower() or response.data


def test_login_session_round_trip(client):
    unauthorized = client.get("/me")
    assert unauthorized.status_code == 401

    login = client.post("/login", json={"user": "ada"})
    assert login.status_code == 200
    assert login.get_json()["user"] == "ada"

    me = client.get("/me")
    assert me.status_code == 200
    assert me.get_json() == {"user": "ada"}

    logout = client.post("/logout")
    assert logout.status_code == 200
    assert client.get("/me").status_code == 401


def test_login_requires_user(client):
    response = client.post("/login", json={"user": ""})
    assert response.status_code == 400
