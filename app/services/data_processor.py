import logging
import re
import uuid
from datetime import date

import pandas as pd
import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

DEFAULT_EPIC_PRICES: dict[str, int] = {
    "Core": 7,
    "Orfen": 15,
    "QA": 45,
    "Queen Ant": 45,
    "QueenAnt": 45,
    "Zaken": 50,
    "Tezza": 72,
    "Frintezza": 72,
    "Baium": 100,
    "Antharas": 110,
    "Valakas": 200,
}

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
EPIC_DATE = re.compile(r"(\d{1,2})(?:-([A-Za-z]{3})|/(\d{1,2})(?:/(\d{4}|\d{2}))?)")


def normalize_epic_date(value: object) -> str:
    """Keep the existing D-Mon API format for mixed text and numeric sheet dates."""
    match = EPIC_DATE.fullmatch(str(value).strip())
    if not match:
        return ""
    day, label, number, year = match.groups()
    try:
        month = MONTHS.index(label.title()) + 1 if label else int(number)
        # A yearless sheet can include Leap Day.
        year_number = 2000 + int(year) if year and len(year) == 2 else int(year or 2000)
        parsed = date(year_number, month, int(day))
    except ValueError:
        return ""
    return f"{parsed.day}-{MONTHS[parsed.month - 1]}"


EMPTY_EPIC_PAYLOAD: dict = {
    "summary": {
        "total_farmed": 0,
        "total_shared": 0,
        "unassigned_count": 0,
        "total_value_gb": 0,
    },
    "unassigned_loot": [],
    "epics_breakdown": {},
    "cp_distribution": [],
    "all_farmed_epics": [],
    "prices": {},
}


def _fetch_firebase_name_set(endpoint_path: str) -> set[str]:
    try:
        if not settings.firebase_database_url:
            return set()

        firebase_url = f"{settings.firebase_database_url.rstrip('/')}/{endpoint_path.lstrip('/')}"
        response = requests.get(firebase_url, timeout=5)

        if response.status_code != 200 or not response.json():
            return set()

        data = response.json()
        names: set[str] = set()

        values = data.values() if isinstance(data, dict) else data
        if not isinstance(values, list) and not hasattr(values, "__iter__"):
            return set()

        for val in values:
            if isinstance(val, dict) and "name" in val:
                names.add(str(val["name"]).strip().lower())
            elif isinstance(val, str):
                names.add(val.strip().lower())

        return names
    except Exception:
        logger.warning("Failed to fetch %s from Firebase", endpoint_path, exc_info=True)
        return set()


def get_cp_ignore_list() -> set[str]:
    return _fetch_firebase_name_set("cp_ignore_list.json")


def get_inactive_cp_list() -> set[str]:
    return _fetch_firebase_name_set("inactive_cp.json")


def get_data_from_csv() -> pd.DataFrame:
    try:
        return pd.read_csv(settings.sheet_csv_url)
    except Exception:
        logger.exception("Error fetching CP sheet data")
        return pd.DataFrame()


def get_cp_list() -> list[dict]:
    try:
        if not settings.sheet_csv_url:
            logger.error("SHEET_CSV_URL is not set")
            return []

        excluded_cps = get_cp_ignore_list().union(get_inactive_cp_list())
        df = pd.read_csv(settings.sheet_csv_url, header=None)

        if df.empty or df.shape[1] < 2:
            return []

        cp_column = df.iloc[2:, 1]
        cp_list: list[dict] = []
        seen_names: set[str] = set()

        for idx, val in enumerate(cp_column):
            if pd.isna(val):
                continue
            name_str = str(val).strip()
            if (
                name_str
                and name_str.lower() != "nan"
                and name_str not in seen_names
                and name_str.lower() not in excluded_cps
            ):
                seen_names.add(name_str)
                cp_list.append(
                    {
                        "id": f"cp_{idx + 1}_{uuid.uuid4().hex[:6]}",
                        "name": name_str,
                        "active": True,
                    }
                )

        return cp_list
    except Exception:
        logger.exception("Error fetching CP list")
        return []


