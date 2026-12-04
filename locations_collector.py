
import requests
import json

BASE_URL = "http://115.124.105.220/API"

# Official Maharashtra district names mapped by LGD district code
OFFICIAL_DISTRICTS = {
    "466": "Ahilyanagar",
    "467": "Akola",
    "468": "Amravati",
    "469": "Chhatrapati Sambhajinagar",
    "470": "Beed",
    "471": "Bhandara",
    "472": "Buldhana",
    "473": "Chandrapur",
    "474": "Dhule",
    "475": "Gadchiroli",
    "476": "Gondia",
    "477": "Hingoli",
    "478": "Jalgaon",
    "479": "Jalna",
    "480": "Kolhapur",
    "481": "Latur",
    "482": "Mumbai",
    "483": "Mumbai Suburban",
    "484": "Nagpur",
    "485": "Nanded",
    "486": "Nandurbar",
    "487": "Nashik",
    "488": "Dharashiv",
    "489": "Parbhani",
    "490": "Pune",
    "491": "Raigad",
    "492": "Ratnagiri",
    "493": "Sangli",
    "494": "Satara",
    "495": "Sindhudurg",
    "496": "Solapur",
    "497": "Thane",
    "498": "Wardha",
    "499": "Washim",
    "500": "Yavatmal",
    "665": "Palghar"
}

def fetch_data(endpoint):
    url = f"{BASE_URL}/{endpoint}"

    response = requests.post(url, timeout=60)
    response.raise_for_status()

    data = response.json()

    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value
        return [data]

    if isinstance(data, list):
        return data

    raise ValueError(f"Unexpected response from {endpoint}")


def get_value(record, *names):
    normalized = {
        str(key).lower().replace("_", "").strip():
        value
        for key, value in record.items()
    }

    for name in names:
        value = normalized.get(
            name.lower().replace("_", "").strip()
        )

        if value is not None and str(value).strip():
            return str(value).strip()

    return ""


def main():
    print("Downloading official districts...")

    districts = fetch_data("GetAllDistricts")

    print("Downloading official talukas...")

    talukas = fetch_data("GetAllTalukas")

    district_map = {}

    for d in districts:
        code = get_value(d, "districtcode")

        if not code:
            continue

        english = get_value(
            d,
            "districtenglish",
            "districtnameenglish",
            "district_english"
        )

        if not english:
            english = OFFICIAL_DISTRICTS.get(code, "")

        marathi = get_value(
            d,
            "districtlocalname",
            "districtnamelocal"
        )

        district_map[code] = {
            "district_code": code,
            "district_english": english,
            "district_marathi": marathi,
            "talukas": []
        }

    for t in talukas:
        district_code = get_value(t, "districtcode")

        if district_code not in district_map:
            continue

        district_map[district_code]["talukas"].append({
            "taluka_code": get_value(t, "subdistrictcode"),
            "taluka_english": get_value(
                t, "subdistrictnameenglish"
            ),
            "taluka_marathi": get_value(
                t, "subdistrictlocalname"
            )
        })

    result = {
        "state": "Maharashtra",
        "district_count": len(district_map),
        "taluka_count": sum(
            len(d["talukas"])
            for d in district_map.values()
        ),
        "districts": list(district_map.values())
    }

    if result["district_count"] != 36:
        raise ValueError(
            f"Expected 36 districts, got {result['district_count']}"
        )

    if result["taluka_count"] != 358:
        raise ValueError(
            f"Expected 358 talukas, got {result['taluka_count']}"
        )

    missing = [
        d["district_code"]
        for d in result["districts"]
        if not d["district_english"] or not d["district_marathi"]
    ]

    if missing:
        raise ValueError(
            f"District names missing for codes: {missing}"
        )

    with open(
        "maharashtra_locations.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            result,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("SUCCESS")
    print("Districts:", result["district_count"])
    print("Talukas:", result["taluka_count"])
    print("All district names verified.")
    print("File created: maharashtra_locations.json")


if __name__ == "__main__":
    main()
