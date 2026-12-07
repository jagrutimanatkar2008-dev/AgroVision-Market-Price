
import ast
import json
import re
import shutil
import time
import unicodedata
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup


# =====================================================
# CONFIGURATION
# =====================================================

BASE_URL = "https://www.msamb.com"
DATA_URL = BASE_URL + "/ApmcDetail/DataGridBind"

MARKET_LIST_URL = (
    "https://raw.githubusercontent.com/"
    "vicharanashala/Mandi/main/utils/maharashtra.py"
)

OUTPUT_FILE = Path("market_prices.json")
BACKUP_FILE = Path("market_prices_backup.json")
LOCATION_FILE = Path("maharashtra_locations.json")

IST = ZoneInfo("Asia/Kolkata")

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": BASE_URL + "/ApmcDetail/APMCPriceInformation",
    "X-Requested-With": "XMLHttpRequest"
}

session = requests.Session()
session.headers.update(HEADERS)


# =====================================================
# VERIFIED MARKET OVERRIDES
# =====================================================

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
    "014": ("Dhule", "Dhule"),
}


# =====================================================
# HELPERS
# =====================================================

def clean_text(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "")
    ).strip()


def normalize(value):
    value = unicodedata.normalize(
        "NFKD",
        str(value or "")
    ).casefold()

    value = "".join(
        c for c in value
        if not unicodedata.combining(c)
    )

    return re.sub(
        r"[^a-z0-9]",
        "",
        value
    )


def parse_number(value):
    value = clean_text(value)
    value = value.replace(",", "").replace("₹", "")

    if value.upper() in (
        "", "-", "--", "NA", "N/A", "NULL"
    ):
        return None

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def number_text(value):
    if value is None:
        return ""

    if float(value).is_integer():
        return str(int(value))

    return str(value)


def parse_date(value):
    value = clean_text(value)

    formats = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d.%m.%Y",
        "%Y/%m/%d"
    ]

    for fmt in formats:
        try:
            return datetime.strptime(
                value,
                fmt
            ).strftime("%Y-%m-%d")
        except ValueError:
            pass

    return ""


# =====================================================
# LOAD MARKET CODES
# =====================================================

def load_market_codes():

    print("Loading market codes...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=40
    )

    response.raise_for_status()

    match = re.search(
        r"mandi_code\s*=\s*(\[[\s\S]*?\])",
        response.text
    )

    if not match:
        raise RuntimeError(
            "Market code list not found."
        )

    raw_markets = ast.literal_eval(
        match.group(1)
    )

    markets = []
    seen = set()

    for item in raw_markets:

        if not isinstance(item, dict):
            continue

        name = clean_text(
            item.get("text")
            or item.get("name")
            or item.get("label")
        )

        code = clean_text(
            item.get("value")
            or item.get("code")
            or item.get("id")
        )

        if not name or not code:
            continue

        if code in seen:
            continue

        seen.add(code)

        markets.append({
            "market": name,
            "code": code
        })

    if not markets:
        raise RuntimeError(
            "No market codes received."
        )

    print("Markets loaded:", len(markets))

    return markets


# =====================================================
# LOAD DISTRICT AND TALUKA MASTER
# =====================================================

def load_location_map():

    if not LOCATION_FILE.exists():
        raise FileNotFoundError(
            "maharashtra_locations.json missing."
        )

    with open(
        LOCATION_FILE,
        "r",
        encoding="utf-8"
    ) as file:
        data = json.load(file)

    all_locations = []

    for district in data.get("districts", []):

        district_name = clean_text(
            district.get("district_english")
        )

        district_marathi = clean_text(
            district.get("district_marathi")
        )

        for taluka in district.get("talukas", []):

            taluka_name = clean_text(
                taluka.get("taluka_english")
            )

            if not district_name or not taluka_name:
                continue

            all_locations.append({
                "district": district_name,
                "taluka": taluka_name,
                "district_marathi": district_marathi,
                "taluka_marathi": clean_text(
                    taluka.get("taluka_marathi")
                )
            })

    if not all_locations:
        raise RuntimeError(
            "No district/taluka data found."
        )

    print(
        "Location entries:",
        len(all_locations)
    )

    return all_locations


