# sozo/core/server.py

import json
import os
import re
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from sozo.core.database import initialize_database
from sozo.core.kosmo import ack_reminder, create_reminder
from sozo.core.plans import add_plan_item, complete_plan_item, get_plan_items
from sozo.core.repos import fetch_reminders
from sozo.core.services import (
    add_event,
    get_stats,
    get_timeline,
    log_natural_events,
    parse_datetime,
    show_today,
)


def _serialize_event(row: tuple) -> dict:
    return {
        "id": row[0],
        "timestamp": row[1],
        "category": row[2],
        "value": row[3],
        "remind": bool(row[4]),
        "tags": [t.strip() for t in row[5].split(",") if t.strip()] if row[5] else [],
        "files": [f.strip() for f in row[6].split(",") if f.strip()] if row[6] else [],
        "relates_to": row[7],
    }


def _serialize_reminder(row: tuple) -> dict:
    return {
        "id": row[0],
        "title": row[1],
        "category": row[2],
        "kind": row[3],
        "due_at": row[4],
        "recurrence": row[5],
    }


def _serialize_plan(row: tuple) -> dict:
    return {
        "id": row[0],
        "title": row[1],
        "category": row[2],
        "done": bool(row[3]),
    }


class SozoHTTPServer(ThreadingHTTPServer):
    def __init__(self, server_address, RequestHandlerClass, api_token: str | None = None):
        super().__init__(server_address, RequestHandlerClass)
        self.api_token = api_token


class SozoRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def _authorized(self) -> bool:
        expected = getattr(self.server, "api_token", None)
        if not expected:
            return True
        auth = self.headers.get("Authorization", "")
        return auth == f"Bearer {expected}"

    def do_OPTIONS(self):
        self._send_json(204, {})

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/health":
            self._send_json(200, {"status": "ok", "service": "sozo"})
            return

        if not self._authorized():
            self._send_json(401, {"error": "Unauthorized"})
            return

        try:
            if path == "/api/dash":
                timeline_raw = get_timeline("week")
                timeline = {
                    day: [_serialize_event(e) for e in evs]
                    for day, evs in sorted(timeline_raw.items(), reverse=True)
                }
                self._send_json(200, {
                    "stats": [{"category": c, "count": n} for c, n in get_stats()],
                    "today": [_serialize_event(e) for e in show_today()],
                    "timeline": timeline,
                    "reminders": [_serialize_reminder(r) for r in fetch_reminders()],
                    "plans": {
                        "week": [_serialize_plan(p) for p in get_plan_items("week")],
                        "month": [_serialize_plan(p) for p in get_plan_items("month")],
                    },
                })
            elif path == "/api/events":
                qs = parse_qs(parsed.query)
                period = qs.get("period", ["week"])[0]
                tag = qs.get("tag", [None])[0]
                grouped = get_timeline(period, tag)
                events = [_serialize_event(e) for day in sorted(grouped) for e in grouped[day]]
                self._send_json(200, {"events": events})
            elif path == "/api/reminders":
                self._send_json(200, {"reminders": [_serialize_reminder(r) for r in fetch_reminders()]})
            elif path == "/api/plans":
                self._send_json(200, {
                    "week": [_serialize_plan(p) for p in get_plan_items("week")],
                    "month": [_serialize_plan(p) for p in get_plan_items("month")],
                })
            else:
                self._send_json(404, {"error": "Not found"})
        except Exception as e:
            self._send_json(400, {"error": str(e)})

    def do_POST(self):
        if not self._authorized():
            self._send_json(401, {"error": "Unauthorized"})
            return

        path = urlparse(self.path).path.rstrip("/")
        try:
            body = self._read_json()

            if path == "/api/events":
                if "text" in body and str(body["text"]).strip():
                    entries = log_natural_events(str(body["text"]))
                    self._send_json(201, {
                        "events": [{"category": c, "value": v, "tags": t} for c, v, t in entries]
                    })
                    return

                category = str(body.get("category", "")).strip()
                value = str(body.get("value", "")).strip()
                if not category or not value:
                    self._send_json(400, {"error": "Both 'category' and 'value' (or 'text') are required."})
                    return
                tags = add_event(category, value, at=body.get("at"), tags=body.get("tags"))
                self._send_json(201, {"status": "saved", "tags": tags})

            elif path == "/api/reminders":
                title = str(body.get("title", "")).strip()
                if not title:
                    self._send_json(400, {"error": "'title' is required."})
                    return
                on = body.get("on") or body.get("due_at")
                due_dt = parse_datetime(on) if on else (datetime.now() + timedelta(hours=1))
                create_reminder(
                    title,
                    due_dt,
                    category=str(body.get("category", "personal")),
                    recurrence=body.get("every"),
                )
                self._send_json(201, {"status": "created"})

            elif m := re.fullmatch(r"/api/reminders/(\d+)/ack", path):
                msg = ack_reminder(int(m.group(1)))
                self._send_json(200, {"message": msg})

            elif path == "/api/plans":
                title = str(body.get("title", "")).strip()
                scope = str(body.get("scope", "week")).strip()
                if not title:
                    self._send_json(400, {"error": "'title' is required."})
                    return
                add_plan_item(scope, title, category=str(body.get("category", "personal")))
                self._send_json(201, {"status": "created"})

            elif m := re.fullmatch(r"/api/plans/(\d+)/done", path):
                complete_plan_item(int(m.group(1)))
                self._send_json(200, {"status": "done"})

            else:
                self._send_json(404, {"error": "Not found"})
        except ValueError as e:
            self._send_json(404, {"error": str(e)})
        except Exception as e:
            self._send_json(400, {"error": str(e)})


def create_server(host: str = "127.0.0.1", port: int = 8000, token: str | None = None) -> SozoHTTPServer:
    initialize_database()
    resolved_token = token if token is not None else os.getenv("SOZO_API_TOKEN")
    return SozoHTTPServer((host, port), SozoRequestHandler, api_token=resolved_token)


def start_server(host: str = "127.0.0.1", port: int = 8000, token: str | None = None):
    server = create_server(host=host, port=port, token=token)
    print(f"🌐 Sōzō JSON API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n👋 Sōzō API stopped.")
    finally:
        server.server_close()
