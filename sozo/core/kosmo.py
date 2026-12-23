# sozo/core/kosmo.py
# Kosmo — Temporal orchestration engine for Sōzō
# Handles: reminders, scheduling, DaemonV bridge

import socket
import signal
import sys
import time
import datetime
from sozo.core.database import get_connection
from sozo.core.repos import _run_query

DAEMONV_HOST = "localhost"
DAEMONV_PORT = 9333

# Default working hours (configurable later)
START_HOUR = 9
END_HOUR = 17

import fcntl
import shutil
import subprocess
from sozo.core.runtime import SOZO_DIR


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
        fetch_all=True
    )

    if not pending:
        return []

    now = datetime.datetime.now()

    last_scheduled = _run_query(
        """SELECT scheduled_start, duration FROM events
           WHERE scheduled_start >= ?
           ORDER BY scheduled_start DESC LIMIT 1""",
        (now.isoformat(),),
        fetch_one=True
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

        # Push to next morning if task overflows END_HOUR or rolls past midnight
        if duration <= max_workday_minutes and end_slot > day_end:
            current_slot = _get_next_valid_time(day_end)
        elif duration > max_workday_minutes and current_slot.hour > START_HOUR:
            current_slot = _get_next_valid_time(day_end)

        start_iso = current_slot.isoformat()

        _run_query(
            "UPDATE events SET scheduled_start = ? WHERE id = ?",
            (start_iso, task_id),
            commit=True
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
        """Fire reminders for due events AND auto-scheduled task prompts."""
        conn = get_connection()
        try:
            cursor = conn.cursor()
            now = datetime.datetime.now().isoformat()

            cursor.execute("""
                SELECT id, category, value
                FROM events
                WHERE (
                    (timestamp <= ? AND remind = 1)
                    OR
                    (scheduled_start <= ? AND scheduled_start IS NOT NULL)
                )
                AND reminded = 0
            """, (now, now))

            rows = cursor.fetchall()

            for event_id, category, value in rows:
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