def analyze_clan_data(df: pd.DataFrame) -> dict:
    empty_result = {
        "pareto": [],
        "summary": {
            "total_points": 0,
            "average_points": 0,
            "top_cp": "N/A",
            "total_cps": 0,
        },
    }
    if df.empty:
        return empty_result

    excluded_cps = get_cp_ignore_list().union(get_inactive_cp_list())
    max_col_index = 11

    if df.shape[1] <= max_col_index:
        df_subset = df.iloc[1:, 1:3].copy()
        df_subset.columns = ["cp_name", "points"]
        df_subset["gb_pts_ratio"] = 0.0
    else:
        df_subset = df.iloc[:, [1, 2, 11]].copy()
        df_subset = df_subset.iloc[1:].copy()
        df_subset.columns = ["cp_name", "points", "gb_pts_ratio"]

    df_subset = df_subset.dropna(subset=["cp_name"])
    df_subset = df_subset[df_subset["cp_name"].astype(str).str.lower() != "nan"]
    df_subset["cp_name_clean"] = df_subset["cp_name"].astype(str).str.strip()
    df_subset = df_subset[~df_subset["cp_name_clean"].str.lower().isin(excluded_cps)].copy()

    df_subset["points"] = pd.to_numeric(df_subset["points"], errors="coerce").fillna(0)
    df_subset["gb_pts_ratio"] = pd.to_numeric(df_subset["gb_pts_ratio"], errors="coerce").fillna(
        0.0
    )

    total = df_subset["points"].sum()
    df_subset["contribution_pct"] = (df_subset["points"] / total) * 100 if total > 0 else 0

    df_sorted = df_subset.sort_values(by="points", ascending=False).copy()
    df_sorted["cumulative_pct"] = df_sorted["contribution_pct"].cumsum().round(2)
    df_sorted["contribution_pct"] = df_sorted["contribution_pct"].round(2)

    pareto_list = [
        {
            "cp_name": str(row["cp_name_clean"]),
            "points": int(row["points"]),
            "contribution_pct": float(row["contribution_pct"]),
            "cumulative_pct": float(row["cumulative_pct"]),
            "gb_pts_ratio": float(row["gb_pts_ratio"]),
        }
        for _, row in df_sorted.iterrows()
    ]

    avg_points = float(df_subset["points"].mean()) if not df_subset.empty else 0
    top_cp_name = pareto_list[0]["cp_name"] if pareto_list else "N/A"
    filtered_pareto_list = [cp for cp in pareto_list if cp["points"] > 0]

    return {
        "pareto": filtered_pareto_list,
        "summary": {
            "total_points": int(total),
            "average_points": round(avg_points, 2),
            "top_cp": top_cp_name,
            "total_cps": len(pareto_list),
        },
    }


def get_clan_timeline_data() -> dict:
    empty = {"current_snapshot": [], "timeline": []}
    try:
        df = pd.read_csv(settings.time_series_csv_url, header=None)
        if df.empty:
            return empty

        cp_exclusions = get_cp_ignore_list().union(get_inactive_cp_list())
        cp_names = df.iloc[3, 5:48].tolist()
        cp_points_raw = df.iloc[2, 5:48].tolist()

        current_cp_snapshot = []
        for name, pts in zip(cp_names, cp_points_raw, strict=False):
            if pd.isna(name) or str(name).strip() == "" or str(name).lower() == "nan":
                continue
            clean_name = str(name).strip()
            if clean_name.lower() in cp_exclusions:
                continue
            try:
                clean_pts = int(float(str(pts).replace(",", "")))
            except (ValueError, TypeError):
                clean_pts = 0
            if clean_pts > 0:
                current_cp_snapshot.append({"cp_name": clean_name, "points": clean_pts})

        history_slice = df.iloc[4:].copy()
        timeline_records = []
        for _, row in history_slice.iterrows():
            date_val = row.iloc[2]
            action_val = row.iloc[1]
            players_val = row.iloc[0]

            if pd.isna(date_val) or str(date_val).strip() == "" or str(date_val).lower() == "nan":
                continue

            date_str = str(date_val).strip()
            action_str = str(action_val).strip() if pd.notna(action_val) else "Event"
            event_label = f"{date_str} - {action_str}"

            try:
                total_players = int(float(str(players_val).replace(",", "")))
            except (ValueError, TypeError):
                total_players = 0

            record: dict = {
                "date": date_str,
                "action": action_str,
                "event_label": event_label,
                "total_players": total_players,
            }

            has_data = False
            for idx, cp_name in enumerate(cp_names):
                if pd.isna(cp_name) or str(cp_name).strip() == "":
                    continue
                clean_cp = str(cp_name).strip()
                if clean_cp.lower() in cp_exclusions:
                    continue

                col_index = 5 + idx
                raw_val = row.iloc[col_index] if col_index < len(row) else 0
                try:
                    val = int(float(str(raw_val).replace(",", "")))
                except (ValueError, TypeError):
                    val = 0
                record[clean_cp] = val
                if val > 0:
                    has_data = True

            if has_data:
                timeline_records.append(record)

        return {"current_snapshot": current_cp_snapshot, "timeline": timeline_records}
    except Exception:
        logger.exception("Error fetching timeline data")
        return empty


