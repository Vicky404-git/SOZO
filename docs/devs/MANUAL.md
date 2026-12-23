# Sōzō — Developer Manual

This guide describes the current implementation and the workflows exposed by the developer-oriented CLI commands.

## 1. Development setup

### Requirements

- Python 3.10+
- Git
- A Groq API key for AI-backed developer features

### Clone and install

```bash
git clone https://github.com/Vicky404-git/SOZO.git
cd SOZO

uv sync
```

If you are not using `uv`, create a virtual environment and install the project:

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
python -m pip install -e .
```

Configure `.env` at the repository root:

```env
GROQ_API_KEY=your_groq_api_key
```

Run the CLI from the environment:

```bash
uv run sozo --help
# or, inside the activated environment:
sozo --help
```

## 2. Repository layout

```text
sozo/
├── main.py
├── cli/
│   ├── app.py
│   ├── commands.py
│   ├── devs.py
│   └── utils.py
└── core/
    ├── ai.py
    ├── bridge.py
    ├── database.py
    ├── dev_services.py
    ├── kosmo.py
    ├── repos.py
    ├── runtime.py
    └── services.py
```

### Responsibilities

| Module | Responsibility |
|---|---|
| `main.py` | Creates the application directories, initializes SQLite, and starts the Typer app |
| `cli/app.py` | Builds the CLI application and registers command groups |
| `cli/commands.py` | User-facing event, vault, scheduling, and review commands |
| `cli/devs.py` | Git passthrough, commit/push/release, and docs-sync commands |
| `cli/utils.py` | Rich terminal formatting and editor helpers |
| `core/runtime.py` | Application paths and Groq environment configuration |
| `core/database.py` | SQLite connection and schema initialization |
| `core/repos.py` | SQL-level event persistence and queries |
| `core/services.py` | Event, timeline, vault, search, and concept operations |
| `core/ai.py` | Groq calls, event parsing, note formatting, commit messages, release notes, reflections, and doc generation |
| `core/kosmo.py` | Task slot assignment and reminder watcher |
| `core/dev_services.py` | Git operations and README synchronization |
| `core/bridge.py` | Messaging bridge implementation |

### Data flow

```text
Typer CLI
   │
   ├── cli/commands.py ──► core/services.py
   │                           │
   │                           ▼
   │                       core/repos.py ──► SQLite
   │
   └── cli/devs.py ──────► core/dev_services.py
                               │
                               ├── Git subprocesses
                               └── core/ai.py ──► Groq API

