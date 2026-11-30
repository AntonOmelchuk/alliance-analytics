import logging
import random

import pandas as pd
from firebase_admin import db

from app.core.config import settings
from app.core.sheets import parse_numeric

logger = logging.getLogger(__name__)


def get_irongates_members() -> dict:
    try:
        firebase_data = db.reference("iron_gates_members").get()
        members_list: list[dict] = []

        if firebase_data:
            if isinstance(firebase_data, dict):
                for key, val in firebase_data.items():
                    if isinstance(val, dict):
                        members_list.append({"id": key, **val})
                    else:
                        members_list.append({"id": key, "name": val})
            elif isinstance(firebase_data, list):
                members_list = [member for member in firebase_data if member is not None]

        if not settings.vryo_table_url:
            return {"status": "error", "message": "VRYO_TABLE_URL is not configured"}

        df_vryo = pd.read_csv(settings.vryo_table_url, header=None)
        extra_data_map: dict[str, dict] = {}

        if df_vryo.shape[1] >= 24:
            for _, row in df_vryo.iterrows():
                name_val = row.iloc[18]
                if pd.isna(name_val):
                    continue
                clean_name = str(name_val).strip().lower()
                extra_data_map[clean_name] = {
                    "balance": _as_int_or_float(parse_numeric(row.iloc[19])),
                    "all_points": parse_numeric(row.iloc[22]),
                }

        enriched_members = []
        for member in members_list:
            if not isinstance(member, dict):
                continue
            member_name = member.get("name", "")
            if member_name:
                extras = extra_data_map.get(str(member_name).strip().lower(), {})
                member["balance"] = extras.get("balance", 0)
                member["all_points"] = extras.get("all_points", 0)
            enriched_members.append(member)

        return {"status": "success", "data": enriched_members}
    except Exception as exc:
        logger.exception("Error fetching Iron Gates members")
        return {"status": "error", "message": str(exc), "data": []}


def get_iron_gates_points(csv_url: str | None) -> int | float:
    try:
        if not csv_url:
            return 0
        df_points = pd.read_csv(csv_url, header=None)
        if len(df_points) < 3 or df_points.shape[1] < 3:
            return 0

        for i in range(2, len(df_points)):
            row = df_points.iloc[i]
            cp_name = row.iloc[1]
            if pd.isna(cp_name):
                continue
            if "irongates" in str(cp_name).replace(" ", "").strip().lower():
                return _as_int_or_float(parse_numeric(row.iloc[2]))
        return 0
    except Exception:
        logger.exception("Error fetching Iron Gates points")
        return 0


def calculate_top_players_last_30(df_tab2: pd.DataFrame) -> list[dict]:
    try:
        if df_tab2.empty or df_tab2.shape[1] < 6:
            return []

        valid_events = []
        for _, row in df_tab2.iloc[4:].iterrows():
            date_val, action_val, pts_activity_val = row.iloc[1], row.iloc[0], row.iloc[3]
            if pd.isna(date_val) or pd.isna(action_val) or pd.isna(pts_activity_val):
                continue
            if parse_numeric(pts_activity_val) > 0:
                valid_events.append(row)

        last_events = valid_events[-30:] if len(valid_events) >= 30 else valid_events
        header_row = df_tab2.iloc[0]
        player_col_indexes: dict[str, int] = {}

        for col_idx in range(5, df_tab2.shape[1]):
            col_name = str(header_row.iloc[col_idx]).strip()
            if not col_name or "driver" in col_name.lower():
                break
            player_col_indexes[col_name] = col_idx

        player_attendance = {name: 0 for name in player_col_indexes}
        for row in last_events:
            for player, col_idx in player_col_indexes.items():
                if pd.notna(row.iloc[col_idx]) and parse_numeric(row.iloc[col_idx]) > 0:
                    player_attendance[player] += 1

        sorted_players = sorted(
            [{"name": name, "score": score} for name, score in player_attendance.items()],
            key=lambda item: item["score"],
            reverse=True,
        )

        ranked_players = []
        current_rank = 1
        for i, player in enumerate(sorted_players):
            if i > 0 and player["score"] < sorted_players[i - 1]["score"]:
                current_rank = i + 1
            ranked_players.append(
                {"name": player["name"], "score": player["score"], "rank": current_rank}
            )

        random.shuffle(ranked_players)
        return ranked_players
    except Exception:
        logger.exception("Error calculating top players")
        return []


