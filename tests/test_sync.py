import datetime
import sqlite3
import sozo.core.database as db
from sozo.core.sync import merge_remote_db


def test_merge_remote_db_merges_events_reminders_and_plans(tmp_path, monkeypatch):
    local_db = tmp_path / "local.db"
    remote_db = tmp_path / "remote.db"

    for path in (local_db, remote_db):
        monkeypatch.setattr(db, "DB_PATH", path)
        monkeypatch.setattr(db, "SOZO_DIR", tmp_path)
        db.initialize_database()

    now = datetime.datetime.now().isoformat(timespec="seconds")
    due = (datetime.datetime.now() + datetime.timedelta(hours=2)).isoformat(timespec="minutes")

    with sqlite3.connect(str(local_db)) as lconn:
        lconn.execute(
            "INSERT INTO events (timestamp, category, value, created_at) VALUES (?, ?, ?, ?)",
            (now, "programming", "Local commit", now),
        )
        lconn.execute(
            "INSERT INTO plans (scope, period_key, title, category, done, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            ("week", "2027-W01", "Shared goal", "personal", now),
        )

    with sqlite3.connect(str(remote_db)) as rconn:
        rconn.execute(
            "INSERT INTO events (timestamp, category, value, created_at) VALUES (?, ?, ?, ?)",
            (now, "programming", "Local commit", now),
        )
        rconn.execute(
            "INSERT INTO events (timestamp, category, value, created_at) VALUES (?, ?, ?, ?)",
            (now, "health", "Phone workout log", now),
        )
        rconn.execute(
            "INSERT INTO reminders (title, category, kind, due_at, recurrence, auto_delete, created_at) VALUES (?, ?, ?, ?, NULL, 1, ?)",
            ("Phone reminder", "personal", "once", due, now),
        )
        rconn.execute(
            "INSERT INTO plans (scope, period_key, title, category, done, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            ("week", "2027-W01", "Shared goal", "personal", now),
        )

    counts = merge_remote_db(local_db, remote_db)
    assert counts == {"events": 1, "reminders": 1, "plans": 1}

    with sqlite3.connect(str(local_db)) as lconn:
        assert lconn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
        assert lconn.execute("SELECT title FROM reminders").fetchone()[0] == "Phone reminder"
        assert lconn.execute("SELECT done FROM plans WHERE title = 'Shared goal'").fetchone()[0] == 1
