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

    with patch("sozo.core.ai.generate_reflection", return_value="## Weekly Review\nGreat momentum."):
        ref_res = runner.invoke(app, ["reflect", "--period", "week"], input="n\n")
        assert ref_res.exit_code == 0

    standup_res = runner.invoke(app, ["standup"])
    assert standup_res.exit_code == 0
    assert "Read OS chapters" in standup_res.output


def test_nonzero_exit_codes_on_failure():
    assert runner.invoke(app, ["edit", "9999", "-v", "missing"]).exit_code != 0
    assert runner.invoke(app, ["read", "nonexistent_note_xyz"]).exit_code != 0
    assert runner.invoke(app, ["graph", "--lineage", "9999"]).exit_code != 0
