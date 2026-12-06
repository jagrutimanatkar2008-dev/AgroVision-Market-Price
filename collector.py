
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


# =========================================================
# CONFIGURATION
# =========================================================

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


# =========================================================
# MARKET LOCATION OVERRIDES
# =========================================================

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


# =========================================================
# TEXT AND NUMBER HELPERS
# =========================================================

def clean_text(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize(value):
    value = unicodedata.normalize(
        "NFKC", str(value or "")
    ).casefold()

    return re.sub(
        r"[\W_]+", "", value, flags=re.UNICODE
    )


def parse_number(value):
    value = clean_text(value)
    value = value.replace(",", "").replace("₹", "").strip()

    if value.upper() in ("", "-", "--", "NA", "N/A", "NULL"):
        return None

    try:
        return float(value)
    except ValueError:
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
        "%d.%m.%Y"
    ]

    for fmt in formats:
        try:
            return datetime.strptime(
                value, fmt
            ).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return ""


# =========================================================
# MARKET CODE LIST
# =========================================================

def load_market_codes():
    print("Loading market codes...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=30
    )
    response.raise_for_status()

    match = re.search(
        r"mandi_code\s*=\s*(\[[\s\S]*?\])",
        response.text
    )

    if not match:
        raise RuntimeError(
            "Market code list was not found."
        )

    raw_markets = ast.literal_eval(match.group(1))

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

        if not name or not code or code in seen:
            continue

        seen.add(code)

        markets.append({
            "market": name,
            "code": code
        })

    if not markets:
        raise RuntimeError("No markets loaded.")

    print("Markets loaded:", len(markets))
    return markets


# =========================================================
# DISTRICT AND TALUKA DATA
# =========================================================

def load_location_map():
    if not LOCATION_FILE.exists():
        raise FileNotFoundError(
            "maharashtra_locations.json not found."
        )

    with open(
        LOCATION_FILE,
        "r",
        encoding="utf-8"
    ) as file:
        data = json.load(file)

    location_map = {}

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

            taluka_marathi = clean_text(
                taluka.get("taluka_marathi")
            )

            if not taluka_name:
                continue

            key = normalize(taluka_name)

            location_map.setdefault(key, []).append({
                "district": district_name,
                "taluka": taluka_name,
                "district_marathi": district_marathi,
                "taluka_marathi": taluka_marathi
            })

    return location_map


def map_market_location(market, code, location_map):
    if code in MARKET_LOCATION_OVERRIDES:
        district, taluka = MARKET_LOCATION_OVERRIDES[code]

        return {
            "district": district,
            "taluka": taluka
        }

    name = clean_text(market)
    key = normalize(name)

    if key in location_map and len(location_map[key]) == 1:
        item = location_map[key][0]

        return {
            "district": item["district"],
            "taluka": item["taluka"]
        }

    parts = re.split(r"[-–]", name)

    for part in reversed(parts):
        part_key = normalize(part)

        if (
            part_key in location_map
            and len(location_map[part_key]) == 1
        ):
            item = location_map[part_key][0]

            return {
                "district": item["district"],
                "taluka": item["taluka"]
            }

    return {
        "district": "",
        "taluka": ""
    }


# =========================================================
# DATE DETECTION
# =========================================================

DATE_PATTERN = re.compile(
    r"\b(?:\d{2}[/-]\d{2}[/-]\d{4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{2}\.\d{2}\.\d{4})\b"
)


def extract_date_from_row(row):
    text = clean_text(
        row.get_text(" ", strip=True)
    )

    match = DATE_PATTERN.search(text)

    if not match:
        return ""

    return parse_date(match.group(0))


def is_date_heading(row):
    cells = row.find_all(["td", "th"])

    if not cells:
        return False

    text = clean_text(row.get_text(" ", strip=True))

    if not DATE_PATTERN.search(text):
        return False

    # Date heading is normally a single merged cell.
    if len(cells) == 1:
        return True

    # Also recognize explicit date labels.
    return bool(
        re.search(
            r"(date|दिनांक|तारीख)",
            text,
            re.IGNORECASE
        )
    )


# =========================================================
# FETCH MARKET DATA
# =========================================================

