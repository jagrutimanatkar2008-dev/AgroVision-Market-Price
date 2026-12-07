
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
COORDINATE_CACHE_FILE = Path("market_coordinates.json")

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

REQUEST_TIMEOUT = 45
REQUEST_DELAY = 0.3
GEOCODING_DELAY = 1.1
GEOCODING_CACHE_DAYS = 30

INDIA_TZ = ZoneInfo("Asia/Kolkata")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120 Safari/537.36"
    ),
    "Accept": "text/html, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": PAGE_URL
}

GEOCODING_HEADERS = {
    "User-Agent": (
        "AgroVisionMarketPrice/1.0 "
        "(https://github.com/jagrutimanatkar2008-dev/"
        "AgroVision-Market-Price)"
    )
}


# =========================================================
# MARKET CODE MAPPING
# =========================================================

MARKET_CODE_MAP = {
    "080": ("Amravati", "Anjangaon Surji"),
    "269": ("Wardha", "Ashti"),
    "26901": ("Wardha", "Karanja"),
    "188": ("Latur", "Nilanga"),
    "243": ("Yavatmal", "Babhulgaon"),
    "134": ("Thane", "Bhiwandi"),
    "149": ("Jalgaon", "Bhusawal"),
    "251": ("Chandrapur", "Brahmapuri"),
    "23101": ("Buldhana", "Buldhana"),
    "028": ("Buldhana", "Chikhli"),
    "121": ("Buldhana", "Deulgaon Raja"),
    "286": ("Nashik", "Deola"),
    "298": ("Latur", "Deoni"),
    "023": ("Dhule", "Shindkheda"),
    "15901": ("Pune", "Daund"),
    "15903": ("Pune", "Daund"),
    "15902": ("Pune", "Daund"),
    "293": ("Solapur", "Akkalkot"),
    "109": ("Beed", "Georai"),
    "257": ("Chandrapur", "Gondpipri"),
    "101": ("Sangli", "Walwa"),
    "204": ("Dharashiv", "Kalamb"),
    "263": ("Nagpur", "Kalmeshwar"),
    "053": ("Nashik", "Kalwan"),
    "294": ("Nagpur", "Kamptee"),
    "141": ("Ahilyanagar", "Karjat"),
    "244": ("Raigad", "Karjat"),
    "14102": ("Ahilyanagar", "Karjat"),
    "14101": ("Ahilyanagar", "Karjat"),
    "067": ("Pune", "Khed"),
    "06701": ("Pune", "Khed"),
    "179": ("Beed", "Dharur"),
    "002": ("Kolhapur", "Karvir"),
    "00201": ("Kolhapur", "Karvir"),
    "171": ("Solapur", "Madha"),
    "17101": ("Solapur", "Madha"),
    "015": ("Nashik", "Niphad"),
    "01501": ("Nashik", "Niphad"),
    "01502": ("Nashik", "Niphad"),
    "108": ("Chhatrapati Sambhajinagar", "Gangapur"),
    "069": ("Satara", "Khandala"),
    "024": ("Nashik", "Malegaon"),
    "274": ("Washim", "Malegaon"),
    "02402": ("Nashik", "Malegaon"),
    "068": ("Pune", "Ambegaon"),
    "06801": ("Pune", "Ambegaon"),
    "265": ("Nagpur", "Kuhi"),
    "172": ("Solapur", "Mangalwedha"),
    "219": ("Washim", "Mangrulpir"),
    "21901": ("Washim", "Mangrulpir"),
    "066": ("Nashik", "Nandgaon"),
    "114": ("Parbhani", "Manwath"),
    "050": ("Mumbai", ""),
    "05002": ("Mumbai", ""),
    "05003": ("Mumbai", ""),
    "078": ("Akola", "Murtijapur"),
    "205": ("Dharashiv", "Omerga"),
    "034": ("Nagpur", "Nagpur"),
    "307": ("Nashik", "Baglan"),
    "30701": ("Nashik", "Baglan"),
    "144": ("Nandurbar", "Navapur"),
    "093": ("Ahilyanagar", "Newasa"),
    "09301": ("Ahilyanagar", "Newasa"),
    "240": ("Yavatmal", "Kelapur"),
    "268": ("Nagpur", "Parseoni"),
    "214": ("Parbhani", "Pathri"),
    "09604": ("Nashik", "Niphad"),
    "09602": ("Nashik", "Niphad"),
    "09601": ("Nashik", "Niphad"),
    "096": ("Nashik", "Niphad"),
    "270": ("Wardha", "Deoli"),
    "022": ("Pune", "Haveli"),
    "02201": ("Pune", "Haveli"),
    "02204": ("Pune", "Haveli"),
    "02205": ("Pune", "Haveli"),
    "02202": ("Pune", "Haveli"),
    "290": ("Ahilyanagar", "Rahata"),
    "052": ("Ratnagiri", "Ratnagiri"),
    "115": ("Parbhani", "Selu"),
    "017": ("Sangli", "Miraj"),
    "01702": ("Sangli", "Miraj"),
    "01701": ("Sangli", "Miraj"),
    "070": ("Solapur", "Sangola"),
    "090": ("Nashik", "Baglan"),
    "259": ("Chandrapur", "Savali"),
    "020": ("Nandurbar", "Shahada"),
    "256": ("Chandrapur", "Sindewahi"),
    "271": ("Wardha", "Seloo"),
    "27101": ("Wardha", "Seloo"),
    "041": ("Nashik", "Sinnar"),
    "04102": ("Nashik", "Sinnar"),
    "04107": ("Nashik", "Sinnar"),
    "003": ("Solapur", "Solapur North"),
    "146": ("Nandurbar", "Taloda"),
    "248": ("Gondia", "Tirora"),
    "058": ("Nagpur", "Umred"),
    "208": ("Dharashiv", "Omerga"),
    "302": ("Nashik", "Deola"),
    "097": ("Pune", "Ambegaon"),
    "169": ("Satara", "Khatav"),
    "292": ("Beed", "Wadwani"),
    "170": ("Satara", "Wai"),
    "085": ("Nashik", "Dindori"),
    "126": ("Chandrapur", "Warora"),
    "12603": ("Chandrapur", "Warora"),
    "12601": ("Chandrapur", "Warora"),
    "12602": ("Chandrapur", "Warora"),
    "120": ("Amravati", "Warud"),
    "12001": ("Amravati", "Warud"),
    "165": ("Sangli", "Khanapur"),
    "008": ("Nashik", "Yeola"),
    "00801": ("Nashik", "Yeola"),
    "19001": ("Nanded", "Hadgaon"),
    "01201": ("Amravati", "Amravati"),
    "04601": ("Gadchiroli", "Desaiganj"),
    "00402": ("Pune", "Baramati"),
    "03101": ("Solapur", "Barshi"),
    "03901": ("Chandrapur", "Chandrapur"),
    "03302": ("Pune", "Junnar"),
    "03301": ("Pune", "Junnar"),
    "09101": ("Ahilyanagar", "Kopargaon"),
    "01101": ("Nashik", "Nashik"),
    "136": ("Palghar", "Palghar"),
    "110": ("Beed", "Parli"),
    "04201": ("Ahilyanagar", "Rahuri"),
    "09801": ("Ahilyanagar", "Shevgaon"),
    "07101": ("Chhatrapati Sambhajinagar", "Sillod"),
    "17701": ("Chhatrapati Sambhajinagar", "Vaijapur"),
    "04901": ("Washim", "Washim"),
    "00501": ("Latur", "Latur"),
    "07501": ("Hingoli", ""),
    "24201": ("Yavatmal", "Umarkhed"),
}


