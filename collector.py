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

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": PAGE_URL
}

REQUEST_TIMEOUT = 45
REQUEST_DELAY = 0.3


# =========================================================
# VERIFIED MARKET CODE MAPPING
# =========================================================
#
# फक्त खात्री असलेले mapping येथे ठेवा.
# चुकीचा जिल्हा/तालुका दाखवण्यापेक्षा रिकामे ठेवणे योग्य.
#
# नवीन mapping जोडताना market code आणि location JSON
# मधील अचूक district/taluka नाव तपासणे आवश्यक आहे.
# =========================================================

MARKET_CODE_MAP = {
    "077": {
        "district": "Washim",
        "taluka": "Karanja"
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
    "dhamangaon rly": "dhamangaon railway",
    "gevarai": "georai",
    "malegaon washim": "malegaon"
}


# =========================================================
# NORMALIZATION
# =========================================================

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
        raise RuntimeError("Invalid location JSON format.")

    districts = data.get("districts", [])

    if not districts:
        raise RuntimeError(
            "District list not found in location JSON."
        )

    mapping = {}

    for district in districts:

        district_name = district.get(
            "district_english", ""
        ).strip()

        for taluka in district.get("talukas", []):

            taluka_name = taluka.get(
                "taluka_english", ""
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
        "Location data loaded:",
        len(districts),
        "districts"
    )

    return mapping


# =========================================================
# MARKET LOCATION MAPPING
# =========================================================

def map_market_location(
    market_name,
    market_code,
    location_map
):

    code = str(market_code or "").strip()

    # 1. Exact verified market-code mapping
    if code in MARKET_CODE_MAP:

        return MARKET_CODE_MAP[code].copy()

    original = str(market_name or "").strip()

    if not original:
        return {
            "district": "",
            "taluka": ""
        }

    # 2. Exact market name matching
    candidates = location_map.get(
        normalize(original), []
    )

    # 3. Accept only one exact taluka match
    if len(candidates) == 1:
        return candidates[0].copy()

    # 4. Do not guess when multiple talukas have same name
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
        raise RuntimeError(
            "APMC market list is empty or invalid."
        )

    valid_markets = []

    for market in markets:

        if not isinstance(market, dict):
            continue

        name = str(market.get("text", "")).strip()
        code = str(market.get("value", "")).strip()

        if not name or not code:
            continue

        valid_markets.append({
            "text": name,
            "value": code
        })

    if not valid_markets:
        raise RuntimeError(
            "No valid APMC markets found."
        )

    print(
        "Total APMC markets:",
        len(valid_markets)
    )

    return valid_markets


# =========================================================
# EXTRACT HTML FROM MSAMB RESPONSE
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

    except ValueError:
        pass

    return html


# =========================================================
# FETCH ONE MARKET'S PRICES
# =========================================================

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

        cells = row.find_all("td")

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Date heading row
        if len(values) == 1:

            current_date = values[0].strip()
            continue

        # Expected MSAMB price row has 7 columns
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

        # Do not save rows without a date
        if not current_date:
            continue

        # Do not save rows without a modal price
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
# RECORD KEY
# =========================================================
#
# बाजाराचे नाव सारखे असू शकते.
# म्हणून market_code हा key मध्ये आवश्यक आहे.
#
# एका बाजारातील एकाच दिवशी एकाच पिकाची नोंद
# नवीन भाव आल्यास update होईल.
# =========================================================

def record_key(record):

    market_code = str(
        record.get("market_code", "")
    ).strip()

    market_name = normalize(
        record.get("market", "")
    )

    market_identifier = (
        market_code if market_code
        else market_name
    )

    parts = [

        market_identifier,

        str(record.get("date", "")).strip(),

        normalize(record.get("commodity", "")),

        normalize(record.get("variety", "")),

        normalize(record.get("unit", ""))

    ]

    return "|".join(parts)


# =========================================================
# LOAD OLD JSON DATA
# =========================================================

def load_old_records():

    if not OUTPUT_FILE.exists():

        print("Previous JSON not found. Starting new file.")

        return []

    try:

        old_data = json.loads(
            OUTPUT_FILE.read_text(encoding="utf-8")
        )

        if not isinstance(old_data, dict):
            raise ValueError("Invalid JSON root.")

        records = old_data.get("records")

        if not isinstance(records, list):
            raise ValueError(
                "Previous JSON records list is missing."
            )

        valid_records = [
            record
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
            "Existing data was not changed. Error: "
            + str(error)
        )


# =========================================================
# MERGE OLD AND NEW RECORDS
# =========================================================

def merge_records(old_records, new_records):

    merged = {}

    # First keep all old records
    for record in old_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if not key.strip("|"):
            continue

        merged[key] = record.copy()

    # Then update matching records with new MSAMB data
    for record in new_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if not key.strip("|"):
            continue

        new_record = record.copy()

        old_record = merged.get(key)

        # If new mapping is blank, preserve an existing
        # known district/taluka instead of erasing it.
        if old_record:

            if not new_record.get("district"):
                new_record["district"] = old_record.get(
                    "district", ""
                )

            if not new_record.get("taluka"):
                new_record["taluka"] = old_record.get(
                    "taluka", ""
                )

        merged[key] = new_record

    return list(merged.values())


# =========================================================
# RECHECK LOCATION FOR ALL RECORDS
# =========================================================

def update_record_locations(records, location_map):

    for record in records:

        code = str(
            record.get("market_code", "")
        ).strip()

        location = map_market_location(
            record.get("market", ""),
            code,
            location_map
        )

        if location.get("district"):

            record["district"] = location["district"]

            record["taluka"] = location["taluka"]

    return records


# =========================================================
# GET UNMAPPED MARKETS
# =========================================================

def get_unmapped_markets(records):

    unmapped = {}

    for record in records:

        if not record.get("district"):

            market_name = record.get("market", "")

            market_code = str(
                record.get("market_code", "")
            )

            key = (market_name, market_code)

            unmapped[key] = {

                "market": market_name,

                "code": market_code

            }

    return list(unmapped.values())


# =========================================================
# SAFE JSON WRITE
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

    # Write temporary file first
    temp_file.write_text(
        json_text,
        encoding="utf-8"
    )

    # Verify temporary JSON before replacing old file
    check_data = json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    if not isinstance(check_data.get("records"), list):
        raise RuntimeError(
            "Temporary JSON verification failed."
        )

    # Keep a backup of the existing JSON
    if OUTPUT_FILE.exists():

        BACKUP_FILE.write_text(
            OUTPUT_FILE.read_text(encoding="utf-8"),
            encoding="utf-8"
        )

    # Replace only after successful validation
    temp_file.replace(OUTPUT_FILE)


# =========================================================
# MAIN COLLECTOR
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

        # Load source data
        markets = load_market_codes(session)

        location_map = load_location_map()

        # Fetch all APMC markets
        for index, market in enumerate(
            markets,
            start=1
        ):

            market_name = market["text"]

            market_code = market["value"]

            print(
                f"[{index}/{len(markets)}] "
                f"Fetching {market_name} ({market_code})"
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

                    "market": market_name,

                    "code": market_code,

                    "error": str(error)

                })

                print(
                    "FAILED:",
                    market_name,
                    error
                )

            time.sleep(REQUEST_DELAY)

    # Stop if the entire collection returned no prices
    if not new_records:

        raise RuntimeError(
            "No new MSAMB price records received. "
            "Previous JSON was not overwritten."
        )

    # Load old data only after successful collection
    old_records = load_old_records()

    # Merge without losing historical data
    all_records = merge_records(
        old_records,
        new_records
    )

    # Protect against unexpected record loss
    if len(all_records) < len(old_records):

        raise RuntimeError(
            "Safety check failed: merged record count "
            "is smaller than previous record count. "
            "Previous JSON was not overwritten."
        )

    # Update locations using verified mappings
    all_records = update_record_locations(
        all_records,
        location_map
    )

    # Build unmapped market list
    unmapped = get_unmapped_markets(
        all_records
    )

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

        "unmapped_markets": unmapped,

        "records": all_records

    }

    # Save safely
    save_json_safely(output)

    # Final report
    print()
    print("====================================")
    print("MSAMB COLLECTION COMPLETE")
    print("====================================")

    print("Markets:", len(markets))

    print("Successful markets:", successful_markets)

    print("Failed markets:", len(failed_markets))

    print("New records:", len(new_records))

    print("Previous records:", len(old_records))

    print("Total saved records:", len(all_records))

    print("Unmapped markets:", len(unmapped))

    print("JSON backup:", BACKUP_FILE)

    print("====================================")


# =========================================================
# RUN
# =========================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        print()
        print("COLLECTOR STOPPED:")
        print(str(error))
        raise
