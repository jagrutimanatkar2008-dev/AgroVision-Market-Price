
import ast
import json
import re
import time
from pathlib import Path
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup


# ==========================================
# CONFIGURATION
# ==========================================

BASE_URL = "https://www.msamb.com"

PAGE_URL = BASE_URL + "/ApmcDetail"

DATA_URL = BASE_URL + "/ApmcDetail/DataGridBind"

MARKET_LIST_URL = (
    "https://raw.githubusercontent.com/"
    "vicharanashala/Mandi/main/utils/maharashtra.py"
)

OUTPUT_FILE = "market_prices.json"
LOCATION_FILE = "maharashtra_locations.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": PAGE_URL
}


# ==========================================
# VERIFIED MARKET CODE MAPPING
# ==========================================

MARKET_CODE_MAP = {
    "077": {
        "district": "Washim",
        "taluka": "Karanja"
    }
}


# ==========================================
# NORMALIZE
# ==========================================

ALIASES = {
    "ahmednagar": "ahilyanagar",
    "osmanabad": "dharashiv",
    "aurangabad": "chhatrapati sambhajinagar",
    "nasik": "nashik",
    "yeotmal": "yavatmal",
    "sangali": "sangli"
}


def normalize(value):

    value = str(value or "").lower().strip()

    for old, new in ALIASES.items():
        value = value.replace(old, new)

    return re.sub(r"[^a-z0-9]", "", value)


# ==========================================
# LOAD LOCATION DATA
# ==========================================

def load_location_map():

    path = Path(LOCATION_FILE)

    if not path.exists():
        raise RuntimeError(
            "maharashtra_locations.json not found"
        )

    data = json.loads(
        path.read_text(encoding="utf-8")
    )

    mapping = {}

    for district in data.get("districts", []):

        district_name = district.get(
            "district_english", ""
        )

        for taluka in district.get("talukas", []):

            taluka_name = taluka.get(
                "taluka_english", ""
            )

            if not taluka_name:
                continue

            entry = {
                "district": district_name,
                "taluka": taluka_name
            }

            key = normalize(taluka_name)

            mapping.setdefault(key, []).append(entry)

    return mapping


# ==========================================
# MARKET LOCATION
# ==========================================

def map_market_location(
    market_name,
    market_code,
    location_map
):

    code = str(market_code).strip()

    # Exact market-code mapping
    if code in MARKET_CODE_MAP:
        return MARKET_CODE_MAP[code].copy()

    # Submarket code: use parent APMC code
    # only when the parent code has a verified mapping.
    if len(code) == 5 and code[:3] in MARKET_CODE_MAP:
        return MARKET_CODE_MAP[code[:3]].copy()

    original = str(market_name or "").strip()

    # Exact market name match
    candidates = location_map.get(
        normalize(original), []
    )

    # Try main part of compound market name
    if not candidates:

        base_name = re.split(
            r"[-(/]",
            original
        )[0].strip()

        candidates = location_map.get(
            normalize(base_name), []
        )

    # Accept only unique match
    if len(candidates) == 1:
        return candidates[0].copy()

    return {
        "district": "",
        "taluka": ""
    }


# ==========================================
# LOAD APMC MARKETS
# ==========================================

def load_market_codes(session):

    print("Loading APMC markets...")

    response = session.get(
        MARKET_LIST_URL,
        timeout=40
    )

    response.raise_for_status()

    match = re.search(
        r"mandi_code\s*=\s*(\[.*?\])",
        response.text,
        re.S
    )

    if not match:
        raise RuntimeError(
            "APMC code list not found"
        )

    markets = ast.literal_eval(match.group(1))

    if not markets:
        raise RuntimeError(
            "APMC list is empty"
        )

    return markets


# ==========================================
# EXTRACT HTML
# ==========================================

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

    except ValueError:
        pass

    return html


# ==========================================
# FETCH MARKET PRICES
# ==========================================

def fetch_market(
    session,
    market,
    location_map
):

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
        timeout=40
    )

    response.raise_for_status()

    html = extract_html(response)

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    location = map_market_location(
        market_name,
        market_code,
        location_map
    )

    records = []

    current_date = ""

    for row in soup.find_all("tr"):

        cells = row.find_all("td")

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        if len(values) == 1:
            current_date = values[0]
            continue

        if len(values) != 7:
            continue

        if not values[0]:
            continue

        if normalize(values[0]) in {
            "commodity",
            "crop",
            "commodityname"
        }:
            continue

        records.append({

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

        })

    return records