# =====================================================
# MARKET LOCATION MAPPING
# =====================================================

def map_market_location(
    market,
    code,
    locations
):

    code = clean_text(code)

    if code in MARKET_LOCATION_OVERRIDES:

        district, taluka = (
            MARKET_LOCATION_OVERRIDES[code]
        )

        return {
            "district": district,
            "taluka": taluka
        }

    market_key = normalize(market)

    candidates = {}

    # Exact match
    for item in locations:

        taluka_key = normalize(
            item["taluka"]
        )

        if market_key == taluka_key:

            key = (
                normalize(item["district"]),
                taluka_key
            )

            candidates[key] = item

    if len(candidates) == 1:

        item = next(iter(candidates.values()))

        return {
            "district": item["district"],
            "taluka": item["taluka"]
        }

    if len(candidates) > 1:
        return {
            "district": "",
            "taluka": ""
        }

    # Match taluka inside market name
    candidates = {}

    for item in locations:

        taluka_key = normalize(
            item["taluka"]
        )

        if len(taluka_key) < 4:
            continue

        if taluka_key in market_key:

            key = (
                normalize(item["district"]),
                taluka_key
            )

            candidates[key] = item

    if len(candidates) == 1:

        item = next(iter(candidates.values()))

        return {
            "district": item["district"],
            "taluka": item["taluka"]
        }

    return {
        "district": "",
        "taluka": ""
    }


# =====================================================
# DATE DETECTION
# =====================================================

DATE_PATTERN = re.compile(
    r"\b(?:"
    r"\d{2}[/-]\d{2}[/-]\d{4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{2}\.\d{2}\.\d{4}"
    r")\b"
)


def extract_date_from_row(row):

    text = clean_text(
        row.get_text(" ", strip=True)
    )

    match = DATE_PATTERN.search(text)

    if not match:
        return ""

    return parse_date(
        match.group(0)
    )


def is_date_heading(row):

    cells = row.find_all(["td", "th"])

    if not cells:
        return False

    text = clean_text(
        row.get_text(" ", strip=True)
    )

    if not DATE_PATTERN.search(text):
        return False

    if len(cells) == 1:
        return True

    return bool(
        re.search(
            r"(date|दिनांक|तारीख)",
            text,
            re.IGNORECASE
        )
    )


# =====================================================
# FETCH ONE MARKET
# =====================================================

