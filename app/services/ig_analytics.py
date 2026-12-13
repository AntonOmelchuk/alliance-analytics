import logging
import re
from datetime import timedelta

import pandas as pd

from app.core.config import settings
from app.core.sheets import fetch_csv, parse_numeric

logger = logging.getLogger(__name__)

IGNORED_MEMBERS = {"winson", "ansol", "maniactom"}
DRIVER_COLUMN = re.compile(r"^driver(?:\s+\d+)?$", re.IGNORECASE)
DATE_PATTERN = re.compile(r"^\d{1,2}/\d{2}/\d{2}$", re.IGNORECASE)


def process_epics_balance_data() -> list[dict]:
    df = fetch_csv(settings.vryo_table_url, header=None)
    balance_data: list[dict] = []
    if df.empty or df.shape[0] < 2:
        return balance_data

    for row_idx in range(df.shape[0]):
        row = df.iloc[row_idx]
        flag_val = str(row.iloc[17]).strip() if len(row) > 17 and pd.notna(row.iloc[17]) else ""
        if flag_val not in {"1", "1.0"}:
            continue

        name_val = str(row.iloc[18]).strip() if len(row) > 18 and pd.notna(row.iloc[18]) else ""
        if not name_val or name_val.lower() in {"nan", "who", "total group (1)"}:
            continue

        epics_raw = str(row.iloc[21]).strip() if len(row) > 21 and pd.notna(row.iloc[21]) else ""
        epics_received = []
        if epics_raw and epics_raw.lower() != "nan":
            epic_names = [
                name.strip()
                for name in re.split(r"[\r\n]+|,", epics_raw)
                if name.strip() and name.strip().lower() != "nan"
            ]
            epics_received = [{"epic_name": name} for name in epic_names]

        balance_data.append(
            {
                "name": name_val,
                "net_balance": parse_numeric(row.iloc[19]) if len(row) > 19 else 0.0,
                "spent_on_epics": parse_numeric(row.iloc[20]) if len(row) > 20 else 0.0,
                "all_points": parse_numeric(row.iloc[22]) if len(row) > 22 else 0.0,
                "epics_received": epics_received,
            }
        )

    return balance_data


def process_epic_share_data(
    member_names: list[str],
) -> tuple[list[dict], dict[str, list], dict[str, int]]:
    df = fetch_csv(settings.ig_epic_share, header=None)
    epic_history: list[dict] = []
    member_epic_counts = {name: [] for name in member_names}
    member_epic_totals = {name: 0 for name in member_names}

    if df.empty or df.shape[0] < 2:
        return epic_history, member_epic_counts, member_epic_totals

    for row_idx in range(1, df.shape[0]):
        row = df.iloc[row_idx]
        date_str = str(row.iloc[0]).strip() if pd.notna(row.iloc[0]) else ""
        epic_name = str(row.iloc[1]).strip() if pd.notna(row.iloc[1]) else ""
        member_name = str(row.iloc[2]).strip() if pd.notna(row.iloc[2]) else ""

        if not date_str or date_str.lower() == "nan" or not epic_name or epic_name.lower() == "nan":
            continue
        if not member_name or member_name.lower() == "nan":
            continue

        parsed_date = pd.to_datetime(date_str, format="%d/%m/%y", errors="coerce")
        epic_history.append(
            {
                "date": date_str,
                "year": parsed_date,
                "title": epic_name,
                "subtitle": member_name,
            }
        )

        matched_member = next(
            (name for name in member_names if name.lower() == member_name.lower()),
            None,
        )
        if matched_member:
            member_epic_totals[matched_member] += 1
            member_epic_counts[matched_member].append({"date": date_str, "epic_name": epic_name})

    epic_history.sort(key=lambda item: item["year"] if pd.notna(item["year"]) else pd.Timestamp.min)
    cleaned_epic_history = [
        {"year": item["date"], "title": item["title"], "subtitle": item["subtitle"]}
        for item in epic_history
    ]
    return cleaned_epic_history, member_epic_counts, member_epic_totals