def fetch_market(market, location_map):
    market_name = market["market"]
    market_code = market["code"]

    response = session.get(
        DATA_URL,
        params={
            "commodityCode": "null",
            "apmcCode": market_code
        },
        timeout=45
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    records = []

    current_date = ""

    location = map_market_location(
        market_name,
        market_code,
        location_map
    )

    rows = soup.find_all("tr")

    for tr in rows:
        cells = tr.find_all(["td", "th"])

        if not cells:
            continue

        if is_date_heading(tr):
            current_date = extract_date_from_row(tr)
            continue

        values = [
            clean_text(cell.get_text(" ", strip=True))
            for cell in cells
        ]

        # Expected MSAMB table columns:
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

        # Critical: never invent source date.
        if not current_date:
            print(
                "Skipped row: source date unavailable:",
                market_name,
                commodity
            )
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


# =========================================================
# LOAD OLD RECORDS
# =========================================================

def load_existing_records():
    if not OUTPUT_FILE.exists():
        return []

    try:
        with open(
            OUTPUT_FILE,
            "r",
            encoding="utf-8"
        ) as file:
            data = json.load(file)

        records = data.get("records", [])

        if not isinstance(records, list):
            raise ValueError("Invalid records list.")

        print("Existing records:", len(records))
        return records

    except Exception as error:
        raise RuntimeError(
            "Existing JSON could not be read. "
            "Stopping without overwriting it."
        ) from error


# =========================================================
# MERGE RECORDS
# =========================================================

def record_key(record):
    return "|".join([
        clean_text(record.get("market_code")),
        clean_text(record.get("date")),
        normalize(record.get("commodity")),
        normalize(record.get("variety")),
        normalize(record.get("unit"))
    ])


def merge_records(old_records, new_records):
    merged = {}

    for record in old_records:
        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if key.strip("|"):
            merged[key] = record

    for record in new_records:
        key = record_key(record)

        if key.strip("|"):
            merged[key] = record

    result = list(merged.values())

    result.sort(
        key=lambda item: item.get("date", ""),
        reverse=True
    )

    return result


# =========================================================
# BUILD OUTPUT
# =========================================================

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
        record for record in all_records
        if record.get("date") == today
    ]

    today_markets = sorted({
        record.get("market", "")
        for record in today_records
        if record.get("market")
    })

    valid_dates = [
        parse_date(record.get("date", ""))
        for record in all_records
    ]

    valid_dates = [
        date for date in valid_dates if date
    ]

    latest_date = max(valid_dates, default="")

    unmapped = {}

    for record in all_records:
        if (
            not record.get("district")
            or not record.get("taluka")
        ):
            code = record.get("market_code", "")

            unmapped[code] = {
                "market": record.get("market", ""),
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
            max(0, len(markets) - len(today_markets))
        ),
        "failed_markets": failed_markets,
        "unmapped_markets": list(unmapped.values()),
        "records": all_records
    }


# =========================================================
# SAFE JSON SAVE
# =========================================================

def save_output(output):
    temp_file = OUTPUT_FILE.with_suffix(".tmp")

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

    # Backup existing file only after new JSON is ready.
    if OUTPUT_FILE.exists():
        shutil.copy2(
            OUTPUT_FILE,
            BACKUP_FILE
        )

    temp_file.replace(OUTPUT_FILE)


# =========================================================
# MAIN
# =========================================================

def main():
    now = datetime.now(IST)

    print("====================================")
    print("AGROVISION MARKET PRICE COLLECTOR")
    print("====================================")

    location_map = load_location_map()
    markets = load_market_codes()

    old_records = load_existing_records()

    new_records = []
    failed_markets = []

    for index, market in enumerate(markets, start=1):
        print(
            f"\n[{index}/{len(markets)}] "
            f"{market['market']} ({market['code']})"
        )

        try:
            records = fetch_market(
                market,
                location_map
            )

            new_records.extend(records)

            print("Fetched records:", len(records))

        except Exception as error:
            print("FAILED:", error)

            failed_markets.append({
                "market": market["market"],
                "code": market["code"],
                "error": str(error)
            })

        time.sleep(0.5)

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

    print("\n====================================")
    print("COLLECTION COMPLETED")
    print("====================================")
    print("Previous records:", len(old_records))
    print("Fetched records:", len(new_records))
    print("Total records:", len(all_records))
    print("Today's records:", output["today_records_count"])
    print("Today's markets:", output["today_markets_count"])
    print("Latest actual date:", output["latest_price_date"])
    print("Failed markets:", len(failed_markets))
    print("Unmapped markets:", output["unmapped_markets_count"])
    print("Saved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
