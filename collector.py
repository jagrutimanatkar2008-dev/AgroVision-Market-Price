
import ast
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup


# ------------------------------------------
# CONFIGURATION
# ------------------------------------------

BASE_URL = "https://www.msamb.com"

PAGE_URL = (
    f"{BASE_URL}/ApmcDetail"
)

DATA_URL = (
    f"{BASE_URL}/ApmcDetail/DataGridBind"
)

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


# ------------------------------------------
# TEXT NORMALIZATION
# ------------------------------------------

ALIASES = {
    "ahmednagar": "ahilyanagar",
    "osmanabad": "dharashiv",
    "aurangabad": "chhatrapati sambhajinagar",
    "nasik": "nashik"
}


def normalize(value):
    value = str(value or "").lower().strip()

    for old, new in ALIASES.items():
        value = value.replace(old, new)

    return re.sub(r"[^a-z0-9]", "", value)


# ------------------------------------------
# LOAD MAHARASHTRA DISTRICTS/TALUKAS
# ------------------------------------------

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

    districts = data.get("districts", [])

    for district in districts:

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

            mapping.setdefault(
                key, []
            ).append(entry)

    print(
        "Districts:",
        len(districts)
    )

    print(
        "Taluka names:",
        sum(len(d.get("talukas", [])) for d in districts)
    )

    return mapping


# ------------------------------------------
# MAP APMC MARKET TO TALUKA
# ------------------------------------------

def map_market_location(market_name, location_map):

    original = str(market_name or "").strip()

    if not original:
        return {
            "district": "",
            "taluka": ""
        }

    market_key = normalize(original)

    # First: exact match
    candidates = location_map.get(
        market_key, []
    )

    # Second: try first part of compound name
    if not candidates:

        base_name = re.split(
            r"[-(/]",
            original
        )[0].strip()

        base_key = normalize(base_name)

        candidates = location_map.get(
            base_key, []
        )

    # Third: district hint inside brackets
    bracket = re.search(
        r"\((.*?)\)",
        original
    )

    if bracket and candidates:

        district_hint = normalize(
            bracket.group(1)
        )

        filtered = [
            item for item in candidates
            if normalize(item["district"]) == district_hint
        ]

        if len(filtered) == 1:
            return filtered[0]

    # Accept only unambiguous matches
    if len(candidates) == 1:
        return candidates[0]

    return {
        "district": "",
        "taluka": ""
    }


# ------------------------------------------
# LOAD APMC MARKET CODES
# ------------------------------------------

def load_market_codes(session):

    print("Loading Maharashtra APMC list...")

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
            "APMC market code list not found"
        )

    markets = ast.literal_eval(
        match.group(1)
    )

    if not markets:
        raise RuntimeError(
            "APMC market list is empty"
        )

    print(
        "Total APMC markets:",
        len(markets)
    )

    return markets


# ------------------------------------------
# EXTRACT HTML FROM RESPONSE
# ------------------------------------------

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


# ------------------------------------------
# PARSE MARKET PRICE TABLE
# ------------------------------------------

def parse_market_prices(
    html,
    market_name,
    location_map
):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    records = []

    current_date = ""

    location = map_market_location(
        market_name,
        location_map
    )

    for row in soup.find_all("tr"):

        cells = row.find_all("td")

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Date row
        if len(values) == 1:

            current_date = values[0]
            continue

        # Expected 7 columns
        if len(values) != 7:
            continue

        if not values[0]:
            continue

        # Ignore possible table headings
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


# ------------------------------------------
# FETCH ONE MARKET
# ------------------------------------------

def fetch_market(
    session,
    market,
    location_map
):

    params = {

        "commodityCode": "null",

        "apmcCode": market["value"]

    }

    response = session.get(

        DATA_URL,

        params=params,

        headers=HEADERS,

        timeout=40

    )

    response.raise_for_status()

    html = extract_html(response)

    return parse_market_prices(

        html,

        market["text"],

        location_map

    )


# ------------------------------------------
# MAIN COLLECTOR
# ------------------------------------------

def main():

    all_records = []

    failed_markets = []

    unmapped_markets = []

    successful_markets = 0

    with requests.Session() as session:

        session.headers.update(HEADERS)

        print("Opening MSAMB website...")

        page = session.get(
            PAGE_URL,
            timeout=40
        )

        page.raise_for_status()

        markets = load_market_codes(
            session
        )

        location_map = load_location_map()

        total = len(markets)

        for index, market in enumerate(
            markets,
            start=1
        ):

            name = market["text"]

            print(
                f"[{index}/{total}] Fetching {name}"
            )

            try:

                records = fetch_market(

                    session,

                    market,

                    location_map

                )

                all_records.extend(records)

                successful_markets += 1

                print(
                    "  Prices found:",
                    len(records)
                )

                if records and not records[0]["district"]:

                    unmapped_markets.append({

                        "market": name,

                        "code": market["value"]

                    })

            except Exception as error:

                failed_markets.append({

                    "market": name,

                    "code": market["value"],

                    "error": str(error)

                })

                print(
                    "  FAILED:",
                    error
                )

            time.sleep(0.3)

    if not all_records:

        raise RuntimeError(
            "No market prices received from MSAMB."
        )

    # --------------------------------------
    # OUTPUT JSON
    # --------------------------------------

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

        "total_markets": len(markets),

        "successful_markets": successful_markets,

        "failed_markets_count": len(failed_markets),

        "unmapped_markets_count": len(unmapped_markets),

        "failed_markets": failed_markets,

        "unmapped_markets": unmapped_markets,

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

    # --------------------------------------
    # SUMMARY
    # --------------------------------------

    print("--------------------------------")

    print("MARKET PRICE COLLECTION COMPLETE")

    print("Total markets:", len(markets))

    print("Successful markets:", successful_markets)

    print("Price records:", len(all_records))

    print("Failed markets:", len(failed_markets))

    print("Unmapped markets:", len(unmapped_markets))

    print("Output:", OUTPUT_FILE)

    print("--------------------------------")


if __name__ == "__main__":

    main()
