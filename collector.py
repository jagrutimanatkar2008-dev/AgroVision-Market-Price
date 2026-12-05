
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

DEBUG_DIR = Path("debug_responses")

# या बाजारांचे HTML नेहमी debug साठी save होईल.
DEBUG_MARKET_CODES = {
    "036", "006", "193", "195", "07501"
}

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


# =========================================================
# NORMALIZE NAME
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

    print("Districts loaded:", len(districts))
    print("Unique taluka-name keys:", len(mapping))

    return mapping


# =========================================================
# MAP MARKET TO DISTRICT AND TALUKA
# =========================================================

def map_market_location(market_name, market_code, location_map):

    code = str(market_code or "").strip()
    mapped = MARKET_CODE_MAP.get(code)

    if mapped:

        district, taluka = mapped

        if taluka:

            candidates = location_map.get(
                normalize(taluka), []
            )

            for candidate in candidates:

                if normalize(candidate["district"]) == normalize(district):
                    return candidate.copy()

            return {
                "district": district,
                "taluka": taluka
            }

        return {
            "district": district,
            "taluka": ""
        }

    original = str(market_name or "").strip()

    if not original:
        return {
            "district": "",
            "taluka": ""
        }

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
        raise RuntimeError(
            "MSAMB returned invalid HTML data."
        )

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
# SAVE DEBUG RESPONSE
# =========================================================

