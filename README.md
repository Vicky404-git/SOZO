# Sōzō — Thought → Structure

> A local-first CLI system for capturing meaningful events, connecting ideas, and building a searchable timeline of work and thought.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Interface](https://img.shields.io/badge/interface-CLI-grey.svg)]()

Sōzō (創造) is about turning raw activity and thoughts into structure. It is built around a simple idea: **capture what matters as events, then make those events useful through search, timelines, notes, and relationships.**

Sōzō is not intended to be another page-based productivity suite. Its primary interface is the terminal, and its data is stored locally.

## What it does

- **Event timeline** — record actions with categories, timestamps, tags, file references, and links to related events.
- **Natural-language logging** — use an AI model to turn a sentence into a structured event.
- **Markdown vault** — create, read, edit, search, and connect notes with `[[wikilinks]]`.
- **Knowledge tools** — search notes, explore concepts, inspect note links, and view event lineage.
- **Task scheduling** — assign durations, priorities, and deadlines, then generate a schedule.
- **Kosmo reminders** — watch for due reminders and scheduled tasks.
- **Developer workflows** — generate commit messages, commit staged changes, push, and create Git tags/releases.
- **Exports and reviews** — export the event timeline to Markdown and generate AI reflections.

## Quick start

### Requirements

- Python 3.10 or newer
- Git for the developer Git commands
- A Groq API key for AI-powered commands

### Install from source

```bash
git clone https://github.com/Vicky404-git/SOZO.git
cd SOZO

python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate

python -m pip install -e .
```

If the repository provides a `requirements.txt` and you prefer installing from it, use `python -m pip install -r requirements.txt` before installing the project.

### Configure AI

Set `GROQ_API_KEY` in the `.env` file at the repository root:

```env
GROQ_API_KEY=your_groq_api_key
```

Core event storage, browsing, editing, searching, and Markdown export use the local database and do not require an AI request. AI-powered features such as `log`, `ingest`, `reflect`, automatic commit messages, release notes, and documentation sync require a working Groq API key.

### First commands

```bash
sozo add learning "Started studying operating systems" -t systems
sozo list
sozo timeline week
sozo search operating
sozo stats
```

## Documentation

| Guide | Audience | Contents |
|---|---|---|
| [Normal user manual](docs/normal/MANUAL.md) | Everyday users | Events, notes, search, scheduling, reminders, exports |
| [Normal examples](docs/normal/EXAMPLES.md) | Everyday users | Practical day-to-day workflows |
| [Developer manual](docs/devs/MANUAL.md) | Contributors and developers | Architecture, Git commands, releases, tests, AI and docs sync |
| [Developer examples](docs/devs/EXAMPLES.md) | Contributors and developers | Example development and release workflows |

## Where data lives

Sōzō stores its application data under:

```text
~/.sozo/
├── sozo.db
└── vault/
```

- `sozo.db` is the SQLite event database.
- `vault/` contains Markdown notes, grouped into subfolders based on tags.
- The Groq key is read from the repository-root `.env` file by the current implementation.

Back up `~/.sozo/` before making manual changes to the database or vault.

## Project architecture

```text
CLI (Typer)
   │
   ▼
Commands
   │
   ▼
Core services ───── AI integration (Groq)
   │
   ▼
Repositories
   │
   ▼
SQLite database

Markdown vault ─── local files under ~/.sozo/vault/
Kosmo ──────────── reminder and scheduling loop
Git workflows ──── subprocess calls to the local Git executable
```

The core workflow is local-first. AI is an optional capability layered on top of local data; it is not the storage layer.

## Current implementation notes

- The package currently declares Python `>=3.10`.
- The CLI entry point is `sozo`.
- The current AI integration uses Groq.
- `sozo docs --sync` currently targets the root `README.md`; it does not sync every manual or example file.
- The Telegram bridge command exists in the current source, but it is an optional/adjacent workflow and may require its Telegram dependency and configuration.

## Contributing

Start with the [developer manual](docs/devs/MANUAL.md). Before submitting a change:

1. Run the test suite.
2. Exercise the affected CLI command with `sozo <command> --help`.
3. Check that local data remains readable and existing workflows still work.
4. Update the relevant user or developer documentation.

## License

MIT. See [LICENSE](LICENSE).
