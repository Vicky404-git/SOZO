import datetime
from pathlib import Path
from unittest.mock import patch
import pytest
from typer.testing import CliRunner

import sozo.core.runtime as runtime
import sozo.core.database as database
import sozo.core.services as services
import sozo.cli.commands as commands
from sozo.cli.app import app
from sozo.core.kosmo import auto_schedule_tasks
from sozo.core.repos import insert_event, fetch_all_events, fetch_event_by_id, fetch_events_in_range
from sozo.cli.utils import export_mermaid_graph

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_sozo(tmp_path, monkeypatch):
    sozo_dir = tmp_path / ".sozo"
    db_path = sozo_dir / "sozo.db"
    vault_path = sozo_dir / "vault"

    monkeypatch.setattr(runtime, "SOZO_DIR", sozo_dir)
    monkeypatch.setattr(runtime, "DB_PATH", db_path)
    monkeypatch.setattr(runtime, "VAULT_PATH", vault_path)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(services, "VAULT_PATH", vault_path)
    monkeypatch.setattr(commands, "VAULT_PATH", vault_path)
    monkeypatch.setattr(services, "detect_project", lambda: None)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    database.initialize_database()
    return tmp_path


def test_add_edit_and_exact_tag_filtering():
    res = runner.invoke(
        app,
        ["add", "work", "Draft architecture", "-t", "ai,core", "-f", "arch.md", "-d", "45", "-p", "1"],
    )
    assert res.exit_code == 0

    res2 = runner.invoke(app, ["add", "work", "Send update", "-t", "email"])
    assert res2.exit_code == 0

    today = datetime.date.today().isoformat()
    ai_events = fetch_events_in_range(today, today, tag="ai")
    assert len(ai_events) == 1
    assert ai_events[0][3] == "Draft architecture"

    event_id = ai_events[0][0]
    edit_res = runner.invoke(app, ["edit", str(event_id), "-v", "Final architecture", "-d", "90", "-p", "3"])
    assert edit_res.exit_code == 0

    updated = fetch_event_by_id(event_id)
    assert updated[3] == "Final architecture"
    assert updated[8] == 90
    assert updated[10] == 3


def test_kosmo_scheduler_priority_and_midnight_rollover():
    now = datetime.datetime.now()
    # Two 240-min tasks + one 120-min task = 600 min (> 480 min workday) -> must roll to next day at 09:00
    insert_event(now.isoformat(), "work", "Low priority task", now.isoformat(), 0, "", "", None, 120, None, 3, None)
    insert_event(now.isoformat(), "work", "High priority block 1", now.isoformat(), 0, "", "", None, 240, None, 1, None)
    insert_event(now.isoformat(), "work", "High priority block 2", now.isoformat(), 0, "", "", None, 240, None, 1, None)

    scheduled = auto_schedule_tasks()
    assert len(scheduled) == 3
    assert scheduled[0][0] == "High priority block 1"
    assert scheduled[1][0] == "High priority block 2"
    assert scheduled[2][0] == "Low priority task"

    third_start = datetime.datetime.fromisoformat(scheduled[2][1])
    assert third_start.hour == 9
    assert third_start.minute == 0


def test_auto_wikilinks_and_mermaid_export(isolated_sozo):
    services.create_note("AI Council System", "ideas", ["ai"], "Initial architecture notes.")
    second_path, _ = services.create_note(
        "Weekend Build",
        "journal",
        ["dev"],
        "Planning to prototype the AI Council System over the weekend.",
    )

    body = second_path.read_text(encoding="utf-8")
    assert "[[AI Council System]]" in body

    graph = services.build_knowledge_graph()
    out_file = isolated_sozo / "graph.md"
    export_mermaid_graph(graph, filename=str(out_file))
    mermaid = out_file.read_text(encoding="utf-8")
    assert "-->" in mermaid
    assert "ai_council_system" in mermaid


def test_pattern_detection_and_mocked_ai_commands():
    day1 = (datetime.datetime.now() - datetime.timedelta(days=1)).replace(hour=10, minute=0)
    day2 = datetime.datetime.now().replace(hour=10, minute=30)
    insert_event(day1.isoformat(), "study", "Read OS chapters", day1.isoformat(), 0, "os,cs", "", None, None, None, 2, None)
    insert_event(day2.isoformat(), "study", "Finished paging lab", day2.isoformat(), 0, "os,cs", "", None, None, None, 2, None)

    patterns = services.compute_activity_patterns("week")
    assert patterns["total_events"] == 2
    assert patterns["longest_streak"] == 2
    assert patterns["peak_bucket"] == "Morning (06:00-11:59)"

    mock_events = [
        {"category": "programming", "value": "Fixed API bug", "tags": ["api"]},
        {"category": "programming", "value": "Optimized SQLite query", "tags": ["db"]},
    ]
    with patch("sozo.core.ai.parse_natural_language_events", return_value=mock_events):
        log_res = runner.invoke(app, ["log", "fixed API bug", "optimized query"])
        assert log_res.exit_code == 0

    assert len(fetch_all_events()) == 4

    with patch("sozo.cli.commands.generate_reflection", return_value="## Weekly Review\nGreat momentum."):
        ref_res = runner.invoke(app, ["reflect", "--period", "week"], input="n\n")
        assert ref_res.exit_code == 0

    standup_res = runner.invoke(app, ["standup"])
    assert standup_res.exit_code == 0
    assert "Read OS chapters" in standup_res.output


def test_nonzero_exit_codes_on_failure():
    assert runner.invoke(app, ["edit", "9999", "-v", "missing"]).exit_code != 0
    assert runner.invoke(app, ["read", "nonexistent_note_xyz"]).exit_code != 0
    assert runner.invoke(app, ["graph", "--lineage", "9999"]).exit_code != 0