def get_last_iron_gates_epic(epic_csv_url: str | None) -> dict | None:
    try:
        if not epic_csv_url:
            return None
        df_epics_history = pd.read_csv(epic_csv_url, header=None)
        if len(df_epics_history) < 2 or df_epics_history.shape[1] < 5:
            return None

        for i in range(len(df_epics_history) - 1, 0, -1):
            row = df_epics_history.iloc[i]
            cp_name = row.iloc[3]
            if pd.isna(cp_name):
                continue
            if "irongates" in str(cp_name).replace(" ", "").strip().lower() and pd.notna(
                row.iloc[1]
            ):
                return {
                    "epic_name": str(row.iloc[1]).strip(),
                    "date": str(row.iloc[4]).strip() if pd.notna(row.iloc[4]) else "",
                }
        return None
    except Exception:
        logger.exception("Error fetching last Iron Gates epic")
        return None


def get_dashboard_data() -> dict:
    try:
        if not settings.cp_sheet_tab1_url:
            raise ValueError("CP_SHEET_TAB1_URL is not set in environment variables.")

        df_tab1 = pd.read_csv(settings.cp_sheet_tab1_url, header=None)
        cp_members: list[str] = []
        if df_tab1.shape[0] > 1 and df_tab1.shape[1] > 1:
            for idx in range(1, len(df_tab1)):
                val = df_tab1.iloc[idx, 1]
                if pd.isna(val):
                    continue
                val_str = str(val).strip()
                val_lower = val_str.lower()
                if "driver" in val_lower:
                    break
                if val_str and val_lower != "nan":
                    cp_members.append(val_str)

        avg_attendance = 0.0
        try:
            val_c36 = df_tab1.iloc[45, 2]
            if pd.notna(val_c36):
                avg_attendance = float(str(val_c36).replace(",", "").strip())
        except Exception:
            pass

        total_events_count = 0
        last_played_event = None
        top_players: list[dict] = []
        all_events: list[dict] = []

        if settings.cp_sheet_tab2_url:
            df_tab2 = pd.read_csv(settings.cp_sheet_tab2_url, header=None)
            if df_tab2.shape[1] > 0:
                events_col = df_tab2.iloc[1:, 0]
                total_events_count = sum(
                    1 for val in events_col if pd.notna(val) and str(val).strip().lower() != "nan"
                )

            if df_tab2.shape[1] > 5:
                for _, row in df_tab2.iloc[4:].iterrows():
                    date_val, action_val, pts_val = row.iloc[1], row.iloc[0], row.iloc[3]
                    p_val = parse_numeric(pts_val) if pd.notna(pts_val) else 0
                    if pd.notna(date_val) and pd.notna(action_val) and p_val > 0:
                        all_events.append(
                            {
                                "name": str(action_val).strip(),
                                "date": str(date_val).strip(),
                                "points": str(p_val).strip(),
                            }
                        )
                if all_events:
                    last_played_event = all_events[-1]

            raw_top_players = calculate_top_players_last_30(df_tab2)
            top_players = [
                player for player in raw_top_players if float(player.get("score", 0)) > 0
            ]

        received_epics_count = 0
        if settings.vryo_table_url:
            df_epics = pd.read_csv(settings.vryo_table_url, header=None)
            if df_epics.shape[1] > 21:
                for cell_val in df_epics.iloc[2:26, 21]:
                    if pd.notna(cell_val):
                        received_epics_count += len(str(cell_val).split())

        return {
            "success": True,
            "data": {
                "members_count": len(cp_members),
                "members_list": cp_members,
                "total_cp_ap": get_iron_gates_points(settings.sheet_csv_url),
                "avg_attendance": avg_attendance,
                "total_events_count": total_events_count,
                "received_epics_count": received_epics_count,
                "last_epic": get_last_iron_gates_epic(settings.epic_csv_url),
                "last_played_event": last_played_event,
                "top_players_last_30": top_players,
                "all_events": all_events,
            },
        }
    except Exception as exc:
        logger.exception("Error building Iron Gates dashboard")
        return {"success": False, "error": str(exc)}


def _as_int_or_float(value: float) -> int | float:
    if float(value).is_integer():
        return int(value)
    return value
