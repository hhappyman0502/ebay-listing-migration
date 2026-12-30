import os
import requests
import xml.etree.ElementTree as ET
import csv

# === ВСТАВЬ СВОИ ДАННЫЕ ===
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")

# === URL для Production ===
URL = "https://api.ebay.com/ws/api.dll"

# === Заголовки Trading API ===
HEADERS = {
    "X-EBAY-API-SITEID": "0",  # 0 = US (если CA, то 2)
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "X-EBAY-API-CALL-NAME": "GetMyeBaySelling",
    "Content-Type": "text/xml"
}

# === XML-запрос ===
BODY = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{TOKEN}</eBayAuthToken>
  </RequesterCredentials>
  <ActiveList>
    <Include>true</Include>
    <Pagination>
      <EntriesPerPage>200</EntriesPerPage>
      <PageNumber>1</PageNumber>
    </Pagination>
  </ActiveList>
</GetMyeBaySellingRequest>
"""

# === Отправляем запрос ===
response = requests.post(URL, headers=HEADERS, data=BODY)
response.raise_for_status()

root = ET.fromstring(response.text)

# === Парсим XML ===
ns = {"e": "urn:ebay:apis:eBLBaseComponents"}
items = root.findall(".//e:Item", ns)

# === Экспортируем в CSV ===
with open("ebay_active_listings.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["ItemID", "Title", "SKU", "Quantity", "Price", "Currency", "ListingStatus"])

    for item in items:
        item_id = item.findtext("e:ItemID", "", ns)
        title = item.findtext("e:Title", "", ns)
        sku = item.findtext("e:SKU", "", ns)
        quantity = item.findtext("e:Quantity", "", ns)
        price = item.findtext("e:StartPrice", "", ns)
        currency = item.find("e:StartPrice", ns).attrib.get("currencyID", "") if item.find("e:StartPrice", ns) is not None else ""
        status = item.findtext("e:ListingDetails/e:ListingStatus", "", ns)

        writer.writerow([item_id, title, sku, quantity, price, currency, status])

print("✅ Exported active listings to ebay_active_listings.csv")