def process_cp_analytics(days_filter: int | None = None) -> dict:
    df = fetch_csv(settings.cp_sheet_tab2_url, header=None)
    epics_balance_data = process_epics_balance_data()
    empty_payload = {
        "members": [],
        "total_events": 0,
        "dominator_events_count": 0,
        "dominator_pct": 0,
        "max_full_party_streak": 0,
        "average_event_points": 0,
        "members_analytics": [],
        "timeline": [],
        "event_performance": [],
        "points_history": {},
        "epic_history": [],
        "epics_balance": epics_balance_data,
    }

    if df.empty or df.shape[0] < 2:
        return empty_payload

    header_row = df.iloc[0]
    member_cols: list[int] = []
    member_names: list[str] = []

    for col_idx in range(5, df.shape[1]):
        name = header_row.iloc[col_idx]
        if pd.isna(name) or str(name).strip() == "" or str(name).lower() == "nan":
            continue
        clean_name = str(name).strip()
        if DRIVER_COLUMN.fullmatch(clean_name) or clean_name.lower() == "sum of inactive":
            break
        if clean_name.lower() in IGNORED_MEMBERS:
            continue
        member_names.append(clean_name)
        member_cols.append(col_idx)

    epic_history, member_epic_counts, member_epic_totals = process_epic_share_data(member_names)

    raw_events: list[dict] = []
    for row_idx in range(1, df.shape[0]):
        row = df.iloc[row_idx]
        action = str(row.iloc[0]).strip() if pd.notna(row.iloc[0]) else ""
        date_str = str(row.iloc[1]).strip() if pd.notna(row.iloc[1]) else ""
        window = str(row.iloc[2]).strip() if pd.notna(row.iloc[2]) else ""

        if not action or action.lower() == "nan" or not date_str or date_str.lower() == "nan":
            continue
        if not DATE_PATTERN.match(date_str):
            continue

        try:
            points = int(float(str(row.iloc[3]).replace(",", ""))) if pd.notna(row.iloc[3]) else 0
        except (ValueError, TypeError):
            points = 0

        dominator_val = str(row.iloc[4]).strip() if pd.notna(row.iloc[4]) else ""
        is_dominator = bool(
            dominator_val and dominator_val.lower() not in {"nan", "false", "", "0", "none"}
        )

        attendance: dict[str, int] = {}
        attended_count = 0
        for name, col_idx in zip(member_names, member_cols, strict=False):
            val = row.iloc[col_idx] if col_idx < len(row) else ""
            is_present = 0
            if pd.notna(val):
                val_str = str(val).strip()
                if val_str == "1" or val_str.lower() == "true":
                    is_present = 1
            attendance[name] = is_present
            attended_count += is_present

        raw_events.append(
            {
                "date": date_str,
                "parsed_date": pd.to_datetime(date_str, format="%d/%m/%y", errors="coerce"),
                "action": action,
                "window": window,
                "points": points,
                "is_dominator": is_dominator,
                "attended_count": attended_count,
                "attendance": attendance,
            }
        )

    valid_events = [event for event in raw_events if pd.notna(event["parsed_date"])]
    valid_events.sort(key=lambda event: event["parsed_date"])

    if days_filter and valid_events:
        latest_date = valid_events[-1]["parsed_date"]
        cutoff_date = latest_date - timedelta(days=int(days_filter))
        valid_events = [event for event in valid_events if event["parsed_date"] >= cutoff_date]

    total_events = len(valid_events)
    if total_events == 0:
        empty_payload["members"] = member_names
        empty_payload["epic_history"] = epic_history
        return empty_payload

    dominator_events_count = sum(1 for event in valid_events if event["is_dominator"])
    dominator_pct = round((dominator_events_count / total_events) * 100, 1)
    member_stats = {
        name: {"attended": 0, "points": 0, "current_streak": 0, "max_streak": 0}
        for name in member_names
    }

    timeline: list[dict] = []
    points_history_map = {name: [] for name in member_names}
    event_performance: list[dict] = []
    total_points_sum = sum(event["points"] for event in valid_events)
    avg_event_points = total_points_sum / total_events
    max_full_party_streak = 0
    current_full_party_streak = 0

    for idx, event in enumerate(valid_events):
        event_label = f"{event['action']} ({event['date']})"
        is_full_party = event["points"] >= 9
        if is_full_party:
            current_full_party_streak += 1
            max_full_party_streak = max(max_full_party_streak, current_full_party_streak)
        else:
            current_full_party_streak = 0

        timeline.append(
            {
                "id": f"event_{idx}",
                "date": event["date"],
                "action": event["action"],
                "window": event["window"],
                "points": event["points"],
                "is_dominator": event["is_dominator"],
                "is_full_party": is_full_party,
                "total_participants": event["attended_count"],
                "event_label": event_label,
                "present_members": [
                    name for name, present in event["attendance"].items() if present == 1
                ],
            }
        )
        event_performance.append(
            {
                "event_label": event_label,
                "date": event["date"],
                "action": event["action"],
                "points": event["points"],
                "is_dominator": event["is_dominator"],
                "is_above_average": event["points"] >= avg_event_points,
            }
        )

        for name in member_names:
            is_present = event["attendance"].get(name, 0)
            if is_present == 1:
                member_stats[name]["attended"] += 1
                member_stats[name]["points"] += event["points"]
                member_stats[name]["current_streak"] += 1
                member_stats[name]["max_streak"] = max(
                    member_stats[name]["max_streak"],
                    member_stats[name]["current_streak"],
                )
            else:
                member_stats[name]["current_streak"] = 0

            points_history_map[name].append(
                {
                    "event_label": event_label,
                    "date": event["date"],
                    "action": event["action"],
                    "accumulated_points": member_stats[name]["points"],
                    "event_points": event["points"] if is_present == 1 else 0,
                }
            )

    members_analytics = []
    for name in member_names:
        stats = member_stats[name]
        attendance_pct = round((stats["attended"] / total_events) * 100, 1)
        members_analytics.append(
            {
                "name": name,
                "attended_events": stats["attended"],
                "total_events": total_events,
                "attendance_pct": attendance_pct,
                "max_streak": stats["max_streak"],
                "total_points": stats["points"],
                "total_epics": member_epic_totals.get(name, 0),
                "epics_received": member_epic_counts.get(name, []),
            }
        )

    members_analytics.sort(
        key=lambda item: (item["attended_events"], item["total_points"]),
        reverse=True,
    )
    for index, member in enumerate(members_analytics):
        member["rank"] = index + 1

    return {
        "members": member_names,
        "total_events": total_events,
        "dominator_events_count": dominator_events_count,
        "dominator_pct": dominator_pct,
        "max_full_party_streak": max_full_party_streak,
        "average_event_points": round(avg_event_points, 1),
        "members_analytics": members_analytics,
        "timeline": timeline,
        "event_performance": event_performance,
        "points_history": points_history_map,
        "epic_history": epic_history,
        "epics_balance": epics_balance_data,
    }
