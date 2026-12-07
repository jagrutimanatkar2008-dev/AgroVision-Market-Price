
import ast
import json
import re
import shutil
import time
import os
import tempfile
import logging
from datetime import datetime
from pathlib import Path
from collections import defaultdict

import requests
from bs4 import BeautifulSoup


# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

PRICE_FILE = BASE_DIR / "market_prices.json"
BACKUP_FILE = BASE_DIR / "market_prices_backup.json"
LOCATION_FILE = BASE_DIR / "maharashtra_locations.json"

MSAMB_PAGE = "https://www.msamb.com/ApmcDetail/APMCPriceInformation"
MSAMB_DATA_URL = "https://www.msamb.com/ApmcDetail/DataGridBind"

MARKET_LIST_URL = (
    "https://raw.githubusercontent.com/"
    "vicharanashala/Mandi/main/utils/maharashtra.py"
)

LOCATION_URL = (
    "https://raw.githubusercontent.com/"
    "jagrutimanatkar2008-dev/AgroVision-Market-Price/"
    "refs/heads/main/maharashtra_locations.json"
)

SOURCE_URL = (
    "https://www.msamb.com/ApmcDetail/APMCPriceInformation"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    ),
    "Referer": MSAMB_PAGE,
    "X-Requested-With": "XMLHttpRequest",
}

TIMEOUT = 35
REQUEST_DELAY = 0.15

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =========================================================
# COMMON HELPERS
# =========================================================

def clean(value):
    if value is None:
        return ""

    value = str(value).replace("\xa0", " ")
    value = re.sub(r"\s+", " ", value)

    return value.strip()


def normalize(value):
    value = clean(value).lower()
    value = re.sub(r"[^a-z0-9]", "", value)

    return value


def safe_number(value):
    value = clean(value)

    if not value:
        return ""

    value = value.replace(",", "")
    value = value.replace("₹", "")
    value = value.replace("Rs.", "")
    value = value.replace("Rs", "").strip()

    if value in ("-", "--", "NA", "N/A"):
        return ""

    return value


def parse_date(value):
    value = clean(value)

    formats = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d.%m.%Y",
        "%d/%m/%y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass

    match = re.search(
        r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})",
        value
    )

    if match:
        day, month, year = match.groups()

        try:
            return datetime(
                int(year), int(month), int(day)
            ).strftime("%Y-%m-%d")
        except ValueError:
            pass

    return value


def today_india():
    # GitHub Actions runner generally uses UTC.
    # India is UTC + 5:30.
    from datetime import timezone, timedelta

    india_tz = timezone(timedelta(hours=5, minutes=30))

    return datetime.now(india_tz)


# =========================================================
# JSON HELPERS
# =========================================================

def load_json(path):
    if not path.exists():
        return {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)

    except Exception as error:
        logging.error("JSON read error %s: %s", path, error)
        return {}


def save_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, temp_path = tempfile.mkstemp(
        prefix="market_prices_",
        suffix=".tmp",
        dir=str(path.parent)
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=2
            )

        os.replace(temp_path, path)

    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


# =========================================================
# MARKET LIST
# =========================================================

