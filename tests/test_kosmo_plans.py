import datetime
import pytest

import sozo.core.database as db
from sozo.core.kosmo import (
    KosmoEngine,
    ack_reminder,
    create_reminder,
    next_due_timestamp,
)
from sozo.core.plans import (
    add_plan_item,
    complete_plan_item,
    get_plan_items,
    period_key,
)
from sozo.core.repos import fetch_reminders


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_sozo.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    monkeypatch.setattr(db, "SOZO_DIR", tmp_path)
    db.initialize_database()
    return test_db


def test_once_reminder_auto_deletes_on_ack(isolated_db):
    due = datetime.datetime.now() + datetime.timedelta(hours=2)
    create_reminder("Pay hostel rent", due, category="personal")

    rows = fetch_reminders()
    assert len(rows) == 1
    rem_id, title, cat, kind, _, recurrence, auto_delete = rows[0]
    assert title == "Pay hostel rent"
    assert cat == "personal"
    assert kind == "once"
    assert recurrence is None
    assert auto_delete == 1

    msg = ack_reminder(rem_id)
    assert "Completed & deleted" in msg
    assert fetch_reminders() == []


def test_recurring_reminder_advances_on_ack(isolated_db):
    due = datetime.datetime.now() + datetime.timedelta(hours=1)
    create_reminder("Weekly review", due, category="personal", recurrence="weekly")

    rows = fetch_reminders()
    assert len(rows) == 1
    rem_id, _, _, kind, due_str, recurrence, auto_delete = rows[0]
    assert kind == "recurring"
    assert recurrence == "weekly"
    assert auto_delete == 0

    ack_reminder(rem_id)
    updated = fetch_reminders()
    assert len(updated) == 1
    old_dt = datetime.datetime.fromisoformat(due_str)
    new_dt = datetime.datetime.fromisoformat(updated[0][4])
    assert new_dt == old_dt + datetime.timedelta(weeks=1)


def test_weekday_recurrence_rollover():
    # Monday 2027-01-04 -> next in "wed,fri" should be Wednesday 2027-01-06
    mon = datetime.datetime(2027, 1, 4, 9, 0)
    nxt = next_due_timestamp(mon, "wed,fri", now=mon)
    assert nxt == datetime.datetime(2027, 1, 6, 9, 0)


def test_kosmo_engine_fires_and_cleans_due_reminders(isolated_db, monkeypatch):
    past_due = datetime.datetime.now() - datetime.timedelta(minutes=10)
    create_reminder("One-off task", past_due, category="task")
    create_reminder("Daily habit", past_due, category="health", recurrence="daily")

    nudges = []
    engine = KosmoEngine()
    monkeypatch.setattr(engine, "send_nudge", lambda msg: nudges.append(msg) or True)

    engine.check_due_events()

    assert len(nudges) == 2
    remaining = fetch_reminders()
    # One-off deleted; daily habit rescheduled into the future
    assert len(remaining) == 1
    assert remaining[0][1] == "Daily habit"
    assert datetime.datetime.fromisoformat(remaining[0][4]) > datetime.datetime.now()


def test_week_and_month_plans_lifecycle(isolated_db):
    add_plan_item("week", "Ship v2.0.0", "programming")
    add_plan_item("month", "Track non-coding habits", "personal")

    week_items = get_plan_items("week")
    month_items = get_plan_items("month")

    assert len(week_items) == 1
    assert week_items[0][1] == "Ship v2.0.0"
    assert week_items[0][3] == 0

    assert len(month_items) == 1
    assert month_items[0][1] == "Track non-coding habits"

    complete_plan_item(week_items[0][0])
    assert get_plan_items("week")[0][3] == 1

    with pytest.raises(ValueError):
        complete_plan_item(99999)

    with pytest.raises(ValueError):
        period_key("year")
