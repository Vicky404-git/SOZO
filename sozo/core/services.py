import re
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter, defaultdict
import dateparser

from sozo.core.repos import (
    insert_event, fetch_all_events, fetch_events_by_date,
    search_events_in_db, fetch_category_stats, delete_event,
    fetch_events_in_range, fetch_file_history, fetch_event_by_id, update_event
)
from sozo.core.vault import (  # noqa: F401
    build_concept,
    build_knowledge_graph,
    create_note,
    ingest_raw_file,
    search_vault,
)
from sozo.core.runtime import VAULT_PATH  # noqa: F401

# --------------------------------------------------
# DATETIME HELPERS
# --------------------------------------------------

def parse_datetime(input_str):
    if not input_str:
        return datetime.now()
    parsed = dateparser.parse(input_str)
    if not parsed:
        raise ValueError("Invalid date format")
    return parsed


# --------------------------------------------------
# PROJECT & TAG HELPERS
# --------------------------------------------------

def detect_project():
    current_dir = Path.cwd()
    for _ in range(3):
        if (current_dir / ".git").exists():
            return current_dir.name
        if current_dir.parent == current_dir:
            break
        current_dir = current_dir.parent
    return None


def _normalize_tags(tags=None, include_project: bool = True) -> list[str]:
    tags_list = [t.strip() for t in tags if t.strip()] if tags else []
    if include_project:
        project = detect_project()
        if project and project not in tags_list:
            tags_list.append(project)
    return tags_list


# --------------------------------------------------
# EVENT MANAGEMENT
# --------------------------------------------------

def add_event(category, value, at=None, remind=False, tags=None, files=None, relates_to=None, duration=None, deadline=None, priority=2):
    event_time = parse_datetime(at)
    now = datetime.now()
    tags_list = _normalize_tags(tags)
    tags_str = ",".join(tags_list)
    files_str = ",".join(files) if files else ""

    insert_event(
        event_time.isoformat(), category, value, now.isoformat(),
        int(remind), tags_str, files_str, relates_to,
        duration, deadline, priority, None
    )
    return tags_list


def log_natural_events(text: str) -> list[tuple[str, str, list[str]]]:
    from sozo.core.ai import parse_natural_language_events
    from sozo.core.repos import insert_events_batch

    parsed_items = parse_natural_language_events(text)
    now_iso = datetime.now().isoformat()

    rows = []
    saved = []
    for item in parsed_items:
        category = item["category"]
        value = item["value"]
        tags_list = _normalize_tags(item["tags"])
        rows.append((now_iso, category, value, now_iso, 0, ",".join(tags_list), "", None, None, None, 2, None))
        saved.append((category, value, tags_list))

    insert_events_batch(rows)
    return saved


def log_natural_event(text: str):
    return log_natural_events(text)[0]


def edit_event(
    event_id,
    category=None,
    value=None,
    tags=None,
    files=None,
    relates_to=None,
    duration=None,
    deadline=None,
    priority=None,
):
    row = fetch_event_by_id(event_id)
    if not row:
        raise ValueError(f"Event {event_id} not found.")

    new_cat = category if category is not None else row[2]
    new_val = value if value is not None else row[3]
    new_tags = ",".join(_normalize_tags(tags, include_project=False)) if tags is not None else row[5]
    new_files = ",".join(files) if files is not None else row[6]
    new_relates = relates_to if relates_to is not None else row[7]
    new_duration = duration if duration is not None else row[8]
    new_deadline = deadline if deadline is not None else row[9]
    new_priority = priority if priority is not None else (row[10] if row[10] is not None else 2)

    update_event(
        event_id,
        new_cat,
        new_val,
        new_tags,
        new_files,
        relates_to=new_relates,
        duration=new_duration,
        deadline=new_deadline,
        priority=new_priority,
    )


def list_events(date=None):
    if date:
        parsed = parse_datetime(date)
        return fetch_events_by_date(parsed.date().isoformat())
    return fetch_all_events()


def show_today():
    today = datetime.now().date().isoformat()
    return fetch_events_by_date(today)


def search_events(query):
    return search_events_in_db(query)


def get_stats():
    return fetch_category_stats()


def remove_event(event_id):
    delete_event(event_id)


def get_file_history(filename: str):
    return fetch_file_history(filename)


# --------------------------------------------------
# MARKDOWN EXPORT
# --------------------------------------------------

