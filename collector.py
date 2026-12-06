
import ast
import json
import re
import shutil
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup


# =========================================================
# CONFIGURATION
# =========================================================

BASE_URL = "https://www.msamb.com"

PAGE_URL = (
    BASE_URL + "/ApmcDetail/APMCPriceInformation"
)

DATA_URL = (
    BASE_URL + "/ApmcDetail/DataGridBind"
)

MARKET_LIST_URL = (
    "https://raw.githubusercontent.com/"
    "vicharanashala/Mandi/main/utils/maharashtra.py"
)

OUTPUT_FILE = Path("market_prices.json")
BACKUP_FILE = Path("market_prices_backup.json")
LOCATION_FILE = Path("maharashtra_locations.json")

IST = ZoneInfo("Asia/Kolkata")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    ),
    "Referer": PAGE_URL,
    "Accept": "text/html,application/json,*/*",
    "X-Requested-With": "XMLHttpRequest"
}

session = requests.Session()
session.headers.update(HEADERS)


# =========================================================
# HELPERS
# =========================================================

def normalize(value):
    value = str(value or "").strip().upper()
    value = re.sub(r"[^A-Z0-9]", "", value)
    return value


def clean(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "").replace("\xa0", " ")
    ).strip()


def load_json(path, default):
    if not path.exists():
        return default

    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path, data):
    temporary = path.with_suffix(".tmp")

    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2
        )

    temporary.replace(path)


def parse_date(value):
    value = clean(value)

    patterns = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d.%m.%Y"
    ]

    for pattern in patterns:
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue

    match = re.search(
        r"\d{2}[/-]\d{2}[/-]\d{4}",
        value
    )

    if match:
        for pattern in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(
                    match.group(0), pattern
                )
            except ValueError:
                pass

    return None


def extract_html(response):
    content = response.text.strip()

    try:
        data = response.json()

        if isinstance(data, str):
            return data

        if isinstance(data, dict):
            for key in (
                "data",
                "html",
                "result",
                "response",
                "message"
            ):
                value = data.get(key)

                if isinstance(value, str) and "<" in value:
                    return value

    except (ValueError, json.JSONDecodeError):
        pass

    if content.startswith('"') and content.endswith('"'):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

    return content


# =========================================================
# MARKET MASTER
# =========================================================

def load_market_codes():
    print("Downloading Maharashtra market master...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=45
    )

    response.raise_for_status()

    source = response.text

    match = re.search(
        r"mandi_code\s*=\s*(\[[\s\S]*?\])",
        source
    )

    if not match:
        raise RuntimeError(
            "mandi_code list not found"
        )

    market_list = ast.literal_eval(match.group(1))

    markets = []

    for item in market_list:

        if not isinstance(item, dict):
            continue

        name = clean(item.get("text"))
        code = clean(item.get("value"))

        if not name or not code:
            continue

        markets.append({
            "market": name,
            "code": code
        })

    if not markets:
        raise RuntimeError(
            "No markets found in market master"
        )

    unique = {}

    for market in markets:
        unique[market["code"]] = market

    result = list(unique.values())

    print("Markets loaded:", len(result))

    return result


# =========================================================
# LOCATION MASTER
# =========================================================

def load_location_map():
    data = load_json(LOCATION_FILE, {})

    result = {}

    for district in data.get("districts", []):

        district_name = clean(
            district.get("district_english")
        )

        for taluka in district.get("talukas", []):

            taluka_name = clean(
                taluka.get("taluka_english")
            )

            if not taluka_name:
                continue

            key = normalize(taluka_name)

            result.setdefault(key, []).append({
                "district": district_name,
                "taluka": taluka_name
            })

    return result


# Explicit mappings based on market records already verified
# in the user's supplied JSON. Add further verified codes here.

MARKET_LOCATION_OVERRIDES = {
    "086": ("Gondia", "Amgaon"),
    "079": ("Amravati", "Achalpur"),
    "007": ("Ahilyanagar", "Nagar"),
    "184": ("Latur", "Ahmedpur"),
    "001": ("Solapur", "Malshiras"),
    "010": ("Akola", "Akola"),
    "127": ("Raigad", "Alibag"),
    "012": ("Amravati", "Amravati"),
    "01201": ("Amravati", "Amravati"),
    "046": ("Gadchiroli", "Armori"),
    "04601": ("Gadchiroli", "Desaiganj"),
    "134": ("Thane", "Bhiwandi"),
    "074": ("Nanded", "Bhokar"),
    "072": ("Jalna", "Bhokardan"),
    "149": ("Jalgaon", "Bhusawal"),
    "039": ("Chandrapur", "Chandrapur"),
    "03901": ("Chandrapur", "Chandrapur"),
    "035": (
        "Chhatrapati Sambhajinagar",
        "Chhatrapati Sambhajinagar"
    ),
    "252": ("Chandrapur", "Chimur"),
    "014": ("Dhule", "Dhule")
}


