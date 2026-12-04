
import requests
import json

BASE_URL = "http://115.124.105.220/API"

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


def main():
    print("Downloading Maharashtra districts...")

    districts = fetch_data("GetAllDistricts")

    print("Downloading Maharashtra talukas...")

    talukas = fetch_data("GetAllTalukas")

    district_map = {}

    for d in districts:
        code = str(d.get("districtcode", "")).strip()

        if not code:
            continue

        district_map[code] = {
            "district_code": code,
            "district_english": d.get("districtenglish", ""),
            "district_marathi": d.get("districtlocalname", ""),
            "talukas": []
        }

    for t in talukas:
        district_code = str(t.get("districtcode", "")).strip()

        if district_code not in district_map:
            continue

        district_map[district_code]["talukas"].append({
            "taluka_code": str(t.get("subdistrictcode", "")),
            "taluka_english": t.get("subdistrictnameenglish", ""),
            "taluka_marathi": t.get("subdistrictlocalname", "")
        })

    result = {
        "state": "Maharashtra",
        "district_count": len(district_map),
        "taluka_count": sum(
            len(d["talukas"]) for d in district_map.values()
        ),
        "districts": list(district_map.values())
    }

    with open(
        "maharashtra_locations.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(result, file, ensure_ascii=False, indent=2)

    print("SUCCESS")
    print("Districts:", result["district_count"])
    print("Talukas:", result["taluka_count"])
    print("File created: maharashtra_locations.json")


if __name__ == "__main__":
    main()
