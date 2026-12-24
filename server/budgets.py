"""Bounded administrator settings shared by SQL and Ask."""
import secrets
from .storage import LOCK, Problem, secret

# default, minimum, maximum
LIMITS = {
    "active_tasks": (2, 1, 8),
    "queue": (10, 0, 50),
    "queue_seconds": (30, 1, 300),
    "active_seconds": (180, 1, 600),
    "statement_seconds": (30, 1, 120),
    "sql_candidates": (3, 1, 5),
}

def current():
    defaults = {key: bounds[0] for key, bounds in LIMITS.items()}
    return {**defaults, "revision": "default", **secret("execution_budget")}

def save(changes):
    with LOCK:
        updated = current()
        for key, value in changes.items():
            if key not in LIMITS or type(value) is not int:
                raise Problem("执行预算字段或类型无效")
            _, low, high = LIMITS[key]
            if not low <= value <= high:
                raise Problem(f"{key} 必须在 {low} 到 {high} 之间")
            updated[key] = value
        updated["revision"] = secrets.token_hex(8)
        return secret("execution_budget", updated)
