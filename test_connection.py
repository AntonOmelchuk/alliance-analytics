import os

from dotenv import load_dotenv

from app.services.data_processor import analyze_clan_data, get_data_from_csv

load_dotenv()


def main() -> None:
    csv_url = os.getenv("SHEET_CSV_URL")
    if not csv_url:
        print("Error: SHEET_CSV_URL not found in .env")
        return

    print(f"URL found: {csv_url}")
    print("Attempting to fetch data...")

    df = get_data_from_csv()
    stats = analyze_clan_data(df)
    summary = stats.get("summary", {})

    print("--- CP Statistics ---")
    print(f"Total CPs: {summary.get('total_cps')}")
    print(f"Total points: {summary.get('total_points')}")
    print(f"Top CP: {summary.get('top_cp')}")

    if not df.empty:
        print(f"Success. Data loaded. Rows: {len(df)}")
    else:
        print("Failed to load data.")


if __name__ == "__main__":
    main()
