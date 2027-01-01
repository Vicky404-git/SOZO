# sozo/core/sync.py

import fcntl
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from sozo.core.database import backup_database, initialize_database
from sozo.core.runtime import DB_PATH, SOZO_DIR, VAULT_PATH

SYNC_REPO = SOZO_DIR / "sync-repo"
SYNC_LOCK = SOZO_DIR / "sync.lock"


def _run_git(*args: str, timeout: int = 15) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-C", str(SYNC_REPO), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def get_sync_username() -> str:
    env_user = (os.environ.get("SOZO_CLOUD_USER") or os.environ.get("SOZO_USER") or "").strip().lower()
    if env_user:
        return env_user
    auth_db = SYNC_REPO / "auth.db"
    if auth_db.exists():
        with sqlite3.connect(str(auth_db)) as conn:
            row = conn.execute("SELECT username FROM users LIMIT 1").fetchone()
            if row and row[0]:
                return row[0]
    return "vicky"


def _clear_wal_files(db_path: Path):
    for ext in ("-wal", "-shm"):
        sidecar = Path(str(db_path) + ext)
        if sidecar.exists():
            sidecar.unlink()


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def merge_remote_db(local_path: Path, remote_path: Path) -> dict[str, int]:
    """Merge events, reminders, and plans from `remote_path` into `local_path`."""
    counts = {"events": 0, "reminders": 0, "plans": 0}
    if not remote_path.exists() or remote_path.stat().st_size == 0 or not local_path.exists():
        return counts

    lconn = sqlite3.connect(str(local_path), timeout=5.0)
    rconn = sqlite3.connect(str(remote_path), timeout=5.0)
    try:
        # 1. Events
        if _table_exists(rconn, "events") and _table_exists(lconn, "events"):
            l_cols = [r[1] for r in lconn.execute("PRAGMA table_info(events)").fetchall() if r[1] != "id"]
            r_cols = {r[1] for r in rconn.execute("PRAGMA table_info(events)").fetchall()}
            shared = [c for c in l_cols if c in r_cols]
            if {"timestamp", "category", "value"}.issubset(shared):
                col_list = ", ".join(shared)
                placeholders = ", ".join("?" for _ in shared)
                existing = set(lconn.execute("SELECT timestamp, category, value FROM events").fetchall())
                ts_i, cat_i, val_i = shared.index("timestamp"), shared.index("category"), shared.index("value")
                for row in rconn.execute(f"SELECT {col_list} FROM events").fetchall():
                    key = (row[ts_i], row[cat_i], row[val_i])
                    if key not in existing:
                        lconn.execute(f"INSERT INTO events ({col_list}) VALUES ({placeholders})", row)
                        existing.add(key)
                        counts["events"] += 1

        # 2. Reminders
        if _table_exists(rconn, "reminders") and _table_exists(lconn, "reminders"):
            existing_rems = set(lconn.execute("SELECT title, kind, due_at FROM reminders").fetchall())
            for row in rconn.execute(
                "SELECT title, category, kind, due_at, recurrence, auto_delete, created_at FROM reminders"
            ).fetchall():
                key = (row[0], row[2], row[3])
                if key not in existing_rems:
                    lconn.execute(
                        """INSERT INTO reminders (title, category, kind, due_at, recurrence, auto_delete, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        row,
                    )
                    existing_rems.add(key)
                    counts["reminders"] += 1

        # 3. Plans (also propagates completed status)
        if _table_exists(rconn, "plans") and _table_exists(lconn, "plans"):
            existing_plans = {
                (r[0], r[1], r[2]): (r[3], r[4])
                for r in lconn.execute("SELECT scope, period_key, title, id, done FROM plans").fetchall()
            }
            for scope, pkey, title, cat, done, created_at in rconn.execute(
                "SELECT scope, period_key, title, category, done, created_at FROM plans"
            ).fetchall():
                key = (scope, pkey, title)
                if key not in existing_plans:
                    lconn.execute(
                        """INSERT INTO plans (scope, period_key, title, category, done, created_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (scope, pkey, title, cat, done, created_at),
                    )
                    counts["plans"] += 1
                elif done and not existing_plans[key][1]:
                    lconn.execute("UPDATE plans SET done = 1 WHERE id = ?", (existing_plans[key][0],))
                    counts["plans"] += 1

        if any(counts.values()):
            lconn.commit()
        return counts
    finally:
        rconn.close()
        lconn.close()


def _sync_vault_newer(src: Path, dst: Path):
    if not src.exists():
        return
    for item in src.rglob("*"):
        if ".git" in item.parts or not item.is_file():
            continue
        target = dst / item.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or item.stat().st_mtime > target.stat().st_mtime:
            shutil.copy2(item, target)


def sync_cloud(quiet: bool = False) -> tuple[bool, str]:
    """Two-way SQLite + Vault sync via ~/.sozo/sync-repo. Safe when offline."""
    if not (SYNC_REPO / ".git").exists():
        return False, "[sozo-sync] Sync repo not found at ~/.sozo/sync-repo"

    SOZO_DIR.mkdir(parents=True, exist_ok=True)
    initialize_database()

    lock_fp = open(SYNC_LOCK, "w")
    try:
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True, "[sozo-sync] Sync already in progress."

    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            username = get_sync_username()
            remote_db_in_repo = SYNC_REPO / "users" / f"{username}.db"
            is_symlinked = DB_PATH.exists() and remote_db_in_repo.exists() and (
                DB_PATH.resolve() == remote_db_in_repo.resolve()
            )

            local_snapshot = tmp_dir / "local_before.db"
            if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
                backup_database(local_snapshot)

            ahead = _run_git("rev-list", "@{u}..HEAD", "--count")
            if ahead.returncode == 0 and ahead.stdout.strip().isdigit() and int(ahead.stdout.strip()) > 0:
                _run_git("reset", "--hard", "@{u}")
            else:
                _run_git("checkout", "--", ".")

            try:
                pull = _run_git("pull", "--rebase", timeout=15)
            except subprocess.TimeoutExpired:
                return False, "[sozo-sync] Offline (git pull timed out); local changes kept."

            if pull.returncode != 0:
                return False, f"[sozo-sync] Offline or pull failed; local changes kept ({pull.stderr.strip()})"

            username = get_sync_username()
            remote_db_in_repo = SYNC_REPO / "users" / f"{username}.db"
            remote_copy = tmp_dir / "remote_after.db"
            if remote_db_in_repo.exists() and remote_db_in_repo.stat().st_size > 0:
                shutil.copy2(remote_db_in_repo, remote_copy)

            if is_symlinked and local_snapshot.exists():
                _clear_wal_files(DB_PATH)
                shutil.copy2(local_snapshot, DB_PATH)

            merged = merge_remote_db(DB_PATH, remote_copy)

            remote_db_in_repo.parent.mkdir(parents=True, exist_ok=True)
            if not is_symlinked:
                _clear_wal_files(remote_db_in_repo)
                backup_database(remote_db_in_repo)
            else:
                clean_out = tmp_dir / "clean.db"
                backup_database(clean_out)
                _clear_wal_files(DB_PATH)
                shutil.copy2(clean_out, DB_PATH)

            remote_vault = SYNC_REPO / "users" / username / "vault"
            VAULT_PATH.mkdir(parents=True, exist_ok=True)
            remote_vault.mkdir(parents=True, exist_ok=True)
            _sync_vault_newer(remote_vault, VAULT_PATH)
            _sync_vault_newer(VAULT_PATH, remote_vault)

            _run_git("add", f"users/{username}.db", f"users/{username}/vault")
            diff = _run_git("diff", "--cached", "--quiet")
            pushed = False
            if diff.returncode != 0:
                _run_git(
                    "-c", "user.name=Sozo Local",
                    "-c", "user.email=local@sozo.local",
                    "commit", "-m", f"sync(local): {username}",
                )
                try:
                    push = _run_git("push", "-u", "origin", "HEAD", timeout=15)
                except subprocess.TimeoutExpired:
                    return False, "[sozo-sync] Merged locally, push timed out (offline)."
                if push.returncode != 0:
                    return False, f"[sozo-sync] Merged locally, push failed (offline): {push.stderr.strip()}"
                pushed = True

            parts = []
            if any(merged.values()):
                parts.append(
                    f"pulled {merged['events']} event(s), {merged['reminders']} reminder(s), {merged['plans']} plan(s)"
                )
            if pushed:
                parts.append("pushed local DB to cloud")
            summary = ", ".join(parts) if parts else "already up to date"
            return True, f"[sozo-sync] {summary}"
    finally:
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_UN)
        lock_fp.close()


def trigger_background_sync():
    """Spawn detached `sozo sync --quiet` so CLI commands return immediately."""
    if os.getenv("SOZO_SYNC_IN_PROGRESS") == "1" or not (SYNC_REPO / ".git").exists():
        return
    env = os.environ.copy()
    env["SOZO_SYNC_IN_PROGRESS"] = "1"
    subprocess.Popen(
        [sys.executable, "-m", "sozo.main", "sync", "--quiet"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