def fetch_epic_prices() -> dict[str, int]:
    try:
        if not settings.firebase_database_url:
            return DEFAULT_EPIC_PRICES
        firebase_url = f"{settings.firebase_database_url.rstrip('/')}/epicPrices.json"
        response = requests.get(firebase_url, timeout=5)
        if response.status_code == 200 and response.json():
            return response.json()
    except Exception:
        logger.warning("Failed to fetch epic prices from Firebase, using defaults")
    return DEFAULT_EPIC_PRICES


def get_epic_data() -> dict:
    try:
        if not settings.epic_csv_url:
            return EMPTY_EPIC_PAYLOAD

        inactive_list = get_inactive_cp_list()
        df = pd.read_csv(settings.epic_csv_url)

        if df.empty or df.shape[1] < 5:
            return EMPTY_EPIC_PAYLOAD

        epic_prices = fetch_epic_prices()
        df_slice = df.iloc[:, :5].copy()
        df_slice.columns = ["farm_date", "epic_name", "is_shared", "cp_name", "share_date"]
        df_slice = df_slice.dropna(subset=["epic_name"])
        df_slice = df_slice[df_slice["epic_name"].astype(str).str.strip() != ""]

        unassigned_loot: list[dict] = []
        epics_breakdown: dict[str, dict] = {}
        cp_dict: dict[str, dict] = {}
        all_farmed_epics: list[dict] = []
        total_farmed = 0
        total_shared = 0
        total_value_gb = 0

        for idx, row in df_slice.iterrows():
            epic_name = str(row["epic_name"]).strip()
            raw_shared = (
                str(row["is_shared"]).strip().upper() if pd.notna(row["is_shared"]) else "FALSE"
            )
            is_shared = raw_shared in {"TRUE", "1", "YES"}
            cp_name = str(row["cp_name"]).strip() if pd.notna(row["cp_name"]) else ""
            share_date = str(row["share_date"]).strip() if pd.notna(row["share_date"]) else ""

            farm_date = normalize_epic_date(row["farm_date"])
            # Google Visualization may blank mixed-type dates. Only accept explicit stock
            # rows in that case, never headings, summaries or anonymous checkboxes.
            if not farm_date and not (
                (pd.isna(row["farm_date"]) or not str(row["farm_date"]).strip())
                and raw_shared in {"FALSE", "0", "NO"}
                and pd.notna(row["is_shared"])
                and not cp_name
                and not share_date
                and (epic_name in DEFAULT_EPIC_PRICES or epic_name in epic_prices)
            ):
                continue
            share_date = normalize_epic_date(share_date) or share_date
            is_cp_inactive = cp_name.lower() in inactive_list

            total_farmed += 1
            epic_price = epic_prices.get(epic_name, 0)

            all_farmed_epics.append(
                {
                    "id": f"epic_{idx}_{uuid.uuid4().hex[:8]}",
                    "farm_date": farm_date,
                    "epic_name": epic_name,
                    "is_shared": is_shared,
                    "assigned_cp": (
                        cp_name
                        if (
                            is_shared and cp_name and cp_name.lower() != "nan"
                        )
                        else None
                    ),
                    "share_date": share_date if is_shared else None,
                    "price_gb": epic_price,
                }
            )

            if epic_name not in epics_breakdown:
                epics_breakdown[epic_name] = {"total": 0, "shared": 0, "unassigned": 0}
            epics_breakdown[epic_name]["total"] += 1

            if is_shared:
                total_shared += 1
                total_value_gb += epic_price
                epics_breakdown[epic_name]["shared"] += 1

                if cp_name and cp_name.lower() != "nan" and not is_cp_inactive:
                    if cp_name not in cp_dict:
                        cp_dict[cp_name] = {
                            "cp_name": cp_name,
                            "total_epics": 0,
                            "total_gb": 0,
                            "last_share_date": share_date,
                            "epics_list": [],
                            "epics_count_by_type": {},
                        }
                    cp_dict[cp_name]["total_epics"] += 1
                    cp_dict[cp_name]["total_gb"] += epic_price
                    cp_dict[cp_name]["last_share_date"] = share_date
                    cp_dict[cp_name]["epics_list"].append(
                        {
                            "epic_name": epic_name,
                            "farm_date": farm_date,
                            "share_date": share_date,
                            "price_gb": epic_price,
                        }
                    )
                    current_count = cp_dict[cp_name]["epics_count_by_type"].get(epic_name, 0)
                    cp_dict[cp_name]["epics_count_by_type"][epic_name] = current_count + 1
            else:
                epics_breakdown[epic_name]["unassigned"] += 1
                unassigned_loot.append(
                    {
                        "farm_date": farm_date,
                        "epic_name": epic_name,
                        "price_gb": epic_price,
                    }
                )

        cp_distribution = list(cp_dict.values())
        cp_distribution.sort(key=lambda item: item["total_epics"], reverse=True)

        return {
            "summary": {
                "total_farmed": total_farmed,
                "total_shared": total_shared,
                "unassigned_count": len(unassigned_loot),
                "total_value_gb": total_value_gb,
            },
            "unassigned_loot": unassigned_loot,
            "epics_breakdown": epics_breakdown,
            "cp_distribution": cp_distribution,
            "all_farmed_epics": all_farmed_epics,
            "prices": epic_prices,
        }
    except Exception:
        logger.exception("Error fetching epic data")
        return EMPTY_EPIC_PAYLOAD


