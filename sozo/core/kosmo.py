# sozo/core/kosmo.py
# Kosmo — Temporal orchestration engine for Sōzō
# Handles: reminders, scheduling, DaemonV bridge

import datetime
import fcntl
import shutil
import signal
import socket
import subprocess
import sys
import time

from sozo.core.database import get_connection
from sozo.core.repos import (
    _run_query,
    delete_reminder,
    fetch_reminder_by_id,
    insert_reminder,
    update_reminder_due,
)
from sozo.core.runtime import SOZO_DIR

DAEMONV_HOST = "localhost"
DAEMONV_PORT = 9333

# Default working hours (configurable later)
START_HOUR = 9
END_HOUR = 17

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _send_notify_send(message: str) -> bool:
    if not shutil.which("notify-send"):
        return False
    try:
        res = subprocess.run(
            ["notify-send", "Sōzō Reminder", message],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# =========================================================
# DAEMONV BRIDGE
# =========================================================

def _daemonv_running() -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect((DAEMONV_HOST, DAEMONV_PORT))
            return True
    except OSError:
        return False


def _send_to_daemonv(message: str) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect((DAEMONV_HOST, DAEMONV_PORT))
            s.sendall(f"NOTIFY {message}\n".encode("utf-8"))
            response = s.recv(1024).decode("utf-8")
            return "Notification sent." in response
    except (ConnectionRefusedError, TimeoutError, OSError):
        return False


# =========================================================
# REMINDERS (ONCE + RECURRING)
# =========================================================

def _step_recurrence(dt: datetime.datetime, recurrence: str) -> datetime.datetime:
    rec = recurrence.strip().lower()
    if rec == "daily":
        return dt + datetime.timedelta(days=1)
    if rec == "weekly":
        return dt + datetime.timedelta(weeks=1)
    if rec == "monthly":
        month = dt.month % 12 + 1
        year = dt.year + (1 if dt.month == 12 else 0)
        return dt.replace(year=year, month=month, day=min(dt.day, 28))
    days = sorted(WEEKDAYS[d.strip()] for d in rec.split(",") if d.strip() in WEEKDAYS)
    if days:
        for offset in range(1, 8):
            cand = dt + datetime.timedelta(days=offset)
            if cand.weekday() in days:
                return cand
    return dt + datetime.timedelta(days=1)


def next_due_timestamp(
    due_dt: datetime.datetime,
    recurrence: str,
    now: datetime.datetime | None = None,
) -> datetime.datetime:
    now = now or datetime.datetime.now()
    nxt = _step_recurrence(due_dt, recurrence)
    while nxt <= now:
        nxt = _step_recurrence(nxt, recurrence)
    return nxt


def create_reminder(
    title: str,
    due_at: datetime.datetime,
    category: str = "personal",
    recurrence: str | None = None,
):
    kind = "recurring" if recurrence else "once"
    auto_delete = 0 if recurrence else 1
    insert_reminder(
        title.strip(),
        category.strip().lower(),
        kind,
        due_at.isoformat(timespec="minutes"),
        recurrence.strip().lower() if recurrence else None,
        auto_delete,
        datetime.datetime.now().isoformat(timespec="seconds"),
    )


def ack_reminder(reminder_id: int) -> str:
    row = fetch_reminder_by_id(reminder_id)
    if not row:
        raise ValueError(f"Reminder #{reminder_id} not found.")
    _, title, _, kind, due_at_str, recurrence, auto_delete = row
    if kind == "once" or auto_delete:
        delete_reminder(reminder_id)
        return f"Completed & deleted: {title}"
    nxt = next_due_timestamp(datetime.datetime.fromisoformat(due_at_str), recurrence or "daily")
    update_reminder_due(reminder_id, nxt.isoformat(timespec="minutes"))
    return f"Rescheduled '{title}' → {nxt.strftime('%a %Y-%m-%d %H:%M')}"


# =========================================================
# SCHEDULER
# =========================================================

def _get_next_valid_time(current_time: datetime.datetime) -> datetime.datetime:
    """Push time into the next valid working window."""
    if current_time.hour >= END_HOUR:
        next_day = current_time + datetime.timedelta(days=1)
        return next_day.replace(hour=START_HOUR, minute=0, second=0, microsecond=0)
    elif current_time.hour < START_HOUR:
        return current_time.replace(hour=START_HOUR, minute=0, second=0, microsecond=0)
    return current_time


def auto_schedule_tasks() -> list:
    """
    Find all unscheduled tasks with a duration and slot them
    sequentially into working hours (9-5).
    Returns list of (value, scheduled_start_iso, deadline_warning).
    """
    pending = _run_query(
        """SELECT id, value, duration, deadline, priority
           FROM events
           WHERE duration IS NOT NULL AND scheduled_start IS NULL
           ORDER BY priority ASC, id ASC""",
        fetch_all=True,
    )

    if not pending:
        return []

    now = datetime.datetime.now()

    last_scheduled = _run_query(
        """SELECT scheduled_start, duration FROM events
           WHERE scheduled_start >= ?
           ORDER BY scheduled_start DESC LIMIT 1""",
        (now.isoformat(),),
        fetch_one=True,
    )

    if last_scheduled and last_scheduled[0]:
        last_start = datetime.datetime.fromisoformat(last_scheduled[0])
        current_slot = last_start + datetime.timedelta(minutes=last_scheduled[1])
    else:
        current_slot = now

    current_slot = _get_next_valid_time(current_slot)
    max_workday_minutes = (END_HOUR - START_HOUR) * 60

    results = []

    for task in pending:
        task_id, value, duration, deadline_str, priority = task

        day_end = current_slot.replace(hour=END_HOUR, minute=0, second=0, microsecond=0)
        end_slot = current_slot + datetime.timedelta(minutes=duration)

        if duration <= max_workday_minutes and end_slot > day_end:
            current_slot = _get_next_valid_time(day_end)
        elif duration > max_workday_minutes and current_slot.hour > START_HOUR:
            current_slot = _get_next_valid_time(day_end)

        start_iso = current_slot.isoformat()

        _run_query(
            "UPDATE events SET scheduled_start = ? WHERE id = ?",
            (start_iso, task_id),
            commit=True,
        )

        warning = False
        if deadline_str:
            try:
                deadline_dt = datetime.datetime.fromisoformat(deadline_str)
                if current_slot + datetime.timedelta(minutes=duration) > deadline_dt:
                    warning = True
            except ValueError:
                pass

        results.append((value, start_iso, warning))

        current_slot = _get_next_valid_time(
            current_slot + datetime.timedelta(minutes=duration)
        )

    return results


# =========================================================
# KOSMO ENGINE
# =========================================================

class KosmoEngine:
    """
    Temporal orchestration engine for Sōzō.
    Bridges the SOZO timeline with DaemonV notifications.
    """

    def __init__(self, interval: int = 30):
        self.interval = interval

    def run(self):
        signal.signal(signal.SIGINT, self._shutdown)
        SOZO_DIR.mkdir(parents=True, exist_ok=True)
        lock_file = open(SOZO_DIR / "kosmo.lock", "w")
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another Kosmo instance is already running.")
            sys.exit(1)

        status = "DaemonV connected" if _daemonv_running() else "notify-send/terminal mode"
        print(f"🌌 Kosmo awakened ({status})")

        try:
            while True:
                self.check_due_events()
                time.sleep(self.interval)
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()

    def check_due_events(self):
        """Fire reminders for due `reminders` rows AND legacy `events` rows."""
        conn = get_connection()
        try:
            cursor = conn.cursor()
            now_dt = datetime.datetime.now()
            now_iso = now_dt.isoformat()
            now_min = now_dt.isoformat(timespec="minutes")

            # 1. Dedicated `reminders` table (once -> auto-delete, recurring -> advance due_at)
            cursor.execute(
                """
                SELECT id, title, category, kind, due_at, recurrence, auto_delete
                FROM reminders
                WHERE due_at <= ?
                ORDER BY due_at ASC
                """,
                (now_min,),
            )
            due_reminders = cursor.fetchall()

            for rem_id, title, category, kind, due_at_str, recurrence, auto_delete in due_reminders:
                if self.send_nudge(f"{category} → {title}"):
                    with conn:
                        if kind == "once" or auto_delete:
                            conn.execute("DELETE FROM reminders WHERE id = ?", (rem_id,))
                        else:
                            nxt = next_due_timestamp(
                                datetime.datetime.fromisoformat(due_at_str),
                                recurrence or "daily",
                                now_dt,
                            )
                            conn.execute(
                                "UPDATE reminders SET due_at = ? WHERE id = ?",
                                (nxt.isoformat(timespec="minutes"), rem_id),
                            )

            # 2. Legacy `events` table reminders & scheduled tasks
            cursor.execute(
                """
                SELECT id, category, value
                FROM events
                WHERE (
                    (timestamp <= ? AND remind = 1)
                    OR
                    (scheduled_start <= ? AND scheduled_start IS NOT NULL)
                )
                AND reminded = 0
                """,
                (now_iso, now_iso),
            )
            due_events = cursor.fetchall()

            for event_id, category, value in due_events:
                message = f"{category} → {value}"
                if self.send_nudge(message):
                    with conn:
                        conn.execute("UPDATE events SET reminded = 1 WHERE id = ?", (event_id,))
        finally:
            conn.close()

    def send_nudge(self, message: str) -> bool:
        """Send via DaemonV, then notify-send, then interactive terminal."""
        if _send_to_daemonv(message):
            print(f"✨ DaemonV: {message}")
            return True
        if _send_notify_send(message):
            print(f"🔔 Desktop: {message}")
            return True
        if sys.stdout.isatty():
            print(f"🔔 Reminder: {message}")
            return True
        return False

    def _shutdown(self, signum, frame):
        print("\n👋 Kosmo entering silence.")
        sys.exit(0)


# =========================================================
# ENTRYPOINTS
# =========================================================

def start_kosmo(interval: int = 30):
    """Called by: sozo kosmo"""
    KosmoEngine(interval).run()
