import ast
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.msamb.com"
PAGE_URL = f"{BASE_URL}/ApmcDetail"
DATA_URL = f"{BASE_URL}/ApmcDetail/DataGridBind"

# Maharashtra APMC market codes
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


def normalize(value):
    return re.sub(
        r"[^a-z0-9]",
        "",
        str(value).lower()
    )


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
        raise RuntimeError("APMC market code list not found.")

    markets = ast.literal_eval(match.group(1))

    if not markets:
        raise RuntimeError("APMC market list is empty.")

    print("APMC markets:", len(markets))
    return markets


def load_location_map():
    path = Path(LOCATION_FILE)

    if not path.exists():
        print("Location file not found; district mapping unavailable.")
        return {}

    data = json.loads(path.read_text(encoding="utf-8"))

    mapping = {}

    for district in data.get("districts", []):
        district_name = district.get("district_english", "")

        for taluka in district.get("talukas", []):
            taluka_name = taluka.get("taluka_english", "")

            if taluka_name:
                mapping[normalize(taluka_name)] = {
                    "district": district_name,
                    "taluka": taluka_name
                }

    return mapping


def map_market_location(market_name, location_map):
    name = normalize(market_name)

    # Exact taluka-name match only.
    if name in location_map:
        return location_map[name]

    # Try the main market name before a sub-market suffix.
    base_name = normalize(market_name.split("-")[0])

    if base_name in location_map:
        return location_map[base_name]

    return {
        "district": "",
        "taluka": ""
    }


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


def parse_market_prices(html, market_name, location_map):
    soup = BeautifulSoup(html, "html.parser")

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

        # Date heading row
        if len(cells) == 1:
            current_date = cells[0].get_text(
                " ",
                strip=True
            )
            continue

        # Commodity rows
        if len(cells) != 7:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        if not values[0]:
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


def fetch_market(session, market, location_map):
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


def main():
    all_records = []
    failed_markets = []

    with requests.Session() as session:
        session.headers.update(HEADERS)

        # Start an MSAMB session first.
        print("Opening MSAMB...")
        page = session.get(PAGE_URL, timeout=40)
        page.raise_for_status()

        markets = load_market_codes(session)
        location_map = load_location_map()

        for index, market in enumerate(markets, start=1):
            name = market["text"]

            print(
                f"[{index}/{len(markets)}] "
                f"Fetching {name}"
            )

            try:
                records = fetch_market(
                    session,
                    market,
                    location_map
                )

                all_records.extend(records)

                print("  Prices found:", len(records))

            except Exception as error:
                failed_markets.append({
                    "market": name,
                    "code": market["value"],
                    "error": str(error)
                })

                print("  FAILED:", error)

            time.sleep(0.3)

    if not all_records:
        raise RuntimeError(
            "No price records received from MSAMB. "
            "Check the failed market errors."
        )

    output = {
        "source": "MSAMB",
        "source_url": (
            "https://www.msamb.com/"
            "ApmcDetail/APMCPriceInformation"
        ),
        "updated_at": datetime.now().astimezone().isoformat(),
        "total_records": len(all_records),
        "total_markets": len(markets),
        "failed_markets": failed_markets,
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
    print("MARKET PRICE COLLECTION COMPLETE")
    print("Markets:", len(markets))
    print("Price records:", len(all_records))
    print("Failed markets:", len(failed_markets))
    print("File:", OUTPUT_FILE)
    print("--------------------------------")


if __name__ == "__main__":
    main()