# =========================================================
# ALIASES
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
# LOAD LOCATION DATA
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

            mapping.setdefault(
                normalize(taluka_name), []
            ).append(entry)

    print("Districts loaded:", len(districts))
    print("Taluka keys loaded:", len(mapping))

    return mapping


# =========================================================
# MAP MARKET LOCATION
# =========================================================

def map_market_location(
    market_name,
    market_code,
    location_map
):

    code = str(market_code or "").strip()

    mapped = MARKET_CODE_MAP.get(code)

    if mapped:

        district, taluka = mapped

        return {
            "district": str(district).strip(),
            "taluka": str(taluka).strip()
        }

    original = str(market_name or "").strip()

    if not original:
        return {"district": "", "taluka": ""}

    candidates = location_map.get(
        normalize(original), []
    )

    if len(candidates) == 1:
        return candidates[0].copy()

    alias_name = ALIASES.get(original.lower())

    if alias_name:

        candidates = location_map.get(
            normalize(alias_name), []
        )

        if len(candidates) == 1:
            return candidates[0].copy()

    return {"district": "", "taluka": ""}


# =========================================================
# LOAD APMC LIST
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

    valid_markets = []
    seen_codes = set()

    for market in markets:

        if not isinstance(market, dict):
            continue

        name = str(market.get("text", "")).strip()
        code = str(market.get("value", "")).strip()

        if not name or not code or code in seen_codes:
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
# EXTRACT HTML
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
        raise RuntimeError("MSAMB returned invalid HTML.")

    return html


