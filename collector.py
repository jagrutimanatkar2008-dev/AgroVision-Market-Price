
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.msamb.com"
MAIN_URL = f"{BASE_URL}/ApmcDetail/ArrivalPriceInfo"
DETAIL_URL = f"{BASE_URL}/ApmcDetail/DataGridBind"

OUTPUT_FILE = "market_prices.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Referer": MAIN_URL,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}


def normalize_date(value):
    value = value.strip()

    formats = [
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d/%m/%y"
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass

    return value


def get_commodities(session):
    print("Opening MSAMB website...")

    response = session.get(
        MAIN_URL,
        headers=HEADERS,
        timeout=40
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    dropdown = soup.select_one("#CommoditiesId")

    if dropdown is None:
        raise RuntimeError(
            "Commodity dropdown not found. "
            "MSAMB website structure may have changed."
        )

    commodities = []

    for option in dropdown.select("option"):
        code = option.get("value", "").strip()
        name = option.get_text(strip=True)

        if code and name:
            commodities.append({
                "code": code,
                "name": name
            })

    if not commodities:
        raise RuntimeError("No commodities found on MSAMB website.")

    print("Commodities found:", len(commodities))
    return commodities


def get_commodity_prices(session, commodity):
    params = {
        "commodityCode": commodity["code"],
        "apmcCode": "null"
    }

    response = session.get(
        DETAIL_URL,
        params=params,
        headers=HEADERS,
        timeout=40
    )
    response.raise_for_status()

    html = response.text

    # Some responses may contain HTML wrapped in JSON.
    try:
        payload = response.json()

        if isinstance(payload, dict):
            html = (
                payload.get("data")
                or payload.get("html")
                or payload.get("d")
                or html
            )
        elif isinstance(payload, str):
            html = payload
    except ValueError:
        pass

    soup = BeautifulSoup(html, "html.parser")

    records = []
    current_date = ""

    for row in soup.select("tr"):
        date_cell = row.select_one("td[colspan]")

        if date_cell:
            current_date = normalize_date(
                date_cell.get_text(" ", strip=True)
            )
            continue

        cells = [
            cell.get_text(" ", strip=True)
            for cell in row.select("td")
        ]

        if len(cells) < 7:
            continue

        market = cells[0]

        if not market:
            continue

        records.append({
            "date": current_date,
            "commodity": commodity["name"],
            "market": market,
            "variety": cells[1],
            "unit": cells[2],
            "arrival": cells[3],
            "min_price": cells[4],
            "max_price": cells[5],
            "modal_price": cells[6],
            "district": "",
            "taluka": ""
        })

    return records


def main():
    all_records = []
    failed_commodities = []

    with requests.Session() as session:
        session.headers.update(HEADERS)

        commodities = get_commodities(session)

        for index, commodity in enumerate(commodities, start=1):
            name = commodity["name"]

            print(
                f"[{index}/{len(commodities)}] "
                f"Getting prices for: {name}"
            )

            try:
                records = get_commodity_prices(
                    session,
                    commodity
                )

                all_records.extend(records)

                print("  Records found:", len(records))

            except Exception as error:
                failed_commodities.append({
                    "commodity": name,
                    "error": str(error)
                })

                print("  ERROR:", error)

            time.sleep(1)

    if not all_records:
        raise RuntimeError(
            "No market price records collected. "
            "Check the MSAMB endpoint and GitHub Actions log."
        )

    output = {
        "source": "Maharashtra State Agricultural Marketing Board",
        "source_url": MAIN_URL,
        "updated_at_utc": datetime.utcnow().strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "total_records": len(all_records),
        "failed_commodities": failed_commodities,
        "records": all_records
    }

    Path(OUTPUT_FILE).write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("--------------------------------")
    print("Collection completed.")
    print("Total records:", len(all_records))
    print("Failed commodities:", len(failed_commodities))
    print("Saved file:", OUTPUT_FILE)
    print("--------------------------------")


if __name__ == "__main__":
    main()
