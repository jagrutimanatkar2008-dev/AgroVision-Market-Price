
import requests
import json
from pathlib import Path

BASE_URL = "https://mahavillages.mahabhumi.gov.in"

def get_json(url):
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    return response.json()

# आधी अधिकृत पोर्टलची API रचना तपासणे आवश्यक आहे.
# चुकीचा किंवा अप्रमाणित endpoint वापरून यादी तयार करू नका.
print("Maharashtra official location data collector")
print("Official portal:", BASE_URL)
print("Next: verify the portal's published LGD API endpoints.")
