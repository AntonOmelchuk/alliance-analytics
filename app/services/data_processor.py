import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO

import pandas as pd
import requests

from app.core.config import settings
from app.services.attendance_dates import event_dates, utc_today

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


def _fetch_firebase_name_set(endpoint_path: str, *, strict: bool = False) -> set[str]:
    try:
        if not settings.firebase_database_url:
            return set()

        firebase_url = f"{settings.firebase_database_url.rstrip('/')}/{endpoint_path.lstrip('/')}"
        response = requests.get(firebase_url, timeout=5)

        response.raise_for_status()
        data = response.json()
        if data is None:
            return set()
        if not isinstance(data, (dict, list)):
            raise ValueError("Invalid Firebase CP list")
        names: set[str] = set()

        values = data.values() if isinstance(data, dict) else data
        for val in values:
            if isinstance(val, dict) and "name" in val:
                names.add(str(val["name"]).strip().lower())
            elif isinstance(val, str):
                names.add(val.strip().lower())

        return names
    except Exception:
        if strict:
            raise
        logger.warning("Failed to fetch %s from Firebase", endpoint_path, exc_info=True)
        return set()


def get_cp_ignore_list(*, strict: bool = False) -> set[str]:
    return _fetch_firebase_name_set("cp_ignore_list.json", strict=strict)


def get_inactive_cp_list(*, strict: bool = False) -> set[str]:
    return _fetch_firebase_name_set("inactive_cp.json", strict=strict)


def read_dashboard_csv(source, **options) -> pd.DataFrame:
    """Bound time spent waiting for the configured Sheets export."""
    if isinstance(source, str) and source.startswith(("https://", "http://")):
        response = requests.get(source, timeout=(3, 10))
        response.raise_for_status()
        source = BytesIO(response.content)
    return pd.read_csv(source, **options)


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


def analyze_clan_data(df: pd.DataFrame, excluded_cps: set[str] | None = None) -> dict:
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

    if excluded_cps is None:
        excluded_cps = get_cp_ignore_list() | get_inactive_cp_list()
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

    # A totals row is a CP snapshot, not an attendance event. Identical
    # snapshots must count once, including case/edge-whitespace variants.
    df_subset["cp_key"] = df_subset["cp_name_clean"].str.lower()
    df_subset = df_subset.drop_duplicates(
        subset=["cp_key", "points", "gb_pts_ratio"], keep="first"
    ).copy()
    # Different values for the same CP require source reconciliation. Do not
    # guess which snapshot is authoritative or silently discard distinct data.
    if df_subset["cp_key"].duplicated().any():
        logger.warning("Conflicting CP totals rows remain in the source sheet")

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


TIMELINE_FIELDS = {"date", "action", "event_label", "total_players"}
FIRST_CP_COLUMN = 5  # AllyActivities starts its party columns at F.


def _sheet_int(value: object) -> int:
    try:
        return int(float(str(value).replace(",", "")))
    except (ValueError, TypeError, OverflowError):
        return 0


def get_clan_timeline_data(
    df: pd.DataFrame | None = None, excluded_cps: set[str] | None = None
) -> dict:
    empty = {"current_snapshot": [], "timeline": [], "event_dates": []}
    try:
        if df is None:
            df = pd.read_csv(settings.time_series_csv_url, header=None)
        if len(df) < 4 or df.shape[1] <= FIRST_CP_COLUMN:
            return empty

        if excluded_cps is None:
            excluded_cps = get_cp_ignore_list() | get_inactive_cp_list()
        exclusions = excluded_cps | TIMELINE_FIELDS
        # CP slots can be empty or added anywhere to the right. Keep the original
        # column positions for both the points row and every attendance row.
        columns = []
        current_cp_snapshot = []
        for index, raw_name in enumerate(df.iloc[3, FIRST_CP_COLUMN:], start=FIRST_CP_COLUMN):
            name = str(raw_name).strip()
            if pd.isna(raw_name) or not name or name.lower() in exclusions:
                continue
            columns.append((index, name))
            points = _sheet_int(df.iat[2, index])
            if points > 0:
                current_cp_snapshot.append({"cp_name": name, "points": points})

        timeline_records = []
        for row in df.iloc[4:].itertuples(index=False, name=None):
            if pd.isna(row[2]) or not str(row[2]).strip():
                continue
            attendance = {name: _sheet_int(row[index]) for index, name in columns}
            if not any(count > 0 for count in attendance.values()):
                continue

            date_str = str(row[2]).strip()
            action = str(row[1]).strip() if pd.notna(row[1]) else "Event"
            timeline_records.append(
                {
                    "date": date_str,
                    "action": action,
                    "event_label": f"{date_str} - {action}",
                    "total_players": _sheet_int(row[0]),
                    **attendance,
                }
            )

        return {
            "current_snapshot": current_cp_snapshot,
            "timeline": timeline_records,
            "event_dates": event_dates(timeline_records, utc_today()),
        }
    except Exception:
        logger.exception("Error fetching timeline data")
        return empty


def fetch_epic_prices() -> dict[str, int]:
    if not settings.firebase_database_url:
        return DEFAULT_EPIC_PRICES
    firebase_url = f"{settings.firebase_database_url.rstrip('/')}/epicPrices.json"
    response = requests.get(firebase_url, timeout=5)
    response.raise_for_status()
    return response.json() or DEFAULT_EPIC_PRICES


def get_epic_data() -> dict:
    try:
        if not settings.epic_csv_url:
            return EMPTY_EPIC_PAYLOAD

        with ThreadPoolExecutor(max_workers=3) as pool:
            inactive = pool.submit(get_inactive_cp_list, strict=True)
            prices = pool.submit(fetch_epic_prices)
            df = read_dashboard_csv(settings.epic_csv_url)
            inactive_list = inactive.result()
            epic_prices = prices.result()

        if df.empty or df.shape[1] < 5:
            return EMPTY_EPIC_PAYLOAD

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


def get_summary_cards_data(history: dict) -> dict:
    """Keep lifetime totals and use the last seven UTC dates for weekly metrics."""
    timeline_records = history["timeline"]
    empty = {
        "weekly_mvp_cp": "N/A",
        "peak_event_players": 0,
        "peak_event_label": "N/A",
        "weekly_avg_turnout": 0,
        "total_events": 0,
    }
    if not timeline_records:
        return empty

    total_events = len(timeline_records)
    peak_record = max(timeline_records, key=lambda item: item.get("total_players", 0))
    today = utc_today()
    start = (today - timedelta(days=6)).isoformat()
    end = today.isoformat()
    recent_events = [
        row
        for row, day in zip(timeline_records, history["event_dates"], strict=True)
        if day and start <= day <= end
    ]
    total_recent_players = sum(event.get("total_players", 0) for event in recent_events)
    # Round positive counts to the nearest tenth, matching Math.round in the dashboard.
    weekly_avg_turnout = 0.0
    if recent_events:
        count = len(recent_events)
        weekly_avg_turnout = ((total_recent_players * 10 + count // 2) // count) / 10

    cp_recent_attendance: dict[str, int] = {}
    for event in recent_events:
        for key, val in event.items():
            if key in TIMELINE_FIELDS:
                continue
            try:
                num_val = int(val)
            except (ValueError, TypeError):
                num_val = 0
            if num_val > 0:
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