# =========================================================
# DATE VALIDATION
# =========================================================

def is_date_heading(value):

    value = str(value or "").strip()

    return bool(
        re.match(
            r"^\d{1,2}[/-]\d{1,2}[/-]\d{4}$",
            value
        )
    )


def parse_market_date(value):

    value = str(value or "").strip()

    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):

        try:
            return datetime.strptime(value, fmt).date()

        except ValueError:
            pass

    return None


# =========================================================
# FETCH ONE MARKET
# =========================================================

def fetch_market(session, market, location_map):

    market_name = market["text"]
    market_code = str(market["value"])

    response = session.get(
        DATA_URL,
        params={
            "commodityCode": "null",
            "apmcCode": market_code
        },
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        extract_html(response),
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

        if len(values) == 1 and is_date_heading(values[0]):
            current_date = values[0]
            continue

        if len(values) != 7 or not current_date:
            continue

        if not values[0].strip():
            continue

        if normalize(values[0]) in {
            "commodity",
            "crop",
            "commodityname"
        }:
            continue

        if not values[6].strip():
            continue

        records.append({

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

        })

    return records


# =========================================================
# RECORD KEY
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
# LOAD OLD RECORDS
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
            item.copy()
            for item in records
            if isinstance(item, dict)
        ]

        print("Previous records:", len(valid_records))

        return valid_records

    except Exception as error:

        raise RuntimeError(
            "Previous market_prices.json could not be read. "
            "Existing file was not changed. " + str(error)
        )


# =========================================================
# MERGE RECORDS
# =========================================================

def merge_records(old_records, new_records):

    merged = []
    seen = set()

    for record in old_records + new_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if not key.strip("|") or key in seen:
            continue

        merged.append(record.copy())
        seen.add(key)

    added = sum(
        1 for record in new_records
        if record_key(record) in seen
    )

    old_keys = {
        record_key(record)
        for record in old_records
        if isinstance(record, dict)
    }

    added = len(seen - old_keys)

    print("Distinct new rows added:", added)

    return merged, added


# =========================================================
# UPDATE RECORD LOCATIONS
# =========================================================

def update_record_locations(records, location_map):

    for record in records:

        location = map_market_location(
            record.get("market", ""),
            record.get("market_code", ""),
            location_map
        )

        if location.get("district"):
            record["district"] = location["district"]
            record["taluka"] = location.get("taluka", "")

    return records


# =========================================================
# PRICE DATE SUMMARY
# =========================================================

def get_price_date_summary(records):

    india_today = datetime.now(INDIA_TZ).date()

    dated_records = []

    for record in records:

        parsed = parse_market_date(
            record.get("date", "")
        )

        if parsed:
            dated_records.append(parsed)

    latest_date = max(dated_records, default=None)

    today_records = [
        record
        for record in records
        if parse_market_date(
            record.get("date", "")
        ) == india_today
    ]

    today_markets = {
        str(record.get("market_code", "")).strip()
        for record in today_records
        if record.get("market_code")
    }

    return {

        "india_date": india_today.strftime("%d/%m/%Y"),

        "latest_price_date": (
            latest_date.strftime("%d/%m/%Y")
            if latest_date else ""
        ),

        "today_records_count": len(today_records),

        "today_markets_count": len(today_markets)

    }


# =========================================================
# LOAD COORDINATE CACHE
# =========================================================

def load_coordinate_cache():

    if not COORDINATE_CACHE_FILE.exists():

        print("Creating market_coordinates.json")

        save_coordinate_cache({})

        return {}

    try:

        data = json.loads(
            COORDINATE_CACHE_FILE.read_text(
                encoding="utf-8"
            )
        )

        if isinstance(data, dict):
            return data

        return {}

    except Exception as error:

        print("Coordinate cache read error:", error)

        return {}


# =========================================================
# SAVE COORDINATE CACHE
# =========================================================