def fetch_market(market, locations):

    market_name = market["market"]
    market_code = market["code"]

    response = session.get(
        DATA_URL,
        params={
            "commodityCode": "null",
            "apmcCode": market_code
        },
        timeout=60
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    location = map_market_location(
        market_name,
        market_code,
        locations
    )

    records = []
    current_date = ""

    rows = soup.find_all("tr")

    for tr in rows:

        cells = tr.find_all(
            ["td", "th"]
        )

        if not cells:
            continue

        if is_date_heading(tr):

            current_date = extract_date_from_row(
                tr
            )

            continue

        values = [
            clean_text(
                cell.get_text(" ", strip=True)
            )
            for cell in cells
        ]

        # Expected:
        # Commodity, Variety, Unit, Arrival,
        # Minimum, Maximum, Modal

        if len(values) < 7:
            continue

        commodity = values[0]
        variety = values[1]
        unit = values[2]
        arrival = values[3]

        min_price = parse_number(values[4])
        max_price = parse_number(values[5])
        modal_price = parse_number(values[6])

        if not commodity:
            continue

        if (
            min_price is None
            and max_price is None
            and modal_price is None
        ):
            continue

        if not current_date:
            continue

        records.append({
            "date": current_date,
            "commodity": commodity,
            "market": market_name,
            "market_code": market_code,
            "variety": variety,
            "unit": unit,
            "arrival": arrival,
            "min_price": number_text(min_price),
            "max_price": number_text(max_price),
            "modal_price": number_text(modal_price),
            "district": location["district"],
            "taluka": location["taluka"]
        })

    return records


# =====================================================
# LOAD OLD RECORDS
# =====================================================

def load_existing_records():

    if not OUTPUT_FILE.exists():
        return []

    with open(
        OUTPUT_FILE,
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    records = data.get("records", [])

    if not isinstance(records, list):
        raise RuntimeError(
            "Existing records are invalid."
        )

    print(
        "Existing records:",
        len(records)
    )

    return records


# =====================================================
# NORMALIZE OLD RECORDS
# =====================================================

def normalize_old_records(
    old_records,
    locations
):

    result = []

    for old in old_records:

        if not isinstance(old, dict):
            continue

        item = dict(old)

        normalized_date = parse_date(
            item.get("date", "")
        )

        if normalized_date:
            item["date"] = normalized_date

        # Repair missing location
        if (
            not item.get("district")
            or not item.get("taluka")
        ):

            location = map_market_location(
                item.get("market", ""),
                item.get("market_code", ""),
                locations
            )

            if location["district"]:
                item["district"] = (
                    location["district"]
                )

            if location["taluka"]:
                item["taluka"] = (
                    location["taluka"]
                )

        result.append(item)

    return result


# =====================================================
# RECORD KEY
# =====================================================

def record_key(record):

    # Market name is used as primary identity.
    # This also handles older records with empty codes.

    market_identity = normalize(
        record.get("market", "")
    )

    if not market_identity:
        market_identity = clean_text(
            record.get("market_code", "")
        )

    date = parse_date(
        record.get("date", "")
    )

    district = normalize(
        record.get("district", "")
    )

    taluka = normalize(
        record.get("taluka", "")
    )

    return "|".join([
        market_identity,
        district,
        taluka,
        date,
        normalize(record.get("commodity")),
        normalize(record.get("variety")),
        normalize(record.get("unit"))
    ])


# =====================================================
# MERGE WITHOUT DELETING OLD RECORDS
# =====================================================

def merge_records(old_records, new_records):

    # Keep every old record.
    # Do not rebuild old data using a dictionary,
    # because that can silently remove old rows.

    result = [
        dict(record)
        for record in old_records
        if isinstance(record, dict)
    ]

    # Index existing rows.
    index_map = {}

    for index, record in enumerate(result):

        key = record_key(record)

        if key.strip("|"):
            index_map[key] = index

    added_count = 0
    updated_count = 0

    for new_record in new_records:

        if not isinstance(new_record, dict):
            continue

        item = dict(new_record)

        normalized_date = parse_date(
            item.get("date", "")
        )

        if normalized_date:
            item["date"] = normalized_date

        key = record_key(item)

        if not key.strip("|"):
            continue

        if key in index_map:

            existing_index = index_map[key]

            old_item = result[existing_index]

            # New values update old record.
            # Preserve old location if new location is blank.

            if not item.get("district"):
                item["district"] = old_item.get(
                    "district", ""
                )

            if not item.get("taluka"):
                item["taluka"] = old_item.get(
                    "taluka", ""
                )

            if not item.get("market_code"):
                item["market_code"] = old_item.get(
                    "market_code", ""
                )

            result[existing_index] = item
            updated_count += 1

        else:

            index_map[key] = len(result)
            result.append(item)
            added_count += 1

    # Sort newest first.
    result.sort(
        key=lambda item: parse_date(
            item.get("date", "")
        ),
        reverse=True
    )

    print("\n========== MERGE REPORT ==========")
    print("Old records preserved:", len(old_records))
    print("New records received:", len(new_records))
    print("New records added:", added_count)
    print("Existing records updated:", updated_count)
    print("Final records:", len(result))
    print("==================================\n")

    if len(result) < len(old_records):
        raise RuntimeError(
            "SAFETY ERROR: Old records were lost. "
            "JSON was not saved."
        )

    return result


# =====================================================
# BUILD OUTPUT JSON
# =====================================================

def build_output(
    now,
    markets,
    old_records,
    new_records,
    all_records,
    failed_markets
):

    today = now.strftime("%Y-%m-%d")

    today_records = [
        r for r in all_records
        if parse_date(r.get("date", "")) == today
    ]

    today_markets = sorted({
        r.get("market", "")
        for r in today_records
        if r.get("market")
    })

    dates = [
        parse_date(r.get("date", ""))
        for r in all_records
    ]

    dates = [
        d for d in dates if d
    ]

    latest_date = max(
        dates,
        default=""
    )

    unmapped = {}

    for record in all_records:

        if (
            not record.get("district")
            or not record.get("taluka")
        ):

            code = clean_text(
                record.get("market_code", "")
            )

            name = clean_text(
                record.get("market", "")
            )

            identity = code or name

            unmapped[identity] = {
                "market": name,
                "code": code
            }

    return {
        "source": "MSAMB",
        "source_url": (
            "https://www.msamb.com/"
            "ApmcDetail/APMCPriceInformation"
        ),
        "updated_at": now.isoformat(),
        "india_date": now.strftime("%d/%m/%Y"),
        "latest_price_date": latest_date,
        "today_records_count": len(today_records),
        "today_markets_count": len(today_markets),
        "total_records": len(all_records),
        "new_records": len(new_records),
        "previous_records": len(old_records),
        "total_markets": len(markets),
        "successful_markets": (
            len(markets) - len(failed_markets)
        ),
        "failed_markets_count": len(failed_markets),
        "unmapped_markets_count": len(unmapped),
        "markets_without_today_prices_count": (
            max(
                0,
                len(markets) - len(today_markets)
            )
        ),
        "failed_markets": failed_markets,
        "unmapped_markets": list(
            unmapped.values()
        ),
        "records": all_records
    }


# =====================================================
# SAFE SAVE
# =====================================================

def save_output(output):

    temp_file = OUTPUT_FILE.with_suffix(".tmp")

    # First create a complete temporary JSON.
    with open(
        temp_file,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            output,
            file,
            ensure_ascii=False,
            indent=2
        )

    # Validate temporary JSON.
    with open(
        temp_file,
        "r",
        encoding="utf-8"
    ) as file:

        check = json.load(file)

    if not isinstance(check.get("records"), list):
        raise RuntimeError(
            "Temporary JSON validation failed."
        )

    if len(check["records"]) != output["total_records"]:
        raise RuntimeError(
            "Record count validation failed."
        )

    # Backup old JSON before replacing it.
    if OUTPUT_FILE.exists():

        shutil.copy2(
            OUTPUT_FILE,
            BACKUP_FILE
        )

        print(
            "Backup created:",
            BACKUP_FILE
        )

    temp_file.replace(OUTPUT_FILE)

    print(
        "JSON saved successfully:",
        OUTPUT_FILE
    )


# =====================================================
# MAIN
# =====================================================

def main():

    now = datetime.now(IST)

    print("================================")
    print("AGROVISION MARKET PRICE UPDATE")
    print("================================")

    locations = load_location_map()

    markets = load_market_codes()

    old_records = load_existing_records()

    old_records = normalize_old_records(
        old_records,
        locations
    )

    print(
        "Old records after normalization:",
        len(old_records)
    )

    new_records = []
    failed_markets = []

    for index, market in enumerate(
        markets,
        start=1
    ):

        print(
            f"\n[{index}/{len(markets)}] "
            f"{market['market']} "
            f"({market['code']})"
        )

        try:

            records = fetch_market(
                market,
                locations
            )

            new_records.extend(records)

            print(
                "Fetched:",
                len(records)
            )

        except Exception as error:

            print(
                "FAILED:",
                market["market"],
                str(error)
            )

            failed_markets.append({
                "market": market["market"],
                "code": market["code"],
                "error": str(error)
            })

        time.sleep(0.5)

    print("\n========== COLLECTION COMPLETED ==========")
    print("Fetched records:", len(new_records))
    print("Failed markets:", len(failed_markets))
    print("==========================================\n")

    all_records = merge_records(
        old_records,
        new_records
    )

    output = build_output(
        now,
        markets,
        old_records,
        new_records,
        all_records,
        failed_markets
    )

    save_output(output)

    print("\n================================")
    print("UPDATE COMPLETED")
    print("================================")
    print("Fetched records:", len(new_records))
    print("Previous records:", len(old_records))
    print("Total records:", len(all_records))
    print(
        "Today's records:",
        output["today_records_count"]
    )
    print(
        "Today's markets:",
        output["today_markets_count"]
    )
    print(
        "Latest actual date:",
        output["latest_price_date"]
    )
    print(
        "Failed markets:",
        len(failed_markets)
    )
    print(
        "Unmapped markets:",
        output["unmapped_markets_count"]
    )
    print("================================")


if __name__ == "__main__":
    main()
