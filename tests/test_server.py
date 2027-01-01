import datetime
import json
import threading
import urllib.error
import urllib.request
import pytest

import sozo.core.database as db
from sozo.core.server import create_server


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    test_db = tmp_path / "server_sozo.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setattr(db, "SOZO_DIR", tmp_path)
    monkeypatch.setattr("sozo.core.services.detect_project", lambda: None)

    server = create_server("127.0.0.1", 0, token="secret-token")
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"

    def request(method: str, path: str, body: dict | None = None, auth: bool = True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer secret-token"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    yield request
    server.shutdown()
    server.server_close()


def test_server_auth_and_endpoints(api_client):
    status, health = api_client("GET", "/health", auth=False)
    assert status == 200
    assert health["status"] == "ok"

    unauth_status, _ = api_client("GET", "/api/dash", auth=False)
    assert unauth_status == 401

    assert api_client("POST", "/api/events", {"category": "study", "value": "Read OS notes"})[0] == 201
    due = (datetime.datetime.now() + datetime.timedelta(hours=3)).isoformat(timespec="minutes")
    assert api_client("POST", "/api/reminders", {"title": "Pay rent", "due_at": due})[0] == 201
    assert api_client("POST", "/api/plans", {"scope": "week", "title": "Finish v2 PR"})[0] == 201

    status, dash = api_client("GET", "/api/dash")
    assert status == 200
    assert len(dash["today"]) == 1
    assert len(dash["reminders"]) == 1
    assert len(dash["plans"]["week"]) == 1

    rem_id = dash["reminders"][0]["id"]
    assert api_client("POST", f"/api/reminders/{rem_id}/ack", {})[0] == 200
    assert api_client("GET", "/api/reminders")[1]["reminders"] == []

    plan_id = dash["plans"]["week"][0]["id"]
    assert api_client("POST", f"/api/plans/{plan_id}/done", {})[0] == 200
    assert api_client("GET", "/api/plans")[1]["week"][0]["done"] is True
