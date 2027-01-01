# Sōzō — Developer Workflow Examples

The commands below assume you are inside a Git repository with Sōzō installed.

## 1. Start a development session

```bash
git status
sozo dash
sozo timeline week
```

Use the dashboard and timeline to review recent work captured in the local Sōzō database.

## 2. Stage and commit a focused change

```bash
git status
git add sozo/core/services.py tests/
sozo commit
```

Sōzō generates a commit message from staged changes using AI, creates the commit, and logs the commit in the Sōzō timeline.

For a manual message:

```bash
git add README.md
sozo commit -m "docs(readme): clarify local data paths"
```

The command only commits already-staged changes. It does not run `git add` for you.

## 3. Use Git passthrough for inspection

```bash
sozo git status
sozo git diff
sozo git log --oneline -10
```

For commands with special Git options, pass them through as you normally would:

```bash
sozo git branch --all
sozo git show --stat HEAD
```

## 4. Push your branch

```bash
git status
git branch --show-current
sozo push
```

Confirm that the current branch and upstream are correct before pushing.

## 5. Prepare a release

First inspect the history and tags:

```bash
git status
git log --oneline --decorate -10
git tag --list
```

Then create the release tag:

```bash
sozo release v2.0.0
```

Verify the result locally and remotely:

```bash
git show v2.0.0
git ls-remote --tags origin v2.0.0
```

The current release implementation generates notes with AI and attempts to push an annotated tag. It has no dry-run or replacement option. Do not assume the remote push succeeded without checking.

## 6. Undo a release tag

```bash
sozo unrelease v2.0.0
git tag --list
git ls-remote --tags origin v2.0.0
```

This attempts to remove local and remote Git tags and matching Sōzō release events. Treat it as destructive and verify the remote state. It does not remove a GitHub Release through the GitHub API.

## 7. Update the project overview

Before AI documentation sync, commit or back up your current README:

```bash
git add README.md
git commit -m "docs: checkpoint README before AI sync"
```

Run:

```bash
sozo docs --sync
```

Inspect the generated result:

```bash
git diff -- README.md
```

The current command updates only the root `README.md`. It writes the result directly, so review it carefully and restore or edit it if it introduces inaccurate claims.

## 8. Contributor verification loop

```bash
uv run pytest -v
uv run sozo --help
uv run sozo <changed-command> --help
git diff --check
git status --short
```

For changes involving SQLite, reminders, or release behavior, test against temporary data and a disposable Git repository rather than your personal database or production remote.