def get_summary_cards_data(timeline_records: list[dict]) -> dict:
    empty = {
        "weekly_mvp_cp": "N/A",
        "peak_event_players": 0,
        "peak_event_label": "N/A",
        "weekly_avg_turnout": 0,
        "total_events": 0,
    }
    if not timeline_records:
        return empty

    cp_exclusions = get_cp_ignore_list().union(get_inactive_cp_list())
    total_events = len(timeline_records)
    peak_record = max(timeline_records, key=lambda item: item.get("total_players", 0))
    recent_events_count = 10
    recent_events = (
        timeline_records[-recent_events_count:]
        if len(timeline_records) >= recent_events_count
        else timeline_records
    )
    total_recent_players = sum(event.get("total_players", 0) for event in recent_events)
    weekly_avg_turnout = round(total_recent_players / len(recent_events), 1) if recent_events else 0

    cp_recent_attendance: dict[str, int] = {}
    system_keys = {"date", "action", "event_label", "total_players"}
    for event in recent_events:
        for key, val in event.items():
            if key in system_keys or key.lower() in cp_exclusions:
                continue
            try:
                num_val = int(val)
            except (ValueError, TypeError):
                num_val = 0
            cp_recent_attendance[key] = cp_recent_attendance.get(key, 0) + num_val

    weekly_mvp = (
        max(cp_recent_attendance, key=cp_recent_attendance.get) if cp_recent_attendance else "N/A"
    )

    return {
        "weekly_mvp_cp": weekly_mvp,
        "peak_event_players": peak_record.get("total_players", 0),
        "peak_event_label": peak_record.get("event_label", "N/A"),
        "weekly_avg_turnout": weekly_avg_turnout,
        "total_events": total_events,
    }
