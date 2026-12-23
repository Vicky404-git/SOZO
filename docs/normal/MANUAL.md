# Sōzō — User Manual

Sōzō is a local-first CLI for capturing events, keeping Markdown notes, and reviewing how ideas and work connect.

Run `sozo --help` or `sozo <command> --help` for the live command help.

## 1. Events: the timeline

An event records a category, a value, and a timestamp. Optional metadata can attach tags, files, related event IDs, reminders, task duration, deadlines, and priority.

### Add an event

```bash
sozo add CATEGORY "What happened"
sozo add programming "Refactored the parser" -t python -t project-alpha
sozo add study "Review operating systems" --at "tomorrow 10am" --remind
```

Available arguments and options in the current CLI:

| Input | Meaning |
|---|---|
| `CATEGORY` | Event category |
| `VALUE...` | Event description; multiple words are joined |
| `--at TEXT` | Date/time understood by the date parser |
| `--remind` | Enable a reminder for the event |
| `--tags TEXT` | Add tags; repeat the option for multiple tags |
| `--files TEXT` | Associate file paths; repeat for multiple paths |
| `--relates-to ID` | Link this event to another event |
| `--duration MINUTES`, `-d` | Task duration in minutes |
| `--deadline TEXT` | Task deadline |
| `--priority 1|2|3`, `-p` | 1 = high, 2 = medium (default), 3 = low |

When an event is created inside a Git repository, Sōzō may automatically add the detected project directory name as a tag.

### View events

```bash
sozo list
sozo list "2026-12-23"
sozo today
sozo timeline
sozo timeline week
sozo timeline month
sozo timeline week --tag python
sozo dash
sozo stats
```

`timeline` defaults to `week`. The current implementation treats `month` as the previous 30 days and other period values as the previous 7 days.

### Search and file history

```bash
sozo search "parser"
sozo file "src/parser.py"
```

`search` searches the event database. `file` shows events associated with a matching file reference.

### Edit and delete

```bash
sozo edit 12 --value "Finished the parser refactor"
sozo edit 12 programming --value "Refactored parser and tests"
sozo delete 12
```

The edit command accepts an event ID, an optional category, `--value`/`-v`, and replacement tag/file values. Check `sozo edit --help` for the exact syntax supported by your installed version.

### Export

```bash
sozo export
sozo export --tag python
sozo export -o weekly-review.md
sozo export --tag python --out python-events.md
```

Exports the event timeline as Markdown. The default output file is `timeline.md`.

## 2. Natural-language logging (AI)

```bash
sozo log "Spent two hours debugging the API and fixed the timeout"
```

Sōzō asks the configured AI model to extract a category, a short event value, and tags. This command requires `GROQ_API_KEY`.

AI output should be reviewed like any generated content; do not treat it as guaranteed fact.

## 3. Markdown vault

Notes are stored under `~/.sozo/vault/`. Sōzō creates Markdown files with YAML frontmatter. The first tag determines the note's subfolder; notes without tags go into `general/`.

### Create and browse notes

```bash
sozo note
sozo note "Research Ideas"
sozo note "Rust Ownership" --category study --tags rust --tags systems
sozo notes
sozo read "Rust Ownership"
sozo rewrite "Rust Ownership"
```

`note` opens the configured terminal editor. Save and close the editor to create the note. If title/category/tags are omitted, the command prompts for them.

`read` and `rewrite` search by a partial filename/title match. If multiple notes match, the current implementation selects the first match.

### Ingest a text file with AI

```bash
sozo ingest raw-notes.txt "Transformer Notes"
sozo ingest raw-notes.txt "Transformer Notes" study --tags ai --tags ml
```

The command reads a local text file, asks AI to format it as Markdown, saves it to the vault, and opens the resulting note. It requires `GROQ_API_KEY`.

### Search notes and connect ideas

```bash
sozo brain "vector database"
sozo concept "Rust"
sozo graph
sozo graph --export
```

- `brain` searches Markdown note contents.
- `concept` gathers matching notes and events into a concept view.
- `graph` displays note `[[wikilinks]]`.
- `graph --export` writes a Mermaid graph to `network_graph.md`.

To link notes, include Markdown wikilinks such as `[[Rust Ownership]]` in a note.

## 4. Tasks and scheduling

Create tasks with duration, deadline, and priority:

```bash
sozo add study "Revise database indexing" --duration 60 --deadline "tomorrow 5pm" --priority 1
sozo add project "Implement search tests" --duration 90 --priority 2
sozo schedule
```

`sozo schedule` assigns start times to events that have a duration but do not yet have a scheduled start. The current scheduler uses a 9:00–17:00 working window and orders pending tasks by priority (1 is highest). Review generated slots and deadline warnings; the scheduler is a simple local constraint scheduler, not a calendar integration.

To inspect the event relationship tree:

```bash
sozo graph --lineage 12
```

This shows events whose `relates_to` field points back to the selected event, recursively.

## 5. Reminders — Kosmo

```bash
sozo kosmo
```

Kosmo runs a foreground watcher that checks for due reminders and scheduled tasks. Stop it with `Ctrl+C`.

The current implementation attempts to send notifications through DaemonV at `localhost:9333`; if that is unavailable, it prints a reminder in the terminal. For persistent background use, run it under a user service manager only after configuring the required session environment.

## 6. Reviews

```bash
sozo standup
sozo standup --date "2026-12-22"
sozo reflect
sozo reflect --period month
```

- `standup` groups events for yesterday by their first tag (or category when no tags exist). Supply `--date` to choose another date.
- `reflect` asks AI to summarize the selected recent period and saves the result as a vault note. It requires `GROQ_API_KEY`.

## 7. Configuration and data

Current data paths:

```text
~/.sozo/sozo.db
~/.sozo/vault/
```

The current runtime reads `GROQ_API_KEY` from a `.env` file at the repository root (or the process environment).

Useful help commands:

```bash
sozo --help
sozo add --help
sozo timeline --help
sozo note --help
```

## 8. Troubleshooting

| Problem | What to check |
|---|---|
| `GROQ_API_KEY missing` | Set the key in the root `.env` or exported environment |
| AI command fails | Check network access, key validity, provider availability, and model access |
| Note editor does not open | Check the editor configured for your environment |
| `sozo git` fails | Confirm Git is installed and the current directory is a Git repository |
| Reminder appears only in terminal | DaemonV may not be running or reachable on port 9333 |
| Note cannot be found | Try a shorter unique part of its filename |

Sōzō stores important data locally. Back up `~/.sozo/` regularly.