def map_market_location(market, code, location_map):
    code = str(code).strip()

    if code in MARKET_LOCATION_OVERRIDES:
        district, taluka = MARKET_LOCATION_OVERRIDES[code]

        return {
            "district": district,
            "taluka": taluka
        }

    # Use only exact, unique taluka matches.
    # Never guess when a taluka name occurs in multiple districts.

    key = normalize(market)

    candidates = location_map.get(key, [])

    if len(candidates) == 1:
        return candidates[0]

    return {
        "district": "",
        "taluka": ""
    }


# =========================================================
# FETCH MARKET PRICES
# =========================================================

def fetch_market(market_code, market_name):
    params = {
        "commodityCode": "null",
        "apmcCode": str(market_code)
    }

    response = session.get(
        DATA_URL,
        params=params,
        timeout=60
    )

    response.raise_for_status()

    html = extract_html(response)

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    rows = soup.select("tr")

    records = []
    current_date = None

    for row in rows:

        # Date heading row
        date_cell = row.select_one("td[colspan]")

        if date_cell:
            date_text = clean(
                date_cell.get_text(" ", strip=True)
            )

            parsed = parse_date(date_text)

            if parsed:
                current_date = parsed.strftime("%d/%m/%Y")

            continue

        cells = [
            clean(cell.get_text(" ", strip=True))
            for cell in row.select("td")
        ]

        if len(cells) != 7:
            continue

        if not current_date:
            continue

        commodity = cells[0]
        variety = cells[1]
        unit = cells[2]
        arrival = cells[3]
        min_price = cells[4]
        max_price = cells[5]
        modal_price = cells[6]

        if not commodity:
            continue

        # Ignore headings and non-price rows
        try:
            arrival_number = float(
                arrival.replace(",", "")
            )

            minimum = float(
                min_price.replace(",", "")
            )

            maximum = float(
                max_price.replace(",", "")
            )

            modal = float(
                modal_price.replace(",", "")
            )

        except (ValueError, TypeError):
            continue

        if minimum < 0 or maximum < minimum:
            continue

        if not minimum <= modal <= maximum:
            continue

        records.append({
            "date": current_date,
            "commodity": commodity,
            "market": market_name,
            "market_code": str(market_code),
            "variety": variety or "---",
            "unit": unit,
            "arrival": arrival,
            "min_price": min_price,
            "max_price": max_price,
            "modal_price": modal_price
        })

    return records


# =========================================================
# RECORD VALIDATION AND MERGING
# =========================================================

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

    if not all(
        clean(record.get(field))
        for field in required
    ):
        return False

    parsed_date = parse_date(record["date"])

    if not parsed_date:
        return False

    try:
        minimum = float(record["min_price"])
        maximum = float(record["max_price"])
        modal = float(record["modal_price"])

        if minimum < 0:
            return False

        if maximum < minimum:
            return False

        if modal < minimum or modal > maximum:
            return False

    except (ValueError, TypeError):
        return False

    return True


def record_key(record):
    return (
        str(record.get("market_code", "")).strip(),
        str(record.get("date", "")).strip(),
        normalize(record.get("commodity")),
        normalize(record.get("variety")),
        normalize(record.get("unit"))
    )


def merge_records(old_records, new_records):
    merged = {}

    for record in old_records:

        if not valid_record(record):
            continue

        merged[record_key(record)] = record

    added = 0
    updated = 0

    for record in new_records:

        if not valid_record(record):
            continue

        key = record_key(record)

        if key not in merged:
            added += 1
        elif merged[key] != record:
            updated += 1

        merged[key] = record

    records = list(merged.values())

    records.sort(
        key=lambda item: (
            parse_date(item["date"]) or datetime.min,
            item.get("market", ""),
            item.get("commodity", "")
        ),
        reverse=True
    )

    return records, added, updated


# =========================================================
# MAIN
# =========================================================

