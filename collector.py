import ast
import json
import re
import time
from pathlib import Path
from datetime import datetime, timezone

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
# फक्त खात्री असलेले mapping.
# उरलेले बाजार location JSON मधून unique exact match होतील.
# चुकीचा तालुका दाखवण्यापेक्षा unmapped ठेवला जाईल.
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

    if not isinstance(data, dict):
        raise RuntimeError("Invalid location JSON.")

    districts = data.get("districts", [])

    if not districts:
        raise RuntimeError("District list not found.")

    mapping = {}

    for district in districts:

        district_name = str(
            district.get("district_english", "")
        ).strip()

        for taluka in district.get("talukas", []):

            taluka_name = str(
                taluka.get("taluka_english", "")
            ).strip()

            if not district_name or not taluka_name:
                continue

            entry = {
                "district": district_name,
                "taluka": taluka_name
            }

            key = normalize(taluka_name)

            mapping.setdefault(key, []).append(entry)

    print(
        "Districts loaded:",
        len(districts)
    )

    print(
        "Unique taluka-name keys:",
        len(mapping)
    )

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

    # 1. Explicit market-code mapping
    if code in MARKET_CODE_MAP:
        return MARKET_CODE_MAP[code].copy()

    original = str(market_name or "").strip()

    if not original:
        return {
            "district": "",
            "taluka": ""
        }

    # 2. Exact normalized market name
    candidates = location_map.get(
        normalize(original), []
    )

    if len(candidates) == 1:
        return candidates[0].copy()

    # 3. Try only safe, known spelling aliases
    alias_name = ALIASES.get(
        original.lower(),
        ""
    )

    if alias_name:
        candidates = location_map.get(
            normalize(alias_name), []
        )

        if len(candidates) == 1:
            return candidates[0].copy()

    # Do not guess compound/submarket locations.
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

        name = str(market.get("text", "")).strip()
        code = str(market.get("value", "")).strip()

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
        raise RuntimeError("MSAMB returned invalid HTML data.")

    return html


# =========================================================
# DATE VALIDATION
# =========================================================

def is_date_heading(value):

    value = str(value or "").strip()

    patterns = [
        r"^\d{1,2}/\d{1,2}/\d{4}$",
        r"^\d{1,2}-\d{1,2}-\d{4}$"
    ]

    return any(
        re.match(pattern, value)
        for pattern in patterns
    )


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

        cells = row.find_all(["td", "th"])

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Date heading row
        if len(values) == 1 and is_date_heading(values[0]):
            current_date = values[0]
            continue

        # Expected price row: 7 columns
        if len(values) != 7:
            continue

        if not current_date:
            continue

        if not values[0].strip():
            continue

        header = normalize(values[0])

        if header in {
            "commodity",
            "crop",
            "commodityname"
        }:
            continue

        # Price should be present
        if not values[6].strip():
            continue

        record = {
            "date": current_date,
            "commodity": values[0].strip(),
            "market": market_name,
            "market_code": market_code,
            "variety": values[1].strip(),
            "unit": values[2].strip(),
            "arrival": values[3].strip(),
            "min_price": values[4].strip(),
            "max_price": values[5].strip(),
            "modal_price": values[6].strip(),
            "district": location["district"],
            "taluka": location["taluka"]
        }

        records.append(record)

    return records


# =========================================================
# LOSSLESS RECORD FINGERPRINT
# =========================================================
# वेगळी आवक किंवा वेगळे भाव असतील तर ती वेगळी नोंद राहील.
# District/taluka key मध्ये नाहीत, कारण mapping सुधारल्यास
# त्याच भावाच्या नोंदीला नवीन duplicate बनवायचे नाही.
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
        normalize(record.get(field, ""))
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

    # Keep every old row. Do not convert old rows into a
    # dictionary because that can silently discard records.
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

        if not key.strip("|"):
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

        if location.get("district") and location.get("taluka"):
            record["district"] = location["district"]
            record["taluka"] = location["taluka"]

    return records


# =========================================================
# GET UNMAPPED MARKETS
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

    # Verify temporary JSON
    check_data = json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    if not isinstance(check_data.get("records"), list):
        raise RuntimeError("Temporary JSON verification failed.")

    if len(check_data["records"]) != output["total_records"]:
        raise RuntimeError("Record count verification failed.")

    # Backup current file before replacing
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

    with requests.Session() as session:

        session.headers.update(HEADERS)

        print("Opening MSAMB website...")

        page = session.get(
            PAGE_URL,
            timeout=REQUEST_TIMEOUT
        )

        page.raise_for_status()

        markets = load_market_codes(session)
        location_map = load_location_map()

        for index, market in enumerate(markets, start=1):

            print(
                f"[{index}/{len(markets)}] "
                f"Fetching {market['text']} ({market['value']})"
            )

            try:

                records = fetch_market(
                    session,
                    market,
                    location_map
                )

                new_records.extend(records)
                successful_markets += 1

                print("Prices found:", len(records))

            except Exception as error:

                failed_markets.append({
                    "market": market["text"],
                    "code": market["value"],
                    "error": str(error)
                })

                print("FAILED:", market["text"], error)

            time.sleep(REQUEST_DELAY)

    if not new_records:
        raise RuntimeError(
            "No MSAMB price records received. "
            "Previous JSON was not changed."
        )

    # Do not publish a severely incomplete collection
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

    # Safety: old rows must never disappear
    if len(all_records) < len(old_records):
        raise RuntimeError(
            "Safety check failed. Previous JSON was not changed."
        )

    unmapped = get_unmapped_markets(all_records)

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
        "new_distinct_records_added": added_count,
        "previous_records": len(old_records),
        "total_markets": len(markets),
        "successful_markets": successful_markets,
        "failed_markets_count": len(failed_markets),
        "unmapped_markets_count": len(unmapped),
        "failed_markets": failed_markets,
        "unmapped_markets": unmapped,
        "records": all_records
    }

    save_json_safely(output)

    print()
    print("====================================")
    print("MSAMB COLLECTION COMPLETE")
    print("====================================")
    print("Markets:", len(markets))
    print("Successful markets:", successful_markets)
    print("Failed markets:", len(failed_markets))
    print("Raw fetched rows:", len(new_records))
    print("Previous records:", len(old_records))
    print("Distinct new rows added:", added_count)
    print("Total saved records:", len(all_records))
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