core/kosmo.py ──► SQLite + optional DaemonV TCP notification
Markdown vault ──► ~/.sozo/vault/
```

Keep command parsing and terminal presentation in the CLI layer. Put reusable application behavior in `core/` and SQL operations in the repository layer.

## 3. Local data and configuration

The runtime currently uses:

```text
~/.sozo/
├── sozo.db
└── vault/
```

The database is SQLite. The vault contains Markdown files with YAML frontmatter. `GROQ_API_KEY` is loaded from the repository-root `.env` file or the process environment.

The current schema includes event fields for timestamp, category, value, tags, files, relations, reminders, duration, deadline, priority, and scheduled start. See `core/database.py` and `core/repos.py` for the authoritative schema and query behavior.

Before testing migrations or destructive operations, use a disposable `HOME` directory or back up `~/.sozo/`.

## 4. Developer CLI reference

### `sozo commit`

```bash
sozo commit
sozo commit --msg "fix(db): handle empty event tags"
sozo commit -m "feat(cli): add schedule command"
```

Without a custom message, Sōzō reads the **staged Git diff** and asks AI to generate a Conventional Commit-style message. It then commits the staged changes and records a programming event with the changed file paths.

Important behavior:
- Stage changes yourself with `git add`.
- The command does not automatically stage files.
- The current diff summarizer excludes selected generated file types and only summarizes up to five chunks for very large diffs.
- Automatic message generation requires `GROQ_API_KEY`; supplying `-m` avoids the message-generation request.

### `sozo push`

```bash
sozo push
```

Runs `git push` for the current repository and records the action when successful. Review your branch and upstream before pushing.

### `sozo git`

```bash
sozo git status
sozo git diff
sozo git log --oneline -5
sozo git switch feature/my-change
```

Passes remaining arguments to the local `git` executable. This is a passthrough, not a Git abstraction. Use normal Git syntax and review destructive commands before running them.

### `sozo release`

```bash
sozo release v2.0.0
```

The current implementation:
1. Finds the most recent Git tag (if one exists).
2. Collects commits since that tag, or all commits if there is no previous tag.
3. Uses AI to draft release notes.
4. Creates an annotated local tag.
5. Attempts to push the tag to `origin`.
6. Records a release event in Sōzō.

Before using it, ensure the working tree and commit history are ready, `origin` is configured, and the version tag does not already exist. The current implementation does not provide a dry-run or replace mode. It also does not reliably surface a failed tag push as a command failure; verify the remote tag yourself.

### `sozo unrelease`

```bash
sozo unrelease v2.0.0
```

Attempts to delete the local tag and delete the tag from `origin`, then removes matching release events from the Sōzō event database. This is destructive. Verify the version carefully and check both local and remote state afterward.

This command deletes Git tags; it does not call the GitHub Releases API or guarantee removal of a hosted GitHub Release page.

### `sozo docs --sync`

```bash
sozo docs
sozo docs --sync
```

`sozo docs --sync` gathers a compact source-code outline and asks the configured AI model to rewrite the root `README.md`.

Current limitations to understand before running it:
- It currently targets only `README.md`, not the manuals or examples in `docs/`.
- The source context is built primarily from declarations and is truncated when it exceeds the configured size.
- The generated README is written directly to disk; the current implementation does not show a diff or ask for confirmation first.
- It requires the Groq API and can take time due to the provider cooldown delay.

Commit or back up your docs before running sync, then inspect the diff:

```bash
git status --short
git diff -- README.md
```

## 5. Kosmo and DaemonV integration

`sozo kosmo` starts the reminder watcher in the foreground. It checks due reminders and scheduled tasks at a 30-second interval by default.

Kosmo attempts to contact DaemonV over TCP at `localhost:9333`. If DaemonV is unavailable, the current implementation prints a terminal fallback message. For desktop notifications, the daemon and user-session environment must be available.

The task scheduler currently assigns unscheduled duration-based tasks sequentially inside a 09:00–17:00 window, ordered by priority. It is a simple local scheduler, not a calendar service.

## 6. AI integration

`core/ai.py` centralizes Groq client creation and prompt-based operations. The current code uses AI for:
- natural-language event parsing (`sozo log`)
- raw-text-to-Markdown formatting (`sozo ingest`)
- automatic commit messages (`sozo commit` without `-m`)
- release notes (`sozo release`)
- timeline reflections (`sozo reflect`)
- documentation generation (`sozo docs --sync`)

Keep local CRUD, database access, and browsing usable without an AI request. Treat model output as untrusted input: validate structured responses before persisting them, and preview generated documentation before replacing tracked files.

## 7. Tests and manual QA

Run the project tests from the repository root:

```bash
uv run pytest -v
```

For a CLI command, inspect its actual options before documenting or changing it:

```bash
uv run sozo --help
uv run sozo add --help
uv run sozo commit --help
uv run sozo release --help
```

Recommended smoke-test areas:
- Event add/list/search/edit/delete and date parsing.
- Tag, file, and event-relation behavior.
- Vault note create/read/rewrite/search and graph export.
- AI-unavailable behavior for AI-backed commands.
- Scheduling and reminder behavior.
- Git commands both inside and outside a repository.
- Release behavior with a disposable local Git repository and test remote.
- Documentation sync on a clean working tree or a disposable clone.

Use a temporary `HOME` when testing so the real `~/.sozo/` database and vault are not modified.

## 8. Contribution checklist

- Keep CLI presentation separate from reusable core logic.
- Keep SQL in the repository layer.
- Preserve local-first behavior; AI should remain an enhancement, not a requirement for basic data access.
- Add or update tests for behavior changes.
- Update the normal manual when a user-facing command changes.
- Update this manual when developer workflows or architecture change.
- Inspect generated docs and Git diffs before committing.
