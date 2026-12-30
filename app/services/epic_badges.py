"""Expose only the existing public snapshot's count for navigation badges."""


def epic_badge_count(snapshot: dict) -> dict:
    return {
        "total_farmed": snapshot["data"].summary.total_farmed,
        "updated_at": snapshot["updated_at"],
        "stale": snapshot["stale"],
    }