# ==========================================
# OLD DATA HISTORY
# ==========================================

def record_key(record):

    return "|".join([
        str(record.get("date", "")),
        normalize(record.get("market", "")),
        normalize(record.get("commodity", "")),
        normalize(record.get("variety", "")),
        normalize(record.get("unit", ""))
    ])


def load_old_records():

    path = Path(OUTPUT_FILE)

    if not path.exists():
        return []

    try:

        old_data = json.loads(
            path.read_text(encoding="utf-8")
        )

        records = old_data.get("records", [])

        if isinstance(records, list):
            print(
                "Previous records loaded:",
                len(records)
            )
            return records

    except Exception as error:

        print(
            "Could not read previous JSON:",
            error
        )

    return []


def merge_records(old_records, new_records):

    merged = {}

    # Keep historical records
    for record in old_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if key.strip("|"):
            merged[key] = record

    # New records replace matching old records
    for record in new_records:

        key = record_key(record)

        if key.strip("|"):
            merged[key] = record

    result = list(merged.values())

    return result


# ==========================================
# MAIN
# ==========================================

def main():

    new_records = []

    failed_markets = []

    successful_markets = 0

    markets = []

    with requests.Session() as session:

        session.headers.update(HEADERS)

        print("Opening MSAMB...")

        page = session.get(
            PAGE_URL,
            timeout=40
        )

        page.raise_for_status()

        markets = load_market_codes(session)

        location_map = load_location_map()

        for index, market in enumerate(
            markets,
            start=1
        ):

            name = market["text"]

            print(
                f"[{index}/{len(markets)}] {name}"
            )

            try:

                records = fetch_market(
                    session,
                    market,
                    location_map
                )

                new_records.extend(records)

                successful_markets += 1

                print(
                    "Prices found:",
                    len(records)
                )

            except Exception as error:

                failed_markets.append({
                    "market": name,
                    "code": market["value"],
                    "error": str(error)
                })

                print(
                    "FAILED:",
                    error
                )

            time.sleep(0.3)

    # Do not overwrite good old data
    # if the entire collection returns empty.
    if not new_records:

        raise RuntimeError(
            "No new records received. "
            "Previous JSON has not been overwritten."
        )

    old_records = load_old_records()

    all_records = merge_records(
        old_records,
        new_records
    )

    # Recheck mapping for all retained records
    for record in all_records:

        code = str(record.get("market_code", ""))

        location = map_market_location(
            record.get("market", ""),
            code,
            location_map
        )

        if location["district"]:
            record["district"] = location["district"]
            record["taluka"] = location["taluka"]

    unmapped = {}

    for record in all_records:

        if not record.get("district"):

            key = (
                record.get("market", ""),
                str(record.get("market_code", ""))
            )

            unmapped[key] = {
                "market": key[0],
                "code": key[1]
            }

    output = {

        "source": "MSAMB",

        "source_url": (
            "https://www.msamb.com/"
            "ApmcDetail/APMCPriceInformation"
        ),

        "updated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "total_records": len(all_records),

        "new_records": len(new_records),

        "previous_records": len(old_records),

        "total_markets": len(markets),

        "successful_markets": successful_markets,

        "failed_markets_count": len(failed_markets),

        "unmapped_markets_count": len(unmapped),

        "failed_markets": failed_markets,

        "unmapped_markets": list(unmapped.values()),

        "records": all_records

    }

    Path(OUTPUT_FILE).write_text(

        json.dumps(
            output,
            ensure_ascii=False,
            indent=2
        ),

        encoding="utf-8"

    )

    print("--------------------------------")

    print("COLLECTION COMPLETE")

    print("Markets:", len(markets))

    print("New records:", len(new_records))

    print("Previous records:", len(old_records))

    print("Total saved records:", len(all_records))

    print("Failed markets:", len(failed_markets))

    print("Unmapped markets:", len(unmapped))

    print("--------------------------------")


if __name__ == "__main__":
    main()
