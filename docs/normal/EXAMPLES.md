# Sōzō — Everyday Examples

These examples use fictional events and project names. Adapt the text and dates to your own workflow.

## 1. A simple daily timeline

```bash
sozo add study "Read about process scheduling" -t operating-systems
sozo add programming "Implemented round-robin scheduling" -t os-lab
sozo add personal "Went for a walk"
sozo today
sozo timeline week
```

## 2. Capture a task with a deadline

```bash
sozo add college "Finish DBMS assignment" \
  --duration 90 \
  --deadline "Friday 5pm" \
  --priority 1 \
  --remind

sozo schedule
sozo timeline week
```

The scheduler assigns a slot to eligible unscheduled tasks. Check the printed deadline-risk warning and adjust your events if needed.

## 3. Log a sentence instead of structuring it yourself

```bash
sozo log "Spent 90 minutes fixing a Rust ownership bug and added two tests"
```

Review the resulting category, value, and tags. AI parsing requires a configured Groq API key.

## 4. Keep research notes

```bash
sozo note "SQLite WAL Notes" --category research --tags databases --tags sqlite
sozo notes
sozo read "SQLite WAL"
```

Inside the editor, write Markdown. Connect another note with a wikilink:

```markdown
Related: [[SQLite Transactions]]
```

Then explore:

```bash
sozo brain "WAL"
sozo graph
sozo concept "SQLite"
```

## 5. Turn raw notes into a Markdown note

```bash
cat > raw-notes.txt <<'EOF'
sqlite wal
reader writer concurrency
one writer at a time
checkpoint merges wal into db
EOF

sozo ingest raw-notes.txt "SQLite WAL" study --tags databases --tags sqlite
```

The AI formatter creates a Markdown draft. Check the output before relying on it.

## 6. Review work by file

```bash
sozo add programming "Refactored event repository" --files sozo/core/repos.py -t backend
sozo file "sozo/core/repos.py"
```

File history depends on events having file references attached.

## 7. Link related events

```bash
sozo add project "Created initial API design"
sozo add programming "Implemented API routes" --relates-to 21
sozo graph --lineage 21
```

Replace `21` with the actual ID printed by your own Sōzō database.

## 8. End-of-day and weekly review

```bash
sozo dash
sozo timeline week
sozo export --out weekly-review.md
sozo standup
sozo reflect --period week
```

`reflect` uses AI and saves the generated reflection as a note.

## 9. A lightweight routine

```text
During the day:  sozo add ...     Capture important events
When needed:     sozo note ...    Develop an idea
Before planning: sozo schedule    Assign task slots
At review time:  sozo timeline    See what happened
                 sozo export      Keep a Markdown snapshot
```

The goal is not to log every minute. Capture events that will be useful to remember, search, connect, or review later.
