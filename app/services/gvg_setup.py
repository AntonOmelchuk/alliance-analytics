import pandas as pd

from app.core.config import settings
from app.core.sheets import fetch_csv


def get_gvg_setup_roster() -> dict:
    df = fetch_csv(settings.gvg_setup_sheet_url, header=None)
    if df.empty:
        raise ValueError("Could not load GvG setup spreadsheet data.")

    roster: list[dict] = []
    cardinal_heals: dict[str, list[str]] = {}
    start_row = 2
    end_row = min(23, df.shape[0])

    for row_idx in range(start_row, end_row):
        row = df.iloc[row_idx]
        x_col_val = str(row.iloc[0]).strip() if len(row) > 0 and pd.notna(row.iloc[0]) else ""
        try:
            num_val = int(float(x_col_val))
            if not (1 <= num_val <= 9):
                continue
        except (ValueError, TypeError):
            continue

        name = str(row.iloc[1]).strip() if len(row) > 1 and pd.notna(row.iloc[1]) else ""
        if not name or name.lower() in {"nan", ""}:
            continue

        gvg_class = str(row.iloc[14]).strip() if len(row) > 14 and pd.notna(row.iloc[14]) else ""
        if gvg_class.lower() in {"nan", ""}:
            gvg_class = "Unknown"

        info = str(row.iloc[16]).strip() if len(row) > 16 and pd.notna(row.iloc[16]) else ""
        if info.lower() in {"nan", ""}:
            info = ""

        assigned_bishop = (
            str(row.iloc[17]).strip() if len(row) > 17 and pd.notna(row.iloc[17]) else ""
        )
        if assigned_bishop.lower() in {"nan", ""}:
            assigned_bishop = ""

        roster.append(
            {
                "name": name,
                "class": gvg_class,
                "info": info,
                "assigned_bishop": assigned_bishop,
            }
        )
        if assigned_bishop:
            cardinal_heals.setdefault(assigned_bishop, []).append(name)

    final_roster = [
        {**member, "heal_targets": cardinal_heals.get(member["name"], [])} for member in roster
    ]
    return {
        "status": "success",
        "total_members": len(final_roster),
        "roster": final_roster,
    }