def main():

    started_at = datetime.now(IST)

    print("=" * 55)
    print("AGROVISION MSAMB MARKET PRICE COLLECTOR")
    print("Started:", started_at.isoformat())
    print("=" * 55)

    old_data = load_json(
        OUTPUT_FILE,
        {}
    )

    old_records = old_data.get(
        "records",
        []
    )

    if not isinstance(old_records, list):
        old_records = []

    location_map = load_location_map()

    markets = load_market_codes()

    new_records = []
    successful_markets = []
    failed_markets = []

    for index, market in enumerate(markets, start=1):

        market_name = market["market"]
        market_code = market["code"]

        print(
            f"[{index}/{len(markets)}] "
            f"{market_name} ({market_code})"
        )

        try:
            records = fetch_market(
                market_code,
                market_name
            )

            location = map_market_location(
                market_name,
                market_code,
                location_map
            )

            for record in records:
                record["district"] = location["district"]
                record["taluka"] = location["taluka"]

            new_records.extend(records)

            successful_markets.append({
                "market": market_name,
                "code": market_code,
                "records": len(records)
            })

            print("  Records:", len(records))

        except Exception as error:

            failed_markets.append({
                "market": market_name,
                "code": market_code,
                "error": str(error)
            })

            print("  ERROR:", error)

        time.sleep(0.15)

    # Do not replace the existing file when every market fails.
    if not successful_markets:
        raise RuntimeError(
            "All market requests failed. Existing data preserved."
        )

    # Preserve old location mapping where new mapping is blank.
    old_locations = {}

    for record in old_records:
        code = str(record.get("market_code", "")).strip()

        if code:
            old_locations[code] = {
                "district": record.get("district", ""),
                "taluka": record.get("taluka", "")
            }

    for record in new_records:

        code = str(record.get("market_code", "")).strip()

        if not record.get("district") and code in old_locations:
            record["district"] = old_locations[code]["district"]

        if not record.get("taluka") and code in old_locations:
            record["taluka"] = old_locations[code]["taluka"]

    merged, added, updated = merge_records(
        old_records,
        new_records
    )

    if not merged:
        raise RuntimeError(
            "No valid price records. Existing data preserved."
        )

    today = datetime.now(IST).strftime("%d/%m/%Y")

    today_records = [
        record for record in merged
        if record.get("date") == today
    ]

    dates = [
        parse_date(record["date"])
        for record in merged
        if parse_date(record["date"])
    ]

    latest_date = (
        max(dates).strftime("%d/%m/%Y")
        if dates else None
    )

    crop_master = sorted({
        record["commodity"]
        for record in merged
        if record.get("commodity")
    })

    unmapped = []

    for market in markets:

        code = market["code"]

        location = map_market_location(
            market["market"],
            code,
            location_map
        )

        if not location["district"] or not location["taluka"]:
            unmapped.append({
                "market": market["market"],
                "code": code,
                "district": location["district"],
                "taluka": location["taluka"]
            })

    markets_with_today_prices = {
        record["market_code"]
        for record in today_records
    }

    markets_without_today = [
        {
            "market": market["market"],
            "code": market["code"]
        }
        for market in markets
        if market["code"] not in markets_with_today_prices
    ]

    output = {
        "source": "MSAMB",
        "source_url": (
            "https://www.msamb.com/"
            "ApmcDetail/APMCPriceInformation"
        ),
        "updated_at": datetime.now(IST).isoformat(),
        "india_date": today,
        "latest_price_date": latest_date,
        "today_records_count": len(today_records),
        "today_markets_count": len(markets_with_today_prices),
        "total_records": len(merged),
        "new_records": len(new_records),
        "new_distinct_records_added": added,
        "updated_records": updated,
        "previous_records": len(old_records),
        "total_markets": len(markets),
        "successful_markets": len(successful_markets),
        "failed_markets_count": len(failed_markets),
        "unmapped_markets_count": len(unmapped),
        "markets_without_today_prices_count": len(markets_without_today),
        "failed_markets": failed_markets,
        "unmapped_markets": unmapped,
        "markets_without_today_prices": markets_without_today,
        "crop_master": crop_master,
        "records": merged
    }

    # Backup current file before replacing it.
    if OUTPUT_FILE.exists():
        shutil.copy2(
            OUTPUT_FILE,
            BACKUP_FILE
        )

    save_json(
        OUTPUT_FILE,
        output
    )

    print("\n" + "=" * 55)
    print("COLLECTION COMPLETED")
    print("=" * 55)

    print("India date:", today)
    print("Latest price date:", latest_date)
    print("Markets:", len(markets))
    print("Successful:", len(successful_markets))
    print("Failed:", len(failed_markets))
    print("New records:", len(new_records))
    print("New distinct records:", added)
    print("Updated records:", updated)
    print("Total records:", len(merged))
    print("Today's records:", len(today_records))
    print("Today's markets:", len(markets_with_today_prices))
    print("Unmapped markets:", len(unmapped))

    print("\nOutput saved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
