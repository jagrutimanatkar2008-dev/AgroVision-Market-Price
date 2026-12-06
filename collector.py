
import json
import re
import shutil
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

OUTPUT_FILE = Path("market_prices.json")
BACKUP_FILE = Path("market_prices_backup.json")
LOCATION_FILE = Path("maharashtra_locations.json")

IST = ZoneInfo("Asia/Kolkata")


def normalize(value):
    value = str(value or "").strip().upper()
    value = re.sub(r"[^A-Z0-9]", "", value)
    return value


def load_json(path, default):
    if not path.exists():
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path, data):
    temp = path.with_suffix(".tmp")

    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    temp.replace(path)


def load_location_map():
    data = load_json(LOCATION_FILE, {})
    result = {}

    for district in data.get("districts", []):
        district_name = district.get("district_english", "")

        for taluka in district.get("talukas", []):
            code = str(taluka.get("taluka_code", "")).strip()

            result[code] = {
                "district": district_name,
                "taluka": taluka.get("taluka_english", "")
            }

    return result


def record_key(record):
    return (
        str(record.get("market_code", "")).strip(),
        str(record.get("date", "")).strip(),
        normalize(record.get("commodity")),
        normalize(record.get("variety")),
        normalize(record.get("unit"))
    )


def valid_record(record):
    required = [
        "date",
        "commodity",
        "market",
        "market_code",
        "min_price",
        "max_price",
        "modal_price"
    ]

    if not all(str(record.get(k, "")).strip() for k in required):
        return False

    try:
        minimum = float(record["min_price"])
        maximum = float(record["max_price"])
        modal = float(record["modal_price"])

        if minimum < 0 or maximum < minimum:
            return False

        if modal < minimum or modal > maximum:
            return False

    except (ValueError, TypeError):
        return False

    return True


def merge_records(old_records, new_records):
    merged = {}

    for record in old_records:
        if valid_record(record):
            merged[record_key(record)] = record

    added = 0

    for record in new_records:
        if not valid_record(record):
            continue

        key = record_key(record)

        if key not in merged:
            added += 1

        merged[key] = record

    records = list(merged.values())

    records.sort(
        key=lambda r: (
            datetime.strptime(r["date"], "%d/%m/%Y"),
            r.get("market", ""),
            r.get("commodity", "")
        ),
        reverse=True
    )

    return records, added


def get_summary(records):
    today = datetime.now(IST).strftime("%d/%m/%Y")

    today_records = [
        r for r in records
        if r.get("date") == today
    ]

    dates = []

    for record in records:
        try:
            dates.append(
                datetime.strptime(record["date"], "%d/%m/%Y")
            )
        except (ValueError, TypeError):
            pass

    latest_date = (
        max(dates).strftime("%d/%m/%Y")
        if dates else None
    )

    return {
        "india_date": today,
        "latest_price_date": latest_date,
        "today_records_count": len(today_records),
        "today_markets_count": len({
            r.get("market_code") for r in today_records
        }),
        "total_records": len(records)
    }


def build_crop_master(records):
    crops = {}

    for record in records:
        name = str(record.get("commodity", "")).strip()

        if name:
            crops[normalize(name)] = name

    return sorted(crops.values())


def main():
    if not OUTPUT_FILE.exists():
        old_data = {}
    else:
        old_data = load_json(OUTPUT_FILE, {})

    old_records = old_data.get("records", [])

    # तुझ्या जुन्या collector मधील fetch_market()
    # आणि load_market_codes() वापरून नवीन records मिळव.
    market_codes = load_market_codes()

    new_records = []
    successful = 0
    failed = []

    for market_code, market_name in market_codes:
        try:
            records = fetch_market(market_code, market_name)

            if records is None:
                raise RuntimeError("No response")

            new_records.extend(records)
            successful += 1

        except Exception as exc:
            failed.append({
                "market": market_name,
                "code": str(market_code),
                "error": str(exc)
            })

    merged, added = merge_records(
        old_records,
        new_records
    )

    # नवीन records नसल्यास आधीचा डेटा पुसू नको.
    if not merged:
        raise RuntimeError("No valid records. Existing data preserved.")

    summary = get_summary(merged)

    output = {
        "source": "MSAMB",
        "source_url": "https://www.msamb.com/ApmcDetail/APMCPriceInformation",
        "updated_at": datetime.now(IST).isoformat(),
        **summary,
        "new_records": len(new_records),
        "new_distinct_records_added": added,
        "previous_records": len(old_records),
        "total_markets": len(market_codes),
        "successful_markets": successful,
        "failed_markets_count": len(failed),
        "failed_markets": failed,
        "crop_master": build_crop_master(merged),
        "records": merged
    }

    if BACKUP_FILE.exists():
        BACKUP_FILE.unlink()

    if OUTPUT_FILE.exists():
        shutil.copy2(OUTPUT_FILE, BACKUP_FILE)

    save_json(OUTPUT_FILE, output)

    print(json.dumps({
        "status": "success",
        "today": summary["india_date"],
        "latest_price_date": summary["latest_price_date"],
        "today_records": summary["today_records_count"],
        "new_records_added": added,
        "total_records": len(merged),
        "failed_markets": len(failed)
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