def load_markets():
    logging.info("Loading Maharashtra market list...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    source = response.text

    match = re.search(
        r"mandi_code\s*=\s*(\[[\s\S]*?\])",
        source
    )

    if not match:
        raise RuntimeError(
            "Could not find mandi_code list in market source"
        )

    markets = ast.literal_eval(match.group(1))

    result = []

    for item in markets:
        name = clean(item.get("text"))
        code = clean(item.get("value"))

        if name and code:
            result.append({
                "market": name,
                "market_code": code
            })

    logging.info("Markets loaded: %s", len(result))

    return result


# =========================================================
# DISTRICT / TALUKA LOCATION MAP
# =========================================================

def load_location_file():
    if LOCATION_FILE.exists():
        data = load_json(LOCATION_FILE)

        if data.get("districts"):
            return data

    logging.info("Downloading Maharashtra locations...")

    response = session.get(
        LOCATION_URL,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    save_json_atomic(LOCATION_FILE, data)

    return data


def build_location_map(location_data):
    result = defaultdict(list)

    for district in location_data.get("districts", []):
        district_name = clean(
            district.get("district_english")
        )

        for taluka in district.get("talukas", []):
            taluka_name = clean(
                taluka.get("taluka_english")
            )

            if district_name and taluka_name:
                result[normalize(taluka_name)].append({
                    "district": district_name,
                    "taluka": taluka_name
                })

    return result


# Some market names differ from taluka names.
# Add verified mappings here when necessary.
MARKET_LOCATION_OVERRIDES = {
    "AURADSHAHAJANI": ("Latur", "Ausa"),
    "NANDED": ("Nanded", "Nanded"),
    "WASHIM": ("Washim", "Washim"),
    "AMRAVATI": ("Amravati", "Amravati"),
    "AKOLA": ("Akola", "Akola"),
    "YAVATMAL": ("Yavatmal", "Yavatmal"),
    "HINGOLI": ("Hingoli", "Hingoli"),
    "PARBHANI": ("Parbhani", "Parbhani"),
    "LATUR": ("Latur", "Latur"),
    "RISOD": ("Washim", "Risod"),
    "MANGRULPEER": ("Washim", "Mangrulpir"),
    "KARANJA": ("Washim", "Karanja"),
    "MALEGAONWASHIM": ("Washim", "Malegaon"),
}


def map_market_location(market_name, location_map):
    market_key = normalize(market_name)

    if market_key in MARKET_LOCATION_OVERRIDES:
        district, taluka = MARKET_LOCATION_OVERRIDES[market_key]

        return {
            "district": district,
            "taluka": taluka
        }

    matches = location_map.get(market_key, [])

    if len(matches) == 1:
        return matches[0]

    # Try exact normalized match only.
    # Do not guess when multiple talukas share the same name.
    return {
        "district": "",
        "taluka": ""
    }


# =========================================================
# DATE DETECTION IN MSAMB HTML
# =========================================================

def find_date_in_text(text):
    text = clean(text)

    patterns = [
        r"\b\d{2}/\d{2}/\d{4}\b",
        r"\b\d{2}-\d{2}-\d{4}\b",
        r"\b\d{4}-\d{2}-\d{2}\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            return parse_date(match.group(0))

    return ""


# =========================================================
# TABLE HEADER DETECTION
# =========================================================

HEADER_ALIASES = {
    "commodity": [
        "commodity", "crop", "commodity name",
        "वस्तू", "शेतमाल"
    ],
    "variety": [
        "variety", "प्रकार", "जात"
    ],
    "unit": [
        "unit", "एकक"
    ],
    "arrival": [
        "arrival", "arrivals", "आवक"
    ],
    "min_price": [
        "min price", "minimum price", "किमान दर"
    ],
    "max_price": [
        "max price", "maximum price", "कमाल दर"
    ],
    "modal_price": [
        "modal price", "average price", "मोडल दर"
    ],
}


def detect_header_map(table):
    header_row = table.find("tr")

    if not header_row:
        return {}

    cells = header_row.find_all(["th", "td"])

    headers = [
        normalize(cell.get_text(" ", strip=True))
        for cell in cells
    ]

    mapping = {}

    for field, aliases in HEADER_ALIASES.items():
        for index, header in enumerate(headers):
            for alias in aliases:
                if normalize(alias) == header:
                    mapping[field] = index
                    break

            if field in mapping:
                break

    return mapping


# =========================================================
# MSAMB RESPONSE PARSER
# =========================================================

def parse_market_html(html, market):
    soup = BeautifulSoup(html, "html.parser")

    records = []
    current_date = ""

    tables = soup.find_all("table")

    if not tables:
        logging.warning(
            "No HTML table found for %s",
            market["market"]
        )

    for table in tables:
        header_map = detect_header_map(table)

        rows = table.find_all("tr")

        for row in rows:
            cells = row.find_all(["td", "th"])

            if not cells:
                continue

            texts = [
                clean(cell.get_text(" ", strip=True))
                for cell in cells
            ]

            row_text = " ".join(texts)

            detected_date = find_date_in_text(row_text)

            if detected_date:
                current_date = detected_date

                # Date heading row is not a price record.
                if len(cells) <= 2:
                    continue

            if not current_date:
                continue

            if len(cells) < 7:
                continue

            # Skip table header rows.
            normalized_text = normalize(row_text)

            if "commodity" in normalized_text and "price" in normalized_text:
                continue

            if header_map:
                def get_field(field, fallback_index):
                    index = header_map.get(field, fallback_index)

                    if index < len(texts):
                        return texts[index]

                    return ""

                commodity = get_field("commodity", 0)
                variety = get_field("variety", 1)
                unit = get_field("unit", 2)
                arrival = get_field("arrival", 3)
                min_price = get_field("min_price", 4)
                max_price = get_field("max_price", 5)
                modal_price = get_field("modal_price", 6)

            else:
                # MSAMB DataGridBind visible 7-column format.
                commodity = texts[0]
                variety = texts[1]
                unit = texts[2]
                arrival = texts[3]
                min_price = texts[4]
                max_price = texts[5]
                modal_price = texts[6]

            commodity = clean(commodity)

            if not commodity:
                continue

            if normalize(commodity) in (
                "total", "grandtotal", "commodity"
            ):
                continue

            records.append({
                "date": current_date,
                "commodity": commodity,
                "market": market["market"],
                "market_code": market["market_code"],
                "variety": clean(variety),
                "unit": clean(unit),
                "arrival": safe_number(arrival),
                "min_price": safe_number(min_price),
                "max_price": safe_number(max_price),
                "modal_price": safe_number(modal_price),
            })

    return records


# =========================================================
# FETCH ONE MARKET
# =========================================================

def fetch_market(market):
    params = {
        "commodityCode": "null",
        "apmcCode": market["market_code"]
    }

    try:
        response = session.get(
            MSAMB_DATA_URL,
            params=params,
            timeout=TIMEOUT
        )

        response.raise_for_status()

        records = parse_market_html(
            response.text,
            market
        )

        logging.info(
            "%s (%s): %s records",
            market["market"],
            market["market_code"],
            len(records)
        )

        return records, None

    except Exception as error:
        logging.error(
            "FAILED %s (%s): %s",
            market["market"],
            market["market_code"],
            error
        )

        return [], str(error)


# =========================================================
# ADD DISTRICT / TALUKA
# =========================================================

def enrich_records(records, location_map):
    for record in records:
        location = map_market_location(
            record.get("market", ""),
            location_map
        )

        record["district"] = location["district"]
        record["taluka"] = location["taluka"]

    return records


# =========================================================
# RECORD IDENTITY
# =========================================================

def record_key(record):
    """
    Preserve separate rows when prices or arrivals differ.
    Exact identical rows are deduplicated.
    """

    return (
        normalize(record.get("market_code")),
        normalize(record.get("market")),
        normalize(record.get("district")),
        normalize(record.get("taluka")),
        normalize(parse_date(record.get("date", ""))),
        normalize(record.get("commodity")),
        normalize(record.get("variety")),
        normalize(record.get("unit")),
        normalize(record.get("arrival")),
        normalize(record.get("min_price")),
        normalize(record.get("max_price")),
        normalize(record.get("modal_price")),
    )


# =========================================================
# MERGE OLD + NEW RECORDS
# =========================================================

def merge_records(old_records, fetched_records):
    merged = []
    seen = set()

    old_preserved = 0
    new_added = 0
    duplicates = 0

    # Preserve every distinct old record.
    for record in old_records:
        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if key in seen:
            duplicates += 1
            continue

        seen.add(key)
        merged.append(record)
        old_preserved += 1

    # Add new records without deleting old data.
    for record in fetched_records:
        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if key in seen:
            duplicates += 1
            continue

        seen.add(key)
        merged.append(record)
        new_added += 1

    logging.info("========== MERGE REPORT ==========")
    logging.info("Old records preserved: %s", old_preserved)
    logging.info("Fetched records: %s", len(fetched_records))
    logging.info("New records added: %s", new_added)
    logging.info("Exact duplicates skipped: %s", duplicates)
    logging.info("Final records: %s", len(merged))
    logging.info("==================================")

    return merged


# =========================================================
# BACKUP SAFETY
# =========================================================

def choose_best_existing_data():
    """
    Compare current JSON and existing backup.
    Use the file with more records as the source.
    Never overwrite a larger backup with a smaller file.
    """

    current_data = load_json(PRICE_FILE)
    backup_data = load_json(BACKUP_FILE)

    current_records = current_data.get("records", [])
    backup_records = backup_data.get("records", [])

    if not isinstance(current_records, list):
        current_records = []

    if not isinstance(backup_records, list):
        backup_records = []

    logging.info(
        "Current records: %s",
        len(current_records)
    )

    logging.info(
        "Backup records: %s",
        len(backup_records)
    )

    if len(backup_records) > len(current_records):
        logging.warning(
            "Using larger backup file as source!"
        )

        return backup_data, backup_records

    return current_data, current_records


def create_backup_if_needed():
    if not PRICE_FILE.exists():
        return

    # Do not replace a larger backup with a smaller current file.
    if BACKUP_FILE.exists():
        current_data = load_json(PRICE_FILE)
        backup_data = load_json(BACKUP_FILE)

        current_count = len(
            current_data.get("records", [])
        )

        backup_count = len(
            backup_data.get("records", [])
        )

        if backup_count > current_count:
            logging.warning(
                "Existing backup has more records. Keeping it."
            )
            return

    shutil.copy2(PRICE_FILE, BACKUP_FILE)

    logging.info("Backup created: %s", BACKUP_FILE.name)


# =========================================================
# MAIN COLLECTION
# =========================================================

def main():
    started_at = today_india()

    logging.info("======================================")
    logging.info("AGROVISION MSAMB COLLECTION STARTED")
    logging.info("India date: %s", started_at.strftime("%d/%m/%Y"))
    logging.info("======================================")

    # 1. Load locations
    location_data = load_location_file()
    location_map = build_location_map(location_data)

    logging.info(
        "Location entries: %s",
        sum(len(v) for v in location_map.values())
    )

    # 2. Load market list
    markets = load_markets()

    # 3. Choose safest existing dataset
    old_data, old_records = choose_best_existing_data()

    logging.info(
        "Existing records selected: %s",
        len(old_records)
    )

    # 4. Fetch every market
    fetched_records = []
    failed_markets = []
    successful_markets = 0
    markets_without_records = []

    for index, market in enumerate(markets, start=1):
        logging.info(
            "[%s/%s] Fetching %s",
            index,
            len(markets),
            market["market"]
        )

        records, error = fetch_market(market)

        if error:
            failed_markets.append({
                "market": market["market"],
                "market_code": market["market_code"],
                "error": error
            })

        else:
            successful_markets += 1

            if records:
                fetched_records.extend(records)
            else:
                markets_without_records.append(
                    market["market"]
                )

        time.sleep(REQUEST_DELAY)

    logging.info("COLLECTION COMPLETED")
    logging.info("Fetched records: %s", len(fetched_records))
    logging.info("Successful markets: %s", successful_markets)
    logging.info("Failed markets: %s", len(failed_markets))

    # 5. Add district and taluka
    fetched_records = enrich_records(
        fetched_records,
        location_map
    )

    # 6. Merge safely
    final_records = merge_records(
        old_records,
        fetched_records
    )

    # 7. Sort newest first
    final_records.sort(
        key=lambda item: parse_date(
            item.get("date", "")
        ),
        reverse=True
    )

    # 8. Statistics
    india_now = today_india()
    today_iso = india_now.strftime("%Y-%m-%d")

    today_records = [
        record for record in final_records
        if parse_date(record.get("date", "")) == today_iso
    ]

    today_markets = {
        record.get("market", "")
        for record in today_records
        if record.get("market")
    }

    all_markets = {
        record.get("market_code", "")
        for record in final_records
        if record.get("market_code")
    }

    unmapped_markets = {}

    for record in final_records:
        if not record.get("district") or not record.get("taluka"):
            key = (
                record.get("market", ""),
                record.get("market_code", "")
            )

            unmapped_markets[key] = {
                "market": key[0],
                "market_code": key[1]
            }

    all_dates = [
        parse_date(record.get("date", ""))
        for record in final_records
        if parse_date(record.get("date", ""))
    ]

    latest_date = max(all_dates) if all_dates else ""

    # 9. Prepare final JSON
    output = {
        "source": "MSAMB",
        "source_url": SOURCE_URL,
        "updated_at": india_now.isoformat(),
        "india_date": india_now.strftime("%d/%m/%Y"),
        "latest_price_date": latest_date,
        "today_records_count": len(today_records),
        "today_markets_count": len(today_markets),
        "total_records": len(final_records),
        "new_records": len(fetched_records),
        "previous_records": len(old_records),
        "total_markets": len(markets),
        "successful_markets": successful_markets,
        "failed_markets_count": len(failed_markets),
        "unmapped_markets_count": len(unmapped_markets),
        "markets_without_today_prices_count": max(
            0,
            len(markets) - len(today_markets)
        ),
        "failed_markets": failed_markets,
        "unmapped_markets": list(
            unmapped_markets.values()
        ),
        "markets_without_records": markets_without_records,
        "records": final_records
    }

    # 10. Backup before writing
    create_backup_if_needed()

    # 11. Save JSON safely
    save_json_atomic(
        PRICE_FILE,
        output
    )

    logging.info("======================================")
    logging.info("UPDATE COMPLETED")
    logging.info("Fetched records: %s", len(fetched_records))
    logging.info("Previous records: %s", len(old_records))
    logging.info("Total records: %s", len(final_records))
    logging.info("Today's records: %s", len(today_records))
    logging.info("Today's markets: %s", len(today_markets))
    logging.info("Latest actual date: %s", latest_date)
    logging.info("Failed markets: %s", len(failed_markets))
    logging.info("Unmapped markets: %s", len(unmapped_markets))
    logging.info("JSON saved successfully")
    logging.info("======================================")


if __name__ == "__main__":
    main()
