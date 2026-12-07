
import ast
import json
import re
import time
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup


# =========================================================
# CONFIGURATION
# =========================================================

BASE_URL = "https://www.msamb.com"
PAGE_URL = BASE_URL + "/ApmcDetail"
DATA_URL = BASE_URL + "/ApmcDetail/DataGridBind"

MARKET_LIST_URL = (
    "https://raw.githubusercontent.com/"
    "vicharanashala/Mandi/main/utils/maharashtra.py"
)

OUTPUT_FILE = Path("market_prices.json")
LOCATION_FILE = Path("maharashtra_locations.json")
BACKUP_FILE = Path("market_prices_backup.json")

REQUEST_TIMEOUT = 45
REQUEST_DELAY = 0.3

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": PAGE_URL
}


# =========================================================
# VERIFIED MARKET CODE MAPPING
# =========================================================

MARKET_CODE_MAP = {
    "077": {
        "district": "Washim",
        "taluka": "Karanja"
    },
    "007": {
        "district": "Ahilyanagar",
        "taluka": "Nagar"
    },
    "184": {
        "district": "Latur",
        "taluka": "Ahmedpur"
    },
    "001": {
        "district": "Solapur",
        "taluka": "Malshiras"
    }
}


# =========================================================
# NAME ALIASES
# =========================================================

ALIASES = {
    "ahmednagar": "ahilyanagar",
    "osmanabad": "dharashiv",
    "aurangabad": "chhatrapati sambhajinagar",
    "nasik": "nashik",
    "yeotmal": "yavatmal",
    "sangali": "sangli",
    "aamgaon": "amgaon",
    "chandur rly": "chandur railway",
    "chandur rly.": "chandur railway",
    "chandur bajar": "chandur bazar",
    "dhamangaon rly": "dhamangaon railway",
    "dhamangaon-rly": "dhamangaon railway",
    "gevarai": "georai",
    "gondiya": "gondia",
    "malegaon washim": "malegaon"
}


def normalize(value):
    value = str(value or "").lower().strip()

    for old, new in ALIASES.items():
        value = value.replace(old, new)

    return re.sub(r"[^a-z0-9]", "", value)


def clean_text(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "").strip()
    )


# =========================================================
# DATE HELPERS
# =========================================================

DATE_PATTERNS = [
    r"\b\d{1,2}/\d{1,2}/\d{4}\b",
    r"\b\d{1,2}-\d{1,2}-\d{4}\b",
    r"\b\d{4}-\d{1,2}-\d{1,2}\b",
    r"\b\d{4}/\d{1,2}/\d{1,2}\b"
]


def extract_date(value):

    value = str(value or "").strip()

    for pattern in DATE_PATTERNS:

        match = re.search(pattern, value)

        if match:
            return match.group(0)

    return ""


def parse_date(value):

    value = str(value or "").strip()

    formats = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%Y/%m/%d"
    ]

    for fmt in formats:

        try:
            return datetime.strptime(value, fmt).date()

        except ValueError:
            continue

    return None


def india_today():

    return datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).date()


# =========================================================
# LOAD DISTRICT AND TALUKA DATA
# =========================================================

def load_location_map():

    if not LOCATION_FILE.exists():
        raise RuntimeError(
            "maharashtra_locations.json file not found."
        )

    data = json.loads(
        LOCATION_FILE.read_text(encoding="utf-8")
    )

    districts = data.get("districts", [])

    if not districts:
        raise RuntimeError("District list not found.")

    mapping = {}

    for district in districts:

        district_name = clean_text(
            district.get("district_english", "")
        )

        for taluka in district.get("talukas", []):

            taluka_name = clean_text(
                taluka.get("taluka_english", "")
            )

            if not district_name or not taluka_name:
                continue

            entry = {
                "district": district_name,
                "taluka": taluka_name
            }

            key = normalize(taluka_name)

            mapping.setdefault(key, []).append(entry)

    print("Districts loaded:", len(districts))
    print("Taluka mapping keys:", len(mapping))

    return mapping


# =========================================================
# MAP MARKET TO DISTRICT AND TALUKA
# =========================================================

def map_market_location(
    market_name,
    market_code,
    location_map
):

    code = str(market_code or "").strip()

    if code in MARKET_CODE_MAP:
        return MARKET_CODE_MAP[code].copy()

    original = clean_text(market_name)

    if not original:
        return {
            "district": "",
            "taluka": ""
        }

    key = normalize(original)

    candidates = location_map.get(key, [])

    if len(candidates) == 1:
        return candidates[0].copy()

    alias_name = ALIASES.get(original.lower(), "")

    if alias_name:

        candidates = location_map.get(
            normalize(alias_name),
            []
        )

        if len(candidates) == 1:
            return candidates[0].copy()

    return {
        "district": "",
        "taluka": ""
    }