def test_csv_flags_and_event_lineage():
    parent = runner.invoke(app, ["add", "project", "Design SOZO v2", "-t", "sozo,v2"])
    assert parent.exit_code == 0

    child = runner.invoke(app, ["add", "programming", "Implement multi-event log", "--relates-to", "1", "-t", "cli,ai"])
    assert child.exit_code == 0

    row = fetch_event_by_id(2)
    assert row[7] == 1
    assert set(row[5].split(",")) >= {"cli", "ai"}

    lineage = runner.invoke(app, ["graph", "--lineage", "1"])
    assert lineage.exit_code == 0
    assert "Implement multi-event log" in lineage.output


def test_kosmo_deadline_risk_flag():
    now = datetime.datetime.now()
    past_deadline = (now - datetime.timedelta(hours=1)).isoformat()
    far_deadline = (now + datetime.timedelta(days=5)).isoformat()

    insert_event(now.isoformat(), "work", "Overdue sprint task", now.isoformat(), 0, "", "", None, 60, past_deadline, 1, None)
    insert_event(now.isoformat(), "work", "Safe future task", now.isoformat(), 0, "", "", None, 60, far_deadline, 2, None)

    scheduled = auto_schedule_tasks()
    assert len(scheduled) == 2
    assert scheduled[0][2] is True
    assert scheduled[1][2] is False


def test_ingest_and_strip_thinking(isolated_sozo):
    from sozo.core.ai import _strip_thinking

    assert _strip_thinking("<think>internal chain of thought</think>\n## Clean Heading") == "## Clean Heading"

    services.create_note("Neural Network November", "project", ["ai"], "From-scratch deep learning notes.")
    raw_txt = isolated_sozo / "messy.txt"
    raw_txt.write_text("raw notes mentioning Neural Network November ideas", encoding="utf-8")

    with (
        patch("sozo.core.ai.format_notes_to_markdown", return_value="## Summary\nExplored Neural Network November."),
        patch("sozo.cli.commands.open_in_editor"),
    ):
        res = runner.invoke(app, ["ingest", str(raw_txt), "NN Study", "-c", "study", "-t", "ai,ml"])
        assert res.exit_code == 0

    vault_files = list((isolated_sozo / ".sozo" / "vault").rglob("*nn-study.md"))
    assert len(vault_files) == 1
    assert "[[Neural Network November]]" in vault_files[0].read_text(encoding="utf-8")


def test_empty_state_commands_do_not_crash():
    assert runner.invoke(app, ["standup"]).exit_code == 0
    assert runner.invoke(app, ["reflect", "--period", "week"]).exit_code == 0
    assert runner.invoke(app, ["schedule"]).exit_code == 0


def test_undo_release_exact_version_match():
    from subprocess import CompletedProcess
    from sozo.core.dev_services import undo_release

    now = datetime.datetime.now().isoformat()
    insert_event(now, "programming", "Released version v1.0", now, 0, "git,release", "", None, None, None, 2, None)
    insert_event(now, "programming", "Released version v1.0.1", now, 0, "git,release", "", None, None, None, 2, None)

    with patch("subprocess.run", return_value=CompletedProcess(args=[], returncode=0, stdout="", stderr="")):
        assert undo_release("v1.0") is True

    remaining = [e[3] for e in fetch_all_events()]
    assert "Released version v1.0" not in remaining
    assert "Released version v1.0.1" in remaining

    
def test_parent_delete_sets_child_relates_to_null_and_missing_delete_fails():
    runner.invoke(app, ["add", "project", "Parent Epic"])
    runner.invoke(app, ["add", "programming", "Child Task", "--relates-to", "1"])

    del_res = runner.invoke(app, ["delete", "1"])
    assert del_res.exit_code == 0

    child = fetch_event_by_id(2)
    assert child is not None
    assert child[7] is None

    missing_res = runner.invoke(app, ["delete", "9999"])
    assert missing_res.exit_code != 0


def test_backup_command_creates_valid_sqlite_copy(isolated_sozo):
    runner.invoke(app, ["add", "work", "Important milestone"])
    backup_file = isolated_sozo / "manual-backup.db"

    res = runner.invoke(app, ["backup", "--out", str(backup_file)])
    assert res.exit_code == 0
    assert backup_file.exists()

    import sqlite3
    with sqlite3.connect(backup_file) as conn:
        rows = conn.execute("SELECT value FROM events").fetchall()
    assert rows == [("Important milestone",)]


def test_malformed_ai_payload_rejected_without_db_writes():
    bad_payloads = [
        '{"events": [{"category": null, "value": "", "tags": "bad"}]}',
        "not json at all",
        '{"events": []}',
    ]
    for raw in bad_payloads:
        with patch("sozo.core.ai._ai", return_value=raw):
            res = runner.invoke(app, ["log", "some raw text"])
            assert res.exit_code != 0

    assert fetch_all_events() == []


def test_kosmo_does_not_mark_reminded_when_delivery_fails():
    from sozo.core.kosmo import KosmoEngine

    past = (datetime.datetime.now() - datetime.timedelta(minutes=5)).isoformat()
    insert_event(past, "work", "Due alert", past, 1, "", "", None, None, None, 2, None)

    engine = KosmoEngine()
    with patch.object(engine, "send_nudge", return_value=False):
        engine.check_due_events()

    assert database.get_connection().execute("SELECT reminded FROM events WHERE id = 1").fetchone()[0] == 0

    with patch.object(engine, "send_nudge", return_value=True):
        engine.check_due_events()

    assert database.get_connection().execute("SELECT reminded FROM events WHERE id = 1").fetchone()[0] == 1