def export_to_md(tag=None, filename="timeline.md"):
    events = fetch_all_events()
    if tag:
        clean_tag = tag.strip()
        events = [e for e in events if e[5] and clean_tag in [t.strip() for t in e[5].split(",")]]

    with open(filename, "w", encoding="utf-8") as f:
        f.write("# Sōzō Export\n")
        f.write(f"*Generated on {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n\n")

        for e in events:
            date_part, time_part = e[1].split("T")
            f.write(f"### {date_part} | {time_part[:5]} - {e[2].capitalize()}\n")
            f.write(f"**Action:** {e[3]}\n")
            if e[5]:
                tags = ", ".join(["#" + t.strip() for t in e[5].split(",") if t.strip()])
                f.write(f"- **Tags:** {tags}\n")
            if e[6]:
                f.write(f"- **Files:** `{e[6]}`\n")
            f.write("\n---\n\n")


# --------------------------------------------------
# TIMELINE & PATTERN DETECTION
# --------------------------------------------------

def get_timeline(period="week", tag=None):
    now = datetime.now()
    start_date = (now - timedelta(days=30 if period == "month" else 7)).date().isoformat()
    grouped = defaultdict(list)

    for event in fetch_events_in_range(start_date, now.date().isoformat(), tag):
        grouped[event[1].split("T")[0]].append(event)

    return grouped


def _time_bucket(hour: int) -> str:
    if 6 <= hour < 12:
        return "Morning (06:00-11:59)"
    if 12 <= hour < 17:
        return "Afternoon (12:00-16:59)"
    if 17 <= hour < 22:
        return "Evening (17:00-21:59)"
    return "Night (22:00-05:59)"


def compute_activity_patterns(period: str = "week") -> dict:
    """Compute streaks, category distribution, peak hours, and top tags from SQLite."""
    now = datetime.now()
    days = 30 if period == "month" else 7
    start_date = (now - timedelta(days=days)).date().isoformat()
    events = fetch_events_in_range(start_date, now.date().isoformat())

    if not events:
        return {
            "total_events": 0,
            "active_days": 0,
            "longest_streak": 0,
            "top_categories": [],
            "top_tags": [],
            "peak_bucket": None,
            "busiest_weekday": None,
            "formatted_summary": "No logged events in this window.",
        }

    category_counts = Counter()
    tag_counts = Counter()
    bucket_counts = Counter()
    weekday_counts = Counter()
    active_dates = set()

    for e in events:
        ts = datetime.fromisoformat(e[1])
        active_dates.add(ts.date())
        category_counts[e[2]] += 1
        bucket_counts[_time_bucket(ts.hour)] += 1
        weekday_counts[ts.strftime("%A")] += 1
        if e[5]:
            for t in e[5].split(","):
                clean = t.strip()
                if clean:
                    tag_counts[clean] += 1

    sorted_dates = sorted(active_dates)
    longest_streak = 1
    current_streak = 1
    for prev, curr in zip(sorted_dates, sorted_dates[1:]):
        if (curr - prev).days == 1:
            current_streak += 1
            longest_streak = max(longest_streak, current_streak)
        else:
            current_streak = 1

    total = len(events)
    top_categories = category_counts.most_common(5)
    top_tags = tag_counts.most_common(5)
    peak_bucket, peak_bucket_count = bucket_counts.most_common(1)[0]
    busiest_weekday, busiest_day_count = weekday_counts.most_common(1)[0]

    cat_line = ", ".join(f"{c} ({n}, {round(n * 100 / total)}%)" for c, n in top_categories)
    tag_line = ", ".join(f"#{t} ({n})" for t, n in top_tags) if top_tags else "none"

    summary = "\n".join([
        f"- Total events: {total} across {len(active_dates)} active days (longest streak: {longest_streak}d)",
        f"- Top categories: {cat_line}",
        f"- Top tags: {tag_line}",
        f"- Peak productivity window: {peak_bucket} ({peak_bucket_count} events)",
        f"- Busiest day of week: {busiest_weekday} ({busiest_day_count} events)",
    ])

    return {
        "total_events": total,
        "active_days": len(active_dates),
        "longest_streak": longest_streak,
        "top_categories": top_categories,
        "top_tags": top_tags,
        "peak_bucket": peak_bucket,
        "busiest_weekday": busiest_weekday,
        "formatted_summary": summary,
    }


def get_standup_events(target_date: str | None = None):
    if target_date:
        day = parse_datetime(target_date).date().isoformat()
    else:
        day = (datetime.now() - timedelta(days=1)).date().isoformat()
    return fetch_events_by_date(day)