# =========================================================
# LOAD APMC MARKET LIST
# =========================================================

def load_market_codes(session):

    print("Loading Maharashtra APMC market list...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    match = re.search(
        r"mandi_code\s*=\s*(\[.*?\])",
        response.text,
        re.S
    )

    if not match:
        raise RuntimeError(
            "APMC market list could not be read."
        )

    markets = ast.literal_eval(match.group(1))

    if not isinstance(markets, list) or not markets:
        raise RuntimeError("APMC market list is empty.")

    valid_markets = []
    seen_codes = set()

    for market in markets:

        if not isinstance(market, dict):
            continue

        name = clean_text(market.get("text", ""))
        code = clean_text(market.get("value", ""))

        if not name or not code:
            continue

        if code in seen_codes:
            continue

        seen_codes.add(code)

        valid_markets.append({
            "text": name,
            "value": code
        })

    if not valid_markets:
        raise RuntimeError("No valid APMC markets found.")

    print("Total APMC markets:", len(valid_markets))

    return valid_markets


# =========================================================
# EXTRACT HTML FROM RESPONSE
# =========================================================

def extract_html(response):

    html = response.text

    try:

        payload = response.json()

        if isinstance(payload, str):
            html = payload

        elif isinstance(payload, dict):

            html = (
                payload.get("d")
                or payload.get("data")
                or payload.get("html")
                or html
            )

    except (ValueError, TypeError):
        pass

    if not isinstance(html, str):
        raise RuntimeError(
            "MSAMB returned invalid HTML data."
        )

    return html


# =========================================================
# CHECK HEADER ROW
# =========================================================

def is_header_row(values):

    if not values:
        return False

    first = normalize(values[0])

    return first in {
        "commodity",
        "crop",
        "commodityname",
        "commoditynamecrop"
    }


# =========================================================
# PARSE PRICE ROW
# =========================================================

def parse_price_row(
    values,
    current_date,
    market_name,
    market_code,
    location
):

    values = [
        clean_text(value)
        for value in values
    ]

    row_date = ""

    # Some MSAMB responses may include date as a column.
    # Remove that date column before checking price columns.

    for index, value in enumerate(values):

        found_date = extract_date(value)

        if found_date:

            row_date = found_date
            values.pop(index)
            break

    if row_date:
        current_date = row_date

    if not current_date:
        return None

    # Expected fields:
    # Commodity, Variety, Unit, Arrival,
    # Minimum Price, Maximum Price, Modal Price

    if len(values) != 7:
        return None

    if is_header_row(values):
        return None

    if not values[0]:
        return None

    # A price row must have at least one usable price.
    price_values = values[4:7]

    if not any(
        value and value not in {"-", "--", "N/A"}
        for value in price_values
    ):
        return None

    return {
        "date": current_date,
        "commodity": values[0],
        "market": market_name,
        "market_code": market_code,
        "variety": values[1],
        "unit": values[2],
        "arrival": values[3],
        "min_price": values[4],
        "max_price": values[5],
        "modal_price": values[6],
        "district": location["district"],
        "taluka": location["taluka"]
    }


# =========================================================
# EXTRACT ALL PRICE ROWS FROM HTML
# =========================================================

def extract_market_records(
    html,
    market_name,
    market_code,
    location
):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    records = []
    current_date = ""

    rows = soup.find_all("tr")

    for row in rows:

        cells = row.find_all(
            ["td", "th"],
            recursive=False
        )

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Date may be in a separate heading row.
        if len(values) == 1:

            found_date = extract_date(values[0])

            if found_date:
                current_date = found_date
                continue

        # Date may be present in the row itself.
        row_text = row.get_text(" ", strip=True)

        found_date = extract_date(row_text)

        # A row with a date heading and no price columns.
        if len(values) < 7 and found_date:

            current_date = found_date
            continue

        record = parse_price_row(
            values=values,
            current_date=current_date,
            market_name=market_name,
            market_code=market_code,
            location=location
        )

        if record:
            records.append(record)

            # If the row itself contained a date,
            # keep that date for following rows too.
            current_date = record["date"]

    return records


# =========================================================
# FETCH ONE MARKET
# =========================================================