def save_debug_response(
    market_name,
    market_code,
    response,
    html,
    row_debug,
    parsed_count
):

    DEBUG_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    safe_name = re.sub(
        r"[^A-Za-z0-9_-]+",
        "_",
        market_name
    ).strip("_")

    base_name = f"{safe_name}_{market_code}"

    html_file = DEBUG_DIR / f"{base_name}.html"
    json_file = DEBUG_DIR / f"{base_name}_rows.json"

    html_file.write_text(
        html,
        encoding="utf-8"
    )

    report = {
        "market": market_name,
        "market_code": market_code,
        "http_status": response.status_code,
        "content_type": response.headers.get("Content-Type", ""),
        "response_length": len(html),
        "parsed_records": parsed_count,
        "table_rows": row_debug,
        "html_file": str(html_file)
    }

    json_file.write_text(
        json.dumps(
            report,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("DEBUG HTML saved:", html_file)
    print("DEBUG row report saved:", json_file)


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

    soup = BeautifulSoup(html, "html.parser")

    location = map_market_location(
        market_name,
        market_code,
        location_map
    )

    records = []
    current_date = ""
    row_debug = []

    for row_number, row in enumerate(
        soup.find_all("tr"),
        start=1
    ):

        cells = row.find_all(["td", "th"])

        if not cells:
            continue

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Debug मध्ये प्रत्येक row चा नमुना नोंदवणे
        if len(row_debug) < 100:

            row_debug.append({
                "row_number": row_number,
                "column_count": len(values),
                "values": values
            })

        if len(values) == 1 and is_date_heading(values[0]):
            current_date = values[0]
            continue

        # सध्याच्या parser प्रमाणे 7 columns आवश्यक
        if len(values) != 7 or not current_date:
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

    # निवडक बाजार किंवा भाव न मिळालेले बाजार debug मध्ये save करा
    if market_code in DEBUG_MARKET_CODES or not records:

        save_debug_response(
            market_name,
            market_code,
            response,
            html,
            row_debug,
            len(records)
        )

    return records


# =========================================================
# RECORD FINGERPRINT
# =========================================================

def record_key(record):

    fields = [
        "market_code",
        "date",
        "commodity",
        "variety",
        "unit"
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
            "Existing file was not changed. " + str(error)
        )


# =========================================================
# MERGE RECORDS WITHOUT LOSING OLD DATA
# =========================================================

def merge_records(old_records, new_records):

    merged = [
        record.copy()
        for record in old_records
    ]

    index_map = {}

    for index, record in enumerate(merged):

        key = record_key(record)

        if key.strip("|"):
            index_map[key] = index

    added = 0
    updated = 0

    for record in new_records:

        if not isinstance(record, dict):
            continue

        key = record_key(record)

        if not key.strip("|"):
            continue

        if key in index_map:

            old_index = index_map[key]
            old_record = merged[old_index]

            for field, value in record.items():

                if value is not None and str(value).strip():
                    old_record[field] = value

            updated += 1

        else:

            index_map[key] = len(merged)
            merged.append(record.copy())
            added += 1

    print("New distinct rows added:", added)
    print("Existing rows updated:", updated)

    return merged, added


# =========================================================
# UPDATE LOCATIONS FOR ALL OLD AND NEW RECORDS
# =========================================================

def update_record_locations(records, location_map):

    for record in records:

        location = map_market_location(
            record.get("market", ""),
            record.get("market_code", ""),
            location_map
        )

        new_district = str(
            location.get("district", "")
        ).strip()

        new_taluka = str(
            location.get("taluka", "")
        ).strip()

        if new_district:
            record["district"] = new_district

        if new_taluka:
            record["taluka"] = new_taluka

    return records


# =========================================================
# GET UNMAPPED MARKETS
# =========================================================

def get_unmapped_markets(records):

    unmapped = {}

    for record in records:

        district = str(
            record.get("district", "")
        ).strip()

        taluka = str(
            record.get("taluka", "")
        ).strip()

        is_mumbai = normalize(district) == "mumbai"

        if not district or (not taluka and not is_mumbai):

            key = (
                record.get("market", ""),
                str(record.get("market_code", ""))
            )

            unmapped[key] = {
                "market": key[0],
                "code": key[1],
                "district": district,
                "taluka": taluka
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

    check_data = json.loads(
        temp_file.read_text(encoding="utf-8")
    )

    if not isinstance(check_data.get("records"), list):
        raise RuntimeError(
            "Temporary JSON verification failed."
        )

    if len(check_data["records"]) != output["total_records"]:
        raise RuntimeError(
            "Record count verification failed."
        )

    if OUTPUT_FILE.exists():

        BACKUP_FILE.write_text(
            OUTPUT_FILE.read_text(encoding="utf-8"),
            encoding="utf-8"
        )

    temp_file.replace(OUTPUT_FILE)


# =========================================================
# MARKET DATE HELPERS
# =========================================================

def parse_market_date(value):

    value = str(value or "").strip()

    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):

        try:
            return datetime.strptime(
                value,
                fmt
            ).date()

        except ValueError:
            pass

    return None


def get_price_date_summary(records):

    india_today = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).date()

    dated_records = []

    for record in records:

        parsed = parse_market_date(
            record.get("date", "")
        )

        if parsed:
            dated_records.append(
                (parsed, record)
            )

    latest_date = max(
        (item[0] for item in dated_records),
        default=None
    )

    today_records = [
        record
        for parsed, record in dated_records
        if parsed == india_today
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

        for index, market in enumerate(
            markets,
            start=1
        ):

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

                print(
                    "Prices found:",
                    len(records)
                )

            except Exception as error:

                failed_markets.append({
                    "market": market["text"],
                    "code": market["value"],
                    "error": str(error)
                })

                print(
                    "FAILED:",
                    market["text"],
                    error
                )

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
            "Safety check failed. "
            "Previous JSON was not changed."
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

    india_today = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).date()

    today_market_codes = {
        str(record.get("market_code", "")).strip()
        for record in new_records
        if record.get("market_code")
        and parse_market_date(record.get("date", ""))
        == india_today
    }

    markets_without_today_prices = [
        {
            "market": market["text"],
            "code": market["value"]
        }
        for market in markets
        if str(market["value"]) not in today_market_codes
    ]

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

        "total_markets": len(markets),

        "successful_markets": successful_markets,

        "failed_markets_count": len(failed_markets),

        "unmapped_markets_count": len(unmapped),

        "markets_without_today_prices_count": len(
            markets_without_today_prices
        ),

        "failed_markets": failed_markets,

        "unmapped_markets": unmapped,

        "markets_without_today_prices": (
            markets_without_today_prices
        ),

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
    print("India date:", price_date_summary["india_date"])

    print(
        "Latest price date received:",
        price_date_summary["latest_price_date"]
    )

    print(
        "Today's price records:",
        price_date_summary["today_records_count"]
    )

    print(
        "Markets with today's prices:",
        price_date_summary["today_markets_count"]
    )

    print(
        "Markets without today's prices:",
        len(markets_without_today_prices)
    )

    print("Unmapped markets:", len(unmapped))
    print("Total saved records:", len(all_records))
    print("Backup:", BACKUP_FILE)
    print("Debug folder:", DEBUG_DIR)
    print("====================================")


if __name__ == "__main__":

    try:
        main()

    except Exception as error:

        print()
        print("COLLECTOR STOPPED:")
        print(str(error))

        raise
