# sozo/core/vault.py

import re
from datetime import datetime
from pathlib import Path
import sozo.core.runtime as runtime
from sozo.core.repos import insert_event, search_events_in_db


def _detect_project() -> str | None:
    current_dir = Path.cwd()
    for _ in range(3):
        if (current_dir / ".git").exists():
            return current_dir.name
        if current_dir.parent == current_dir:
            break
        current_dir = current_dir.parent
    return None


def _collect_existing_note_titles(exclude_stem: str) -> list[str]:
    if not runtime.VAULT_PATH.exists():
        return []

    titles = {}
    for filepath in runtime.VAULT_PATH.rglob("*.md"):
        if filepath.stem == exclude_stem:
            continue
        title = None
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f.readlines()[:10]:
                    if line.startswith("title:"):
                        title = line.split(":", 1)[1].strip().strip('"').strip("'")
                        break
        except Exception:
            pass

        if not title:
            parts = filepath.stem.split("-", 1)
            slug = parts[1] if len(parts) == 2 and parts[0].isdigit() else filepath.stem
            title = slug.replace("-", " ").title()

        if len(title) >= 4:
            titles[title.lower()] = title

    return sorted(titles.values(), key=len, reverse=True)


def auto_link_content(content: str, exclude_stem: str) -> str:
    """Wrap first mention of existing vault note titles in [[wikilinks]]."""
    titles = _collect_existing_note_titles(exclude_stem)
    if not titles or not content:
        return content

    protected_pattern = re.compile(r"(\[\[.*?\]\]|`[^`]+`)")

    for title in titles:
        word_pattern = re.compile(rf"(?<!\w)({re.escape(title)})(?!\w)", re.IGNORECASE)
        segments = protected_pattern.split(content)
        replaced = False
        for i in range(0, len(segments), 2):
            new_seg, count = word_pattern.subn(f"[[{title}]]", segments[i], count=1)
            if count:
                segments[i] = new_seg
                replaced = True
                break
        if replaced:
            content = "".join(segments)

    return content


def save_to_vault(title: str, category: str, tags: list[str] | None, content: str, action_desc: str):
    tags_list = [t.strip() for t in tags if t.strip()] if tags else []
    project = _detect_project()
    if project and project not in tags_list:
        tags_list.append(project)

    subfolder = tags_list[0] if tags_list else "general"
    vault_dir = runtime.VAULT_PATH / subfolder
    vault_dir.mkdir(parents=True, exist_ok=True)

    safe_title = re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-") or "note"
    filename = f"{datetime.now().strftime('%Y%m%d')}-{safe_title}.md"
    filepath = vault_dir / filename

    linked_content = auto_link_content(content, filepath.stem)

    yaml_tags = "[" + ", ".join(f'"{t}"' for t in tags_list) + "]" if tags_list else "[]"
    iso_date = datetime.now().strftime("%Y-%m-%d %H:%M")

    yaml_frontmatter = f"""---
title: "{title}"
date: {iso_date}
category: {category}
tags: {yaml_tags}
---

# {title}

{linked_content}"""

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(yaml_frontmatter)

    now_iso = datetime.now().isoformat()
    insert_event(
        now_iso, category, f"{action_desc}: {title}",
        now_iso, 0, ",".join(tags_list), f"vault/{subfolder}/{filename}",
        None, None, None, 2, None,
    )
    return filepath, tags_list


def search_vault(keyword: str) -> dict:
    if not runtime.VAULT_PATH.exists():
        return {}

    results = {}
    needle = keyword.lower()

    for filepath in runtime.VAULT_PATH.rglob("*.md"):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
                if needle in content.lower():
                    snippet = next((line.strip() for line in content.splitlines() if needle in line.lower()), "")
                    results[filepath.name] = snippet
        except Exception:
            continue

    return results


def create_note(title: str, category: str, tags: list[str] | None = None, content: str = ""):
    return save_to_vault(title, category, tags, content, "Created note")


def ingest_raw_file(txt_filepath: str, title: str, category: str, tags: list[str] | None = None):
    from sozo.core.ai import format_notes_to_markdown

    path = Path(txt_filepath)
    if not path.exists():
        raise FileNotFoundError(f"Could not find the file: {txt_filepath}")

    raw_text = path.read_text(encoding="utf-8")
    formatted_md = format_notes_to_markdown(raw_text)
    return save_to_vault(title, category, tags, formatted_md, "AI Ingested")


def build_knowledge_graph() -> dict:
    if not runtime.VAULT_PATH.exists():
        return {}

    graph = {}
    link_pattern = re.compile(r"\[\[(.*?)\]\]")

    for filepath in runtime.VAULT_PATH.rglob("*.md"):
        try:
            content = filepath.read_text(encoding="utf-8")
            graph[filepath.stem] = link_pattern.findall(content)
        except Exception:
            continue

    return graph


def build_concept(keyword: str) -> dict:
    events = search_events_in_db(keyword)
    notes = search_vault(keyword)

    concept_data = {"projects": [], "events": [], "notes": list(notes.keys())}
    for e in events:
        if e[2].lower() == "project":
            concept_data["projects"].append(e)
        else:
            concept_data["events"].append(e)

    return concept_data
