import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from sozo.core.runtime import DB_PATH, SOZO_DIR


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def backup_database(destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as src, sqlite3.connect(destination) as dst:
        src.backup(dst)
    return destination


def initialize_database():
    db_existed = DB_PATH.exists()
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            category TEXT NOT NULL,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL,
            remind INTEGER DEFAULT 0,
            reminded INTEGER DEFAULT 0
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'personal',
            kind TEXT NOT NULL CHECK(kind IN ('once', 'recurring')),
            due_at TEXT NOT NULL,
            recurrence TEXT DEFAULT NULL,
            auto_delete INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT NOT NULL CHECK(scope IN ('week', 'month')),
            period_key TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'personal',
            done INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("PRAGMA table_info(events)")
    columns = [col[1] for col in cursor.fetchall()]

    pending_migrations = []
    if "tags" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN tags TEXT DEFAULT ''")
    if "files" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN files TEXT DEFAULT ''")
    if "relates_to" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN relates_to INTEGER DEFAULT NULL")
    if "duration" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN duration INTEGER DEFAULT NULL")
    if "deadline" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN deadline TEXT DEFAULT NULL")
    if "priority" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN priority INTEGER DEFAULT 2")
    if "scheduled_start" not in columns:
        pending_migrations.append("ALTER TABLE events ADD COLUMN scheduled_start TEXT DEFAULT NULL")

    if pending_migrations:
        if db_existed:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup_path = SOZO_DIR / "backups" / f"pre-migration-{stamp}.db"
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(backup_path) as dst:
                conn.backup(dst)

        for sql in pending_migrations:
            cursor.execute(sql)

    conn.commit()
    conn.close()
