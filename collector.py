
import ast
import json
import os
import re
import shutil
import time
import hashlib
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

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

LOCATION_URL = (
    "https://raw.githubusercontent.com/"
    "jagrutimanatkar2008-dev/AgroVision-Market-Price/"
    "refs/heads/main/maharashtra_locations.json"
)

DATA_FILE = "market_prices.json"
BACKUP_FILE = "market_prices_backup.json"

MAX_WORKERS = 8
REQUEST_TIMEOUT = 30

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/json,*/*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": BASE_URL + "/ApmcDetail/APMCPriceInformation",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =========================================================
# HELPERS
# =========================================================

def india_now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def normalize(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "").strip()
    ).lower()


def clean(value):
    return re.sub(
        r"\s+",
        " ",
        str(value or "").strip()
    )


def parse_date(value):
    value = clean(value)

    for fmt in (
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d/%m/%y",
    ):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass

    return value


def safe_number(value):
    value = clean(value)
    value = value.replace(",", "")

    if value in ("", "-", "NA", "N/A", "null"):
        return ""

    return value


def get_json(url):
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


# =========================================================
# LOAD MAHARASHTRA LOCATIONS
# =========================================================

def load_locations():
    logging.info("Loading Maharashtra locations")

    data = get_json(LOCATION_URL)
    districts = data.get("districts", [])

    location_map = {}

    for district in districts:
        district_name = clean(
            district.get("district_english")
        )

        for taluka in district.get("talukas", []):
            taluka_name = clean(
                taluka.get("taluka_english")
            )

            if not district_name or not taluka_name:
                continue

            key = normalize(taluka_name)

            location_map.setdefault(key, []).append({
                "district": district_name,
                "taluka": taluka_name
            })

    logging.info(
        "Location entries loaded: %s",
        sum(len(v) for v in location_map.values())
    )

    return location_map


def map_market_location(market, location_map):
    name = normalize(market)

    if not name:
        return "", ""

    # Exact taluka matching only.
    matches = location_map.get(name, [])

    if len(matches) == 1:
        return (
            matches[0]["district"],
            matches[0]["taluka"]
        )

    # Ambiguous names must not be assigned incorrectly.
    return "", ""


# =========================================================
# LOAD MARKET LIST
# =========================================================

def load_markets():
    logging.info("Loading Maharashtra market list")

    response = session.get(
        MARKET_LIST_URL,
        timeout=REQUEST_TIMEOUT
    )
    response.raise_for_status()

    source = response.text

    match = re.search(
        r"mandi_code\s*=\s*(\[[\s\S]*?\])",
        source
    )

    if not match:
        match = re.search(
            r"mandi_list\s*=\s*(\[[\s\S]*?\])",
            source
        )

    if not match:
        raise RuntimeError(
            "Market list structure not found"
        )

    try:
        values = ast.literal_eval(match.group(1))
    except Exception as error:
        raise RuntimeError(
            "Cannot parse market list: " + str(error)
        )

    markets = []

    for item in values:
        if isinstance(item, dict):
            code = (
                item.get("mandi_code")
                or item.get("code")
                or item.get("apmc_code")
            )
            name = (
                item.get("mandi_name")
                or item.get("name")
                or item.get("market")
            )
        else:
            continue

        if code and name:
            markets.append({
                "code": str(code).strip(),
                "name": clean(name)
            })

    # Remove exact duplicate codes.
    unique = {}

    for market in markets:
        unique[market["code"]] = market

    markets = list(unique.values())

    logging.info(
        "Markets loaded: %s",
        len(markets)
    )

    return markets


# =========================================================
# PARSE MSAMB HTML
# =========================================================

def extract_rows(html, market):
    soup = BeautifulSoup(html, "html.parser")

    tables = soup.find_all("table")

    if not tables:
        return []

    records = []

    current_date = ""

    for table in tables:
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"])

            if not cells:
                continue

            values = [
                clean(cell.get_text(" ", strip=True))
                for cell in cells
            ]

            joined = " ".join(values)

            date_match = re.search(
                r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
                joined
            )

            if date_match and len(values) <= 2:
                current_date = parse_date(
                    date_match.group(1)
                )
                continue

            if len(values) < 7:
                continue

            lower = normalize(" ".join(values))

            if (
                "commodity" in lower
                or "minimum" in lower
                or "maximum" in lower
                or "modal" in lower
                or "आवक" in lower
            ):
                continue

            # Expected MSAMB columns:
            # Commodity, Variety, Arrival, Unit,
            # Min Price, Max Price, Modal Price
            commodity = values[0]
            variety = values[1]
            arrival = values[2]
            unit = values[3]
            min_price = values[4]
            max_price = values[5]
            modal_price = values[6]

            if not commodity:
                continue

            if not any((
                min_price,
                max_price,
                modal_price
            )):
                continue

            records.append({
                "date": current_date,
                "commodity": commodity,
                "market": market["name"],
                "market_code": market["code"],
                "variety": variety,
                "unit": unit,
                "arrival": safe_number(arrival),
                "min_price": safe_number(min_price),
                "max_price": safe_number(max_price),
                "modal_price": safe_number(modal_price),
            })

    return records


# =========================================================
# FETCH ONE MARKET
# =========================================================

def fetch_market(market, location_map):
    code = market["code"]

    params = {
        "commodityCode": "null",
        "apmcCode": code,
    }

    try:
        response = session.get(
            DATA_URL,
            params=params,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        content = response.text

        # Some servers return JSON containing HTML.
        try:
            payload = response.json()

            if isinstance(payload, dict):
                content = (
                    payload.get("data")
                    or payload.get("html")
                    or payload.get("result")
                    or content
                )
        except ValueError:
            pass

        if not isinstance(content, str):
            content = str(content)

        records = extract_rows(content, market)

        if not records:
            logging.warning(
                "No parseable price rows for %s (%s), HTTP %s, content-type=%s",
                market["name"],
                code,
                response.status_code,
                response.headers.get("Content-Type", "")
            )

            return []

        district, taluka = map_market_location(
            market["name"],
            location_map
        )

        for record in records:
            record["district"] = district
            record["taluka"] = taluka

        logging.info(
            "%s (%s): %s records",
            market["name"],
            code,
            len(records)
        )

        return records

    except Exception as error:
        logging.error(
            "%s (%s): %s",
            market["name"],
            code,
            error
        )

        return None


# =========================================================
# RECORD DEDUPLICATION
# =========================================================

def record_key(record):
    fields = (
        "date",
        "commodity",
        "market",
        "market_code",
        "variety",
        "unit",
        "arrival",
        "min_price",
        "max_price",
        "modal_price",
        "district",
        "taluka",
    )

    raw = "|".join(
        normalize(record.get(field))
        for field in fields
    )

    return hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()


# =========================================================
# LOAD EXISTING DATA
# =========================================================

def load_existing():
    if not os.path.exists(DATA_FILE):
        return [], {}

    try:
        with open(
            DATA_FILE,
            "r",
            encoding="utf-8"
        ) as file:
            data = json.load(file)

        records = data.get("records", [])

        if not isinstance(records, list):
            records = []

        return records, data

    except Exception as error:
        raise RuntimeError(
            "Existing JSON could not be read. "
            "Stopping to protect old data: " + str(error)
        )


# =========================================================
# MERGE AND SAVE
# =========================================================

def merge_and_save(fetched_records):
    old_records, old_data = load_existing()

    # Never overwrite an existing backup.
    if (
        os.path.exists(DATA_FILE)
        and not os.path.exists(BACKUP_FILE)
    ):
        shutil.copy2(
            DATA_FILE,
            BACKUP_FILE
        )

        logging.info(
            "Backup created: %s",
            BACKUP_FILE
        )

    merged = []
    seen = set()

    for record in old_records:
        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if key not in seen:
            seen.add(key)
            merged.append(record)

    previous_count = len(merged)

    added = 0
    duplicates = 0

    for record in fetched_records:
        key = record_key(record)

        if key in seen:
            duplicates += 1
            continue

        seen.add(key)
        merged.append(record)
        added += 1

    now = india_now()

    dated_records = [
        r for r in merged
        if r.get("date")
    ]

    valid_dates = []

    for record in dated_records:
        date_value = parse_date(record["date"])

        try:
            valid_dates.append(
                datetime.strptime(
                    date_value,
                    "%Y-%m-%d"
                )
            )
        except ValueError:
            pass

    latest_date = (
        max(valid_dates).strftime("%Y-%m-%d")
        if valid_dates else ""
    )

    today = now.strftime("%Y-%m-%d")

    today_records = [
        r for r in merged
        if parse_date(r.get("date", "")) == today
    ]

    today_markets = {
        r.get("market_code") or r.get("market")
        for r in today_records
    }

    output = dict(old_data)

    output.update({
        "source": "MSAMB",
        "source_url": (
            BASE_URL
            + "/ApmcDetail/APMCPriceInformation"
        ),
        "updated_at": now.isoformat(),
        "india_date": now.strftime("%d/%m/%Y"),
        "latest_price_date": latest_date,
        "today_records_count": len(today_records),
        "today_markets_count": len(today_markets),
        "total_records": len(merged),
        "new_records": len(fetched_records),
        "previous_records": previous_count,
        "new_records_added": added,
        "exact_duplicates_skipped": duplicates,
        "records": merged,
    })

    temp = DATA_FILE + ".tmp"

    with open(
        temp,
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            output,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp, DATA_FILE)

    logging.info("==============================")
    logging.info("MERGE REPORT")
    logging.info("Old records preserved: %s", previous_count)
    logging.info("Fetched records: %s", len(fetched_records))
    logging.info("New records added: %s", added)
    logging.info("Duplicates skipped: %s", duplicates)
    logging.info("Final records: %s", len(merged))
    logging.info("Today's records: %s", len(today_records))
    logging.info("Today's markets: %s", len(today_markets))
    logging.info("Latest actual date: %s", latest_date)
    logging.info("JSON saved successfully")
    logging.info("==============================")


# =========================================================
# MAIN
# =========================================================

def main():
    logging.info("AGROVISION MARKET PRICE COLLECTOR STARTED")

    location_map = load_locations()
    markets = load_markets()

    all_records = []
    failed_markets = []

    logging.info(
        "Starting collection for %s markets",
        len(markets)
    )

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                fetch_market,
                market,
                location_map
            ): market
            for market in markets
        }

        for future in as_completed(futures):
            market = futures[future]

            try:
                result = future.result()

                if result is None:
                    failed_markets.append(market)
                else:
                    all_records.extend(result)

            except Exception as error:
                logging.error(
                    "Market processing error %s: %s",
                    market["name"],
                    error
                )
                failed_markets.append(market)

    logging.info("==============================")
    logging.info("COLLECTION COMPLETED")
    logging.info("Fetched records: %s", len(all_records))
    logging.info("Total markets: %s", len(markets))
    logging.info("Failed markets: %s", len(failed_markets))
    logging.info("==============================")

    # Do not overwrite data when every market returns zero.
    if not all_records:
        logging.error(
            "ZERO RECORDS FETCHED. Existing JSON preserved."
        )
        return

    merge_and_save(all_records)

    logging.info("UPDATE COMPLETED")


if __name__ == "__main__":
    main()