def fetch_market(session, market, location_map):

    market_name = market["text"]
    market_code = str(market["value"])

    params = {
        "commodityCode": "null",
        "apmcCode": market_code
    }

    response = session.get(
        DATA_URL,
        params=params,
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    html = extract_html(response)

    location = map_market_location(
        market_name,
        market_code,
        location_map
    )

    records = extract_market_records(
        html=html,
        market_name=market_name,
        market_code=market_code,
        location=location
    )

    return records


# =========================================================
# RECORD FINGERPRINT
# =========================================================

def record_key(record):

    fields = [
        "market_code",
        "market",
        "date",
        "commodity",
        "variety",
        "unit",
        "arrival",
        "min_price",
        "max_price",
        "modal_price"
    ]

    return "|".join(
        clean_text(record.get(field, "")).casefold()
        for field in fields
    )


# =========================================================
# LOAD OLD JSON
# =========================================================

def load_old_records():

    if not OUTPUT_FILE.exists():

        print("No previous JSON found.")

        return []

    try:

        old_data = json.loads(
            OUTPUT_FILE.read_text(encoding="utf-8")
        )

        if not isinstance(old_data, dict):
            raise ValueError("Invalid JSON root.")

        records = old_data.get("records")

        if not isinstance(records, list):
            raise ValueError("Records list missing.")

        valid_records = [
            record.copy()
            for record in records
            if isinstance(record, dict)
        ]

        print(
            "Previous records loaded:",
            len(valid_records)
        )

        return valid_records

    except Exception as error:

        raise RuntimeError(
            "Previous market_prices.json could not be read. "
            "Existing file was not changed. "
            + str(error)
        )


# =========================================================
# MERGE WITHOUT LOSING DISTINCT PRICE ROWS
# =========================================================

def merge_records(old_records, new_records):

    merged = [
        record.copy()
        for record in old_records
    ]

    seen = set()

    for record in old_records:

        if isinstance(record, dict):
            seen.add(record_key(record))

    added = 0

    for record in new_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if not key:
            continue

        if key in seen:
            continue

        merged.append(record.copy())

        seen.add(key)

        added += 1

    print("Distinct new rows added:", added)

    return merged, added


# =========================================================
# UPDATE LOCATIONS FOR ALL RECORDS
# =========================================================

def update_record_locations(records, location_map):

    for record in records:

        location = map_market_location(
            record.get("market", ""),
            record.get("market_code", ""),
            location_map
        )

        if (
            location.get("district")
            and location.get("taluka")
        ):

            record["district"] = location["district"]
            record["taluka"] = location["taluka"]

    return records


# =========================================================
# UNMAPPED MARKETS
# =========================================================

def get_unmapped_markets(records):

    unmapped = {}

    for record in records:

        if (
            not record.get("district")
            or not record.get("taluka")
        ):

            key = (
                record.get("market", ""),
                str(record.get("market_code", ""))
            )

            unmapped[key] = {
                "market": key[0],
                "code": key[1]
            }

    return list(unmapped.values())


# =========================================================
# DATE STATISTICS
# =========================================================

def get_date_statistics(records):

    today = india_today()

    today_records = 0
    today_markets = set()

    valid_dates = []

    for record in records:

        parsed = parse_date(record.get("date", ""))

        if parsed is None:
            continue

        valid_dates.append(parsed)

        if parsed == today:

            today_records += 1

            today_markets.add(
                str(record.get("market_code", ""))
            )

    latest_date = (
        max(valid_dates).isoformat()
        if valid_dates
        else ""
    )

    return {
        "india_date": today.strftime("%d/%m/%Y"),
        "latest_price_date": latest_date,
        "today_records_count": today_records,
        "today_markets_count": len(today_markets)
    }


# =========================================================
# SAFE JSON SAVE
# =========================================================

def save_json_safely(output):

    json_text = json.dumps(
        output,
        ensure_ascii=False,
        indent=2
    )

    temp_file = Path(
        str(OUTPUT_FILE) + ".tmp"
    )

    temp_file.write_text(
        json_text,
        encoding="utf-8"
    )

    # Verify temporary JSON.
    check_data = json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    if not isinstance(check_data.get("records"), list):
        raise RuntimeError(
            "Temporary JSON verification failed."
        )

    if len(check_data["records"]) != output["total_records"]:
        raise RuntimeError(
            "Record count verification failed."
        )

    # Backup current file before replacing.
    if OUTPUT_FILE.exists():

        BACKUP_FILE.write_text(
            OUTPUT_FILE.read_text(encoding="utf-8"),
            encoding="utf-8"
        )

    temp_file.replace(OUTPUT_FILE)


# =========================================================
# MAIN
# =========================================================

def main():

    new_records = []
    failed_markets = []

    successful_markets = 0
    markets_with_prices = 0
    empty_markets = []

    location_map = load_location_map()

    with requests.Session() as session:

        session.headers.update(HEADERS)

        print("Opening MSAMB website...")

        page = session.get(
            PAGE_URL,
            timeout=REQUEST_TIMEOUT
        )

        page.raise_for_status()

        markets = load_market_codes(session)

        for index, market in enumerate(markets, start=1):

            print()
            print(
                f"[{index}/{len(markets)}] "
                f"Fetching {market['text']} "
                f"({market['value']})"
            )

            try:

                market_records = fetch_market(
                    session,
                    market,
                    location_map
                )

                successful_markets += 1

                if market_records:

                    markets_with_prices += 1

                    new_records.extend(market_records)

                    print(
                        "Price rows found:",
                        len(market_records)
                    )

                else:

                    empty_markets.append({
                        "market": market["text"],
                        "code": market["value"]
                    })

                    print(
                        "No parseable price rows found."
                    )

            except Exception as error:

                failed_markets.append({
                    "market": market["text"],
                    "code": market["value"],
                    "error": str(error)
                })

                print(
                    "FAILED:",
                    market["text"],
                    error
                )

            time.sleep(REQUEST_DELAY)

    print()
    print("========== FETCH SUMMARY ==========")
    print("Total markets:", len(markets))
    print("Successful requests:", successful_markets)
    print("Markets with prices:", markets_with_prices)
    print("Empty markets:", len(empty_markets))
    print("Failed markets:", len(failed_markets))
    print("Fetched rows:", len(new_records))
    print("===================================")

    if not new_records:

        raise RuntimeError(
            "No MSAMB price records received. "
            "Previous JSON was not changed."
        )

    if successful_markets < int(len(markets) * 0.90):

        raise RuntimeError(
            "More than 10% of markets failed. "
            "Previous JSON was not changed."
        )

    old_records = load_old_records()

    all_records, added_count = merge_records(
        old_records,
        new_records
    )

    all_records = update_record_locations(
        all_records,
        location_map
    )

    # Safety: old records must never disappear.
    if len(all_records) < len(old_records):

        raise RuntimeError(
            "Safety check failed. Previous JSON was not changed."
        )

    unmapped = get_unmapped_markets(all_records)

    date_stats = get_date_statistics(all_records)

    output = {
        "source": "MSAMB",

        "source_url": (
            "https://www.msamb.com/"
            "ApmcDetail/APMCPriceInformation"
        ),

        "updated_at": datetime.now(
            ZoneInfo("Asia/Kolkata")
        ).isoformat(),

        "india_date": date_stats["india_date"],

        "latest_price_date":
            date_stats["latest_price_date"],

        "today_records_count":
            date_stats["today_records_count"],

        "today_markets_count":
            date_stats["today_markets_count"],

        "total_records": len(all_records),

        "new_records": len(new_records),

        "new_distinct_records_added": added_count,

        "previous_records": len(old_records),

        "total_markets": len(markets),

        "successful_markets": successful_markets,

        "markets_with_prices": markets_with_prices,

        "empty_markets_count": len(empty_markets),

        "empty_markets": empty_markets,

        "failed_markets_count": len(failed_markets),

        "failed_markets": failed_markets,

        "unmapped_markets_count": len(unmapped),

        "unmapped_markets": unmapped,

        "records": all_records
    }

    save_json_safely(output)

    print()
    print("====================================")
    print("MSAMB COLLECTION COMPLETE")
    print("====================================")
    print("Markets:", len(markets))
    print("Successful requests:", successful_markets)
    print("Markets with prices:", markets_with_prices)
    print("Empty markets:", len(empty_markets))
    print("Failed markets:", len(failed_markets))
    print("Fetched rows:", len(new_records))
    print("Previous records:", len(old_records))
    print("Distinct new rows added:", added_count)
    print("Total saved records:", len(all_records))
    print("Latest price date:", date_stats["latest_price_date"])
    print("Today's records:", date_stats["today_records_count"])
    print("Unmapped markets:", len(unmapped))
    print("Backup:", BACKUP_FILE)
    print("====================================")


if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        print()
        print("COLLECTOR STOPPED:")
        print(str(error))

        raise
