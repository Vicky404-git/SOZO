# sozo/core/plans.py
from datetime import datetime
from sozo.core.repos import insert_plan, fetch_plans, toggle_plan_done


def period_key(scope: str, now: datetime | None = None) -> str:
    now = now or datetime.now()
    if scope == "week":
        return now.strftime("%G-W%V")
    if scope == "month":
        return now.strftime("%Y-%m")
    raise ValueError("Scope must be 'week' or 'month'.")


def add_plan_item(scope: str, title: str, category: str = "personal"):
    insert_plan(scope, period_key(scope), title.strip(), category.strip().lower(), datetime.now().isoformat(timespec="seconds"))


def get_plan_items(scope: str):
    return fetch_plans(scope, period_key(scope))


def complete_plan_item(plan_id: int):
    toggle_plan_done(plan_id, 1)
