import datetime
from collections import defaultdict
from pathlib import Path
import click
import typer
from rich import print
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from sozo.core.ai import generate_reflection
from sozo.core.kosmo import auto_schedule_tasks, start_kosmo
from sozo.core.runtime import VAULT_PATH
from sozo.core.services import (
    add_event, edit_event, list_events, remove_event, show_today,
    search_events, get_stats, export_to_md, search_vault,
    build_concept, get_file_history, get_timeline, create_note,
    ingest_raw_file, build_knowledge_graph, log_natural_events,
    get_standup_events, compute_activity_patterns,
)
from sozo.cli.utils import (
    display_events, display_stats, display_timeline,
    display_graph, display_dashboard, open_in_editor,
    display_concept, export_mermaid_graph, console,
)


def _get_note_path(filename: str) -> Path:
    """Helper to find a note in the vault safely (case-insensitive)."""
    needle = filename.lower()
    found = sorted(p for p in VAULT_PATH.rglob("*.md") if needle in p.name.lower())
    if not found:
        print(f"[red]Could not find any note matching '{filename}'[/red]")
        raise typer.Exit(code=1)
    return found[0]


def _split_csv_args(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    out = []
    for item in values:
        out.extend(part.strip() for part in item.split(",") if part.strip())
    return out


def register_commands(app: typer.Typer):

    @app.command()
    def bridge(platform: str = "telegram"):
        """Launch the messaging intake bridge for remote management."""
        if platform == "telegram":
            try:
                from sozo.core.bridge import start_bridge
                start_bridge()
            except Exception as e:
                print(f"[red]Bridge Error:[/red] {e}")
                raise typer.Exit(code=1)
        else:
            print(f"[yellow]Platform '{platform}' is not supported yet.[/yellow]")
            raise typer.Exit(code=1)

    @app.command()
    def add(
        category: str,
        value: list[str],
        at: str = typer.Option(None, "--at"),
        remind: bool = typer.Option(False, "--remind"),
        tags: list[str] = typer.Option(None, "--tags", "-t"),
        files: list[str] = typer.Option(None, "--files", "-f"),
        relates_to: int = typer.Option(None, "--relates-to"),
        duration: int = typer.Option(None, "--duration", "-d", help="Task duration in minutes"),
        deadline: str = typer.Option(None, "--deadline", help="Strict deadline for the task"),
        priority: int = typer.Option(2, "--priority", "-p", help="Priority: 1=High, 2=Medium, 3=Low"),
    ):
        """Manually add a structured event."""
        full_value = " ".join(value)
        parsed_tags = _split_csv_args(tags)
        parsed_files = _split_csv_args(files)
        try:
            final_tags = add_event(
                category, full_value, at, remind, parsed_tags, parsed_files,
                relates_to, duration, deadline, priority
            )

            tag_str = f" [cyan]#{', #'.join(final_tags)}[/cyan]" if final_tags else ""
            file_str = f" 📎 [dim]{', '.join(parsed_files)}[/dim]" if parsed_files else ""
            rel_str = f" 🔗 [magenta]Linked to #{relates_to}[/magenta]" if relates_to else ""
            dur_str = f" ⏳ [yellow]{duration}m[/yellow]" if duration else ""
            pri_str = f" ⚡ [red]P{priority}[/red]" if priority != 2 else ""

            print(f"[green]✔ Saved:[/green] {category} → {full_value}{tag_str}{file_str}{rel_str}{dur_str}{pri_str}")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def edit(
        event_id: int,
        category: str = typer.Option(None, "--category", "-c"),
        value: str = typer.Option(None, "--value", "-v"),
        tags: list[str] = typer.Option(None, "--tags", "-t"),
        files: list[str] = typer.Option(None, "--files", "-f"),
        relates_to: int = typer.Option(None, "--relates-to"),
        duration: int = typer.Option(None, "--duration", "-d", help="Task duration in minutes"),
        deadline: str = typer.Option(None, "--deadline", help="Strict deadline for the task"),
        priority: int = typer.Option(None, "--priority", "-p", help="Priority: 1=High, 2=Medium, 3=Low"),
    ):
        """Edit an existing event."""
        try:
            edit_event(
                event_id,
                category=category,
                value=value,
                tags=_split_csv_args(tags),
                files=_split_csv_args(files),
                relates_to=relates_to,
                duration=duration,
                deadline=deadline,
                priority=priority,
            )
            print(f"[green]✔ Event {event_id} updated successfully![/green]")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def export(tag: str = None, out: str = typer.Option("timeline.md", "--out", "-o")):
        """Export timeline to markdown."""
        try:
            export_to_md(tag, out)
            print(f"[green]✔ Exported timeline to {out}[/green]")
        except Exception as e:
            print(f"[red]Failed to export:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command(name="list")
    def list_cmd(date: str = None):
        """List all chronological events."""
        display_events(list_events(date), "All Events")

    @app.command()
    def today():
        """View today's events."""
        display_events(show_today(), "Today's Events")

    @app.command()
    def search(query: str):
        """Search the event database."""
        display_events(search_events(query), f"Search Results for '{query}'")

    @app.command()
    def file(name: str):
        """See event history tied to a specific file."""
        display_events(get_file_history(name), f"History for '{name}'")

    @app.command()
    def stats():
        """View activity statistics."""
        display_stats(get_stats())

    @app.command()
    def delete(event_id: int):
        """Delete an event from the timeline."""
        try:
            remove_event(event_id)
            print(f"[red]✔ Event {event_id} deleted.[/red]")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def backup(out: str = typer.Option(None, "--out", "-o", help="Custom SQLite backup path")):
        """Create a consistent SQLite backup of your Sōzō database."""
        from sozo.core.database import backup_database
        from sozo.core.runtime import SOZO_DIR

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = Path(out) if out else (SOZO_DIR / "backups" / f"sozo-{stamp}.db")
        try:
            saved = backup_database(dest)
            print(f"[green]✔ Database backed up to:[/green] {saved}")
        except Exception as e:
            print(f"[red]Backup failed:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def brain(keyword: str):
        """Full-text search inside your Markdown vault notes."""
        print(f"[dim]Scanning Second Brain for '{keyword}'...[/dim]")
        results = search_vault(keyword)
        if not results:
            print(f"[yellow]No notes found containing: '{keyword}'[/yellow]")
            return
        print(f"\n[bold cyan]🧠 Second Brain Results ({len(results)} found)[/bold cyan]")
        for filename, snippet in results.items():
            highlighted = snippet.replace(keyword, f"[bold green]{keyword}[/bold green]").replace(keyword.capitalize(), f"[bold green]{keyword.capitalize()}[/bold green]")
            print(Panel(f"[dim]...{highlighted}...[/dim]", title=f"[magenta]📄 {filename}[/magenta]", title_align="left"))

    @app.command()
    def concept(keyword: str):
        """Unify notes, events, and projects under a single Concept Node."""
        data = build_concept(keyword)
        display_concept(keyword, data)

    @app.command()
    def timeline(
        period: str = typer.Argument("week", help="Time period (week/month)"),
        tag: str = typer.Option(None, "--tag", "-t", help="Filter by tag"),
    ):
        """View chronological timeline of events."""
        title_suffix = f" (#{tag})" if tag else ""
        display_timeline(get_timeline(period, tag), f"{period.capitalize()} Timeline{title_suffix}")

    @app.command()
    def dash():
        """Open your personal command center dashboard."""
        from sozo.core.plans import get_plan_items
        from sozo.core.repos import fetch_reminders

        display_dashboard(
            get_stats(),
            show_today(),
            get_timeline("week"),
            fetch_reminders()[:5],
            get_plan_items("week"),
        )

    @app.command()
    def note(
        title: str = typer.Argument(None),
        category: str = typer.Option(None, "--category", "-c"),
        tags: list[str] = typer.Option(None, "--tags", "-t"),
    ):
        """Open a distraction-free notebook directly in the terminal."""
        print("[bold cyan]📝 Sōzō Notebook[/bold cyan]")
        if not title:
            title = Prompt.ask("[bold yellow]What is the title of this note?[/bold yellow]") or f"Note {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}"
        if not category:
            category = Prompt.ask("[bold yellow]Category (e.g., journal, ideas, recipe)[/bold yellow]", default="journal")
        parsed_tags = _split_csv_args(tags)
        if parsed_tags is None:
            raw_tags = Prompt.ask("[bold yellow]Tags (comma separated, or press Enter to skip)[/bold yellow]", default="")
            parsed_tags = [t.strip() for t in raw_tags.split(",") if t.strip()] if raw_tags else []

        print(f"\n[dim]Opening Editor for '{title}'...[/dim]")
        print("[cyan]Write your thoughts, save (Ctrl+S), and close the window to auto-save.[/cyan]")
        content = click.edit()

        if content is None:
            print("[yellow]Note creation cancelled.[/yellow]")
            return
        try:
            filepath, final_tags = create_note(title, category, parsed_tags, content.strip())
            tag_str = f" [cyan]#{', #'.join(final_tags)}[/cyan]" if final_tags else ""
            print(f"[green]✔ Note saved securely:[/green] {title}{tag_str}")
        except Exception as e:
            print(f"[red]Error saving note:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command(name="notes")
    def list_notes():
        """View a table of contents of all your notes."""
        table = Table(title="📚 Your Sōzō Notebooks", show_lines=True)
        table.add_column("Date Created", style="dim")
        table.add_column("Title", style="cyan")
        table.add_column("Folder/Category", style="magenta")

        notes = list(VAULT_PATH.rglob("*.md"))
        if not notes:
            print("[yellow]Your notebook is currently empty. Try 'sozo note' to write something![/yellow]")
            return
        for note_path in sorted(notes, reverse=True):
            parts = note_path.stem.split("-", 1)
            date_str = parts[0] if len(parts) > 1 else "Unknown"
            title_str = parts[1].replace("-", " ").title() if len(parts) > 1 else note_path.stem
            table.add_row(date_str, title_str, note_path.parent.name)
        console.print(table)

    @app.command()
    def read(filename: str = typer.Argument(..., help="Part of the note's title to read")):
        """Read a note directly in your terminal."""
        filepath = _get_note_path(filename)
        with open(filepath, "r", encoding="utf-8") as f:
            console.print(f"\n[dim]Reading: {filepath.name}[/dim]\n")
            console.print(Markdown(f.read()))
            print()

    @app.command()
    def rewrite(filename: str = typer.Argument(..., help="Part of the filename to edit")):
        """Open an existing vault note to edit and update it."""
        filepath = _get_note_path(filename)
        print(f"[dim]Opening {filepath.name}...[/dim]")
        with open(filepath, "r", encoding="utf-8") as f:
            new_content = click.edit(f.read())
        if new_content is not None:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(new_content)
            print(f"[green]✔ Note updated:[/green] {filepath.name}")
        else:
            print("[dim]No changes made. Note closed.[/dim]")

    @app.command()
    def ingest(
        txt_file: str,
        title: str,
        category: str = typer.Option("study", "--category", "-c"),
        tags: list[str] = typer.Option(None, "--tags", "-t"),
    ):
        """Convert messy raw text into structured Markdown using AI."""
        try:
            with console.status(f"[bold magenta]Reading {txt_file} and querying AI...[/bold magenta]", spinner="bouncingBar"):
                filepath, final_tags = ingest_raw_file(txt_file, title, category, _split_csv_args(tags))
            tag_str = f" [cyan]#{', #'.join(final_tags)}[/cyan]" if final_tags else ""
            print(f"[green]✔ AI formatting complete:[/green] {title}{tag_str}")
            open_in_editor(filepath)
        except Exception as e:
            print(f"[red]Failed to ingest file:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def graph(
        export: bool = False,
        lineage_id: int = typer.Option(None, "--lineage", "-l", help="Visualize event lineage for a specific ID"),
    ):
        """Visualize the knowledge graph of your notes or the lineage of an event."""
        from rich.tree import Tree
        from sozo.core.repos import _run_query

        if lineage_id:
            def build_tree(eid, tree):
                children = _run_query("SELECT id, category, value FROM events WHERE relates_to = ?", (eid,), fetch_all=True)
                for cid, cat, val in children:
                    branch = tree.add(f"[green]#{cid}[/green] [magenta]{cat}[/magenta]: {val}")
                    build_tree(cid, branch)

            root = _run_query("SELECT category, value FROM events WHERE id = ?", (lineage_id,), fetch_one=True)
            if not root:
                print(f"[red]Event {lineage_id} not found.[/red]")
                raise typer.Exit(code=1)

            tree = Tree(f"🪐 [bold blue]Lineage of #{lineage_id}[/bold blue] ({root[0]}: {root[1]})")
            build_tree(lineage_id, tree)
            console.print(tree)
            return

        graph_data = build_knowledge_graph()
        if export:
            export_mermaid_graph(graph_data)
        else:
            display_graph(graph_data)

    @app.command()
    def log(text: list[str]):
        """Smart log using Natural Language and AI (supports multi-event splitting)."""
        full_text = "\n".join(text) if len(text) > 1 else (text[0] if text else "")
        if not full_text.strip():
            print("[yellow]Please provide some text to log.[/yellow]")
            raise typer.Exit(code=1)
        try:
            with console.status("[bold cyan]🧠 Consulting AI to parse your log...[/bold cyan]", spinner="dots"):
                entries = log_natural_events(full_text)
            for category, value, final_tags in entries:
                tag_str = f" [cyan]#{', #'.join(final_tags)}[/cyan]" if final_tags else ""
                print(f"[green]✔ Smart Logged:[/green] {category} → {value}{tag_str}")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def reflect(period: str = typer.Option("week", "--period", "-p", help="Time period to reflect on (week/month)")):
        """AI generates a reflection note backed by computed activity patterns."""
        try:
            with console.status(f"[bold magenta]🧠 Analyzing your {period}'s timeline & patterns...[/bold magenta]", spinner="point"):
                grouped_events = get_timeline(period)
                if not grouped_events:
                    print(f"[yellow]No events found for the past {period}. Log more things![/yellow]")
                    return

                patterns = compute_activity_patterns(period)
                raw_log_text = ""
                for date_str, events in grouped_events.items():
                    raw_log_text += f"\nDate: {date_str}\n"
                    for e in events:
                        raw_log_text += f"- {e[2]}: {e[3]} ({e[5]})\n"

                reflection_md = generate_reflection(
                    raw_log_text,
                    period,
                    patterns_text=patterns["formatted_summary"],
                )

                title = f"{period.capitalize()}ly Reflection {datetime.datetime.now().strftime('%b %d')}"
                filepath, _ = create_note(title, "reflection", ["review", "reflection"], reflection_md)

            print("[green]✔ Reflection generated and saved to vault![/green]")

            if typer.confirm("Do you want to read your reflection now?"):
                open_in_editor(filepath)

        except Exception as e:
            print(f"[red]Error generating reflection:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def kosmo():
        """Start the background reminder engine."""
        start_kosmo()

    @app.command()
    def manual():
        """Open the full manual in your text editor."""
        manual_path = (
            Path(__file__).resolve().parent.parent.parent
            / "docs" / "normal" / "MANUAL.md"
        )
        if not manual_path.exists():
            print("[red]MANUAL.md not found![/red]")
            raise typer.Exit(code=1)
        print("[green]Opening MANUAL.md...[/green]")
        open_in_editor(manual_path)

    @app.command()
    def standup(date: str = typer.Option(None, "--date", "-d", help="Date for standup (defaults to yesterday)")):
        """Generate a standup summary from logged events/commits."""
        try:
            events = get_standup_events(date)
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

        if not events:
            print("[yellow]No events found for that day.[/yellow]")
            return

        grouped = defaultdict(list)
        for e in events:
            category, value, tags = e[2], e[3], e[5]
            primary_tag = tags.split(",")[0].strip() if tags else category
            grouped[primary_tag].append(value)

        print("\n[bold cyan]📋 Standup Summary[/bold cyan]\n")
        for project_or_tag, items in grouped.items():
            print(f"[bold green]{project_or_tag}[/bold green] ({len(items)}):")
            for item in items:
                print(f"  • {item}")

    @app.command()
    def schedule():
        """Run the AI Constraint Engine to slot tasks into working hours."""
        try:
            with console.status("[bold cyan]⚙️ Running Sōzō Constraint Engine...[/bold cyan]", spinner="bouncingBar"):
                results = auto_schedule_tasks()

            if not results:
                print("[green]✔ Schedule is already fully optimized. No pending tasks found.[/green]")
                return

            print("\n[bold cyan]📅 Sōzō Timetable Generated[/bold cyan]\n")

            for value, start_iso, warning in results:
                dt = datetime.datetime.fromisoformat(start_iso)
                time_str = dt.strftime('%b %d @ %I:%M %p')
                warn_str = " [red]⚠️ DEADLINE RISK[/red]" if warning else ""
                print(f"  [dim][{time_str}][/dim] [green]Slot Assigned:[/green] {value}{warn_str}")

        except Exception as e:
            print(f"[red]Scheduler Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def remind(
        title: str = typer.Argument(None, help="Reminder text (omit to list all reminders)"),
        on: str = typer.Option(None, "--on", "--in", help="When due (e.g. 'in 3 days', 'tomorrow 9am', '2027-01-10')"),
        every: str = typer.Option(None, "--every", "-e", help="Recurring: daily, weekly, monthly, or mon,wed,fri"),
        category: str = typer.Option("personal", "--category", "-c"),
    ):
        """Set a one-time (auto-deleting) or recurring reminder, or list active ones."""
        from sozo.core.kosmo import create_reminder
        from sozo.core.repos import fetch_reminders
        from sozo.core.services import parse_datetime

        if not title:
            rows = fetch_reminders()
            if not rows:
                print("[dim]No active reminders.[/dim]")
                return
            for rid, rtitle, rcat, rkind, rdue, rrec, _ in rows:
                tag = f"🔁 {rrec}" if rkind == "recurring" else "1x auto-del"
                print(f"  [cyan]#{rid}[/cyan] [{rdue}] [magenta]{rcat}[/magenta] → {rtitle} [dim]({tag})[/dim]")
            return

        due_dt = parse_datetime(on) if on else (datetime.datetime.now() + datetime.timedelta(hours=1))
        create_reminder(title, due_dt, category=category, recurrence=every)
        mode = f"recurring ({every})" if every else "once (auto-deletes)"
        print(f"[green]✔ Reminder set ({mode}):[/green] {title} @ {due_dt.strftime('%Y-%m-%d %H:%M')}")

    @app.command()
    def ack(reminder_id: int):
        """Complete a reminder (deletes one-time, bumps recurring)."""
        from sozo.core.kosmo import ack_reminder
        try:
            print(f"[green]✔ {ack_reminder(reminder_id)}[/green]")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def plan(
        scope: str = typer.Argument("week", help="'week' or 'month'"),
        title: str = typer.Argument(None, help="Goal to add (omit to view current plans)"),
        done: int = typer.Option(None, "--done", "-d", help="Mark a plan ID as completed"),
        category: str = typer.Option("personal", "--category", "-c"),
    ):
        """Manage your 1-week and 1-month focus goals."""
        from sozo.core.plans import add_plan_item, get_plan_items, complete_plan_item
        try:
            if done is not None:
                complete_plan_item(done)
                print(f"[green]✔ Plan #{done} marked done.[/green]")
                return
            if title:
                add_plan_item(scope, title, category)
                print(f"[green]✔ Added to {scope} plan:[/green] {title}")
                return
            for sc in ("week", "month"):
                items = get_plan_items(sc)
                print(f"\n[bold cyan]🎯 This {sc.capitalize()}[/bold cyan]")
                if not items:
                    print("  [dim]Nothing planned yet.[/dim]")
                for pid, ptitle, pcat, pdone in items:
                    box = "[green]✔[/green]" if pdone else "[ ]"
                    print(f"  {box} [dim]#{pid}[/dim] {ptitle} [magenta]({pcat})[/magenta]")
        except Exception as e:
            print(f"[red]Error:[/red] {e}")
            raise typer.Exit(code=1)

    @app.command()
    def sync(quiet: bool = typer.Option(False, "--quiet", "-q", help="Run silently in background")):
        """Two-way sync of local DB and vault with ~/.sozo/sync-repo."""
        from sozo.core.sync import sync_cloud

        ok, msg = sync_cloud(quiet=quiet)
        if not quiet:
            print(f"[green]{msg}[/green]" if ok else f"[yellow]{msg}[/yellow]")