def save_coordinate_cache(cache):

    temp_file = Path(
        str(COORDINATE_CACHE_FILE) + ".tmp"
    )

    temp_file.write_text(
        json.dumps(
            cache,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    temp_file.replace(COORDINATE_CACHE_FILE)


# =========================================================
# GEOCODE MARKET
# =========================================================

def get_market_coordinates(
    session,
    market_name,
    district,
    taluka,
    cache
):

    cache_key = (
        str(market_name).strip()
        + "|"
        + str(district).strip()
        + "|"
        + str(taluka).strip()
    )

    now = datetime.now(timezone.utc)

    cached = cache.get(cache_key)

    if isinstance(cached, dict):

        try:

            checked_at = datetime.fromisoformat(
                cached.get("checked_at", "").replace(
                    "Z", "+00:00"
                )
            )

            age_days = (
                now - checked_at
            ).total_seconds() / 86400

            latitude = cached.get("latitude")
            longitude = cached.get("longitude")

            if (
                age_days < GEOCODING_CACHE_DAYS
                and latitude is not None
                and longitude is not None
            ):

                return {
                    "latitude": float(latitude),
                    "longitude": float(longitude),
                    "location_source": cached.get(
                        "location_source",
                        "OpenStreetMap Nominatim"
                    ),
                    "display_name": cached.get(
                        "display_name", ""
                    )
                }

        except Exception:
            pass

    search_parts = [
        market_name,
        taluka,
        district,
        "Maharashtra",
        "India"
    ]

    search_query = ", ".join(
        str(part).strip()
        for part in search_parts
        if str(part or "").strip()
    )

    try:

        response = session.get(
            NOMINATIM_URL,
            params={
                "q": search_query,
                "format": "jsonv2",
                "limit": 1,
                "countrycodes": "in",
                "addressdetails": 1
            },
            headers=GEOCODING_HEADERS,
            timeout=25
        )

        response.raise_for_status()

        results = response.json()

        if not results:

            print("Coordinates not found:", market_name)

            # Do not cache unsuccessful searches.
            return {
                "latitude": None,
                "longitude": None,
                "location_source": "Not found",
                "display_name": ""
            }

        item = results[0]

        latitude = float(item["lat"])
        longitude = float(item["lon"])

        coordinates = {

            "latitude": latitude,
            "longitude": longitude,

            "location_source": "OpenStreetMap Nominatim",

            "display_name": str(
                item.get("display_name", "")
            )

        }

        cache[cache_key] = {
            **coordinates,
            "checked_at": now.isoformat()
        }

        save_coordinate_cache(cache)

        print(
            "Coordinates saved:",
            market_name,
            latitude,
            longitude
        )

        time.sleep(GEOCODING_DELAY)

        return coordinates

    except Exception as error:

        print(
            "COORDINATE ERROR:",
            market_name,
            str(error)
        )

        return {
            "latitude": None,
            "longitude": None,
            "location_source": "Not found",
            "display_name": ""
        }


# =========================================================
# BUILD MARKET MASTER LIST
# =========================================================

def build_market_master(
    session,
    markets,
    records,
    location_map,
    india_today
):

    print()
    print("BUILDING APMC MARKET MASTER LIST...")

    coordinate_cache = load_coordinate_cache()

    market_master = []

    for index, market in enumerate(markets, start=1):

        market_name = str(market["text"]).strip()
        market_code = str(market["value"]).strip()

        location = map_market_location(
            market_name,
            market_code,
            location_map
        )

        market_records = [
            record
            for record in records
            if str(
                record.get("market_code", "")
            ).strip() == market_code
        ]

        today_records = [
            record
            for record in market_records
            if parse_market_date(
                record.get("date", "")
            ) == india_today
        ]

        latest_market_date = max(
            (
                parsed
                for parsed in (
                    parse_market_date(
                        record.get("date", "")
                    )
                    for record in market_records
                )
                if parsed is not None
            ),
            default=None
        )

        print(
            f"[{index}/{len(markets)}] "
            f"Coordinates: {market_name} ({market_code})"
        )

        coordinates = get_market_coordinates(
            session,
            market_name,
            location.get("district", ""),
            location.get("taluka", ""),
            coordinate_cache
        )

        market_master.append({

            "market": market_name,
            "market_code": market_code,

            "district": location.get("district", ""),
            "taluka": location.get("taluka", ""),

            "latitude": coordinates["latitude"],
            "longitude": coordinates["longitude"],

            "location_source": coordinates["location_source"],

            "location_display_name": coordinates.get(
                "display_name", ""
            ),

            "has_prices": len(today_records) > 0,

            "today_records_count": len(today_records),

            "total_records_count": len(market_records),

            "latest_price_date": (
                latest_market_date.strftime("%d/%m/%Y")
                if latest_market_date else ""
            )

        })

    save_coordinate_cache(coordinate_cache)

    with_prices = sum(
        1 for item in market_master
        if item["has_prices"]
    )

    without_prices = sum(
        1 for item in market_master
        if not item["has_prices"]
    )

    without_coordinates = sum(
        1 for item in market_master
        if item["latitude"] is None
        or item["longitude"] is None
    )

    unmapped = sum(
        1 for item in market_master
        if not item["district"]
        or not item["taluka"]
    )

    print()
    print("MARKET MASTER SUMMARY")
    print("Total markets:", len(market_master))
    print("Markets with today's prices:", with_prices)
    print("Markets without today's prices:", without_prices)
    print("Markets without coordinates:", without_coordinates)
    print("Incomplete district/taluka:", unmapped)

    return market_master


# =========================================================
# UNMAPPED MARKETS
# =========================================================

def get_unmapped_markets_from_master(markets):

    result = []

    for market in markets:

        if (
            not market.get("district")
            or not market.get("taluka")
        ):

            result.append({

                "market": market.get("market", ""),
                "code": market.get("market_code", ""),
                "district": market.get("district", ""),
                "taluka": market.get("taluka", "")

            })

    return result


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

    check_data = json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    if not isinstance(check_data.get("records"), list):
        raise RuntimeError("Records verification failed.")

    if not isinstance(check_data.get("markets"), list):
        raise RuntimeError("Markets verification failed.")

    if len(check_data["records"]) != output["total_records"]:
        raise RuntimeError("Record count verification failed.")

    if len(check_data["markets"]) != output["total_markets"]:
        raise RuntimeError("Market count verification failed.")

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
                f"Fetching {market['text']} "
                f"({market['value']})"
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

        if len(all_records) < len(old_records):

            raise RuntimeError(
                "Safety check failed. Previous JSON was not changed."
            )

        all_records.sort(
            key=lambda record: (
                parse_market_date(
                    record.get("date", "")
                ) or datetime.min.date()
            ),
            reverse=True
        )

        price_date_summary = get_price_date_summary(
            new_records
        )

        india_today = datetime.now(INDIA_TZ).date()

        market_master = build_market_master(
            session,
            markets,
            all_records,
            location_map,
            india_today
        )

    # Session closed.

    unmapped = get_unmapped_markets_from_master(
        market_master
    )

    markets_with_prices = sum(
        1 for market in market_master
        if market["has_prices"]
    )

    markets_without_prices = sum(
        1 for market in market_master
        if not market["has_prices"]
    )

    markets_without_coordinates = sum(
        1 for market in market_master
        if market["latitude"] is None
        or market["longitude"] is None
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

        "india_date": price_date_summary["india_date"],

        "latest_price_date": (
            price_date_summary["latest_price_date"]
        ),

        "today_records_count": (
            price_date_summary["today_records_count"]
        ),

        "today_markets_count": (
            price_date_summary["today_markets_count"]
        ),

        "total_records": len(all_records),

        "new_records": len(new_records),

        "new_distinct_records_added": added_count,

        "previous_records": len(old_records),

        "total_markets": len(market_master),

        "successful_markets": successful_markets,

        "markets_with_prices": markets_with_prices,

        "markets_without_prices": markets_without_prices,

        "markets_without_coordinates": (
            markets_without_coordinates
        ),

        "failed_markets_count": len(failed_markets),

        "unmapped_markets_count": len(unmapped),

        "failed_markets": failed_markets,

        "unmapped_markets": unmapped,

        "markets": market_master,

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
    print("New distinct rows:", added_count)

    print("India date:", price_date_summary["india_date"])

    print(
        "Latest price date:",
        price_date_summary["latest_price_date"]
    )

    print(
        "Today's price records:",
        price_date_summary["today_records_count"]
    )

    print("Markets with today's prices:", markets_with_prices)
    print("Markets without today's prices:", markets_without_prices)

    print(
        "Markets without coordinates:",
        markets_without_coordinates
    )

    print("Total saved records:", len(all_records))
    print("Unmapped markets:", len(unmapped))

    print("Output:", OUTPUT_FILE)
    print("Coordinate cache:", COORDINATE_CACHE_FILE)
    print("Backup:", BACKUP_FILE)

    print("====================================")


if __name__ == "__main__":

    try:
        main()

    except Exception as error:

        print()
        print("COLLECTOR STOPPED:")
        print(str(error))
