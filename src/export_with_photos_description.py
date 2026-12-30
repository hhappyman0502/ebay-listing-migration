import os
import requests
import xml.etree.ElementTree as ET
import csv

# ========== ВСТАВЬ СВОИ ДАННЫЕ ==========
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")
# =======================================

# URL для Production
URL = "https://api.ebay.com/ws/api.dll"

# Общие заголовки для Trading API
BASE_HEADERS = {
    "X-EBAY-API-SITEID": "2",          # 0 = US, 2 = Canada
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

NS = {"e": "urn:ebay:apis:eBLBaseComponents"}


def call_trading(call_name: str, body: str) -> ET.Element:
    headers = BASE_HEADERS.copy()
    headers["X-EBAY-API-CALL-NAME"] = call_name

    resp = requests.post(URL, data=body.encode("utf-8"), headers=headers, timeout=60)
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    ack = root.findtext(".//e:Ack", namespaces=NS)
    if ack not in ("Success", "Warning"):
        raise RuntimeError(f"{call_name} failed: {ack} | {resp.text[:500]}")
    return root


def get_all_active_ids():
    """Собираем все ItemID из активных листингов (GetMyeBaySelling + пагинация)."""
    item_ids = []
    page = 1

    while True:
        body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{TOKEN}</eBayAuthToken>
  </RequesterCredentials>
  <ActiveList>
    <Pagination>
      <EntriesPerPage>200</EntriesPerPage>
      <PageNumber>{page}</PageNumber>
    </Pagination>
  </ActiveList>
</GetMyeBaySellingRequest>"""

        root = call_trading("GetMyeBaySelling", body)
        items = root.findall(".//e:ActiveList/e:ItemArray/e:Item", NS)

        if not items:
            break

        for it in items:
            item_id = it.findtext("e:ItemID", namespaces=NS)
            if item_id:
                item_ids.append(item_id)

        total_pages = root.findtext(".//e:ActiveList/e:PaginationResult/e:TotalNumberOfPages", NS)
        total_pages = int(total_pages or "1")

        if page >= total_pages:
            break
        page += 1

    return item_ids


def get_item_details(item_id: str) -> dict:
    """Получаем детальную инфу по одному листингу (включая description и все фото)."""
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials>
    <eBayAuthToken>{TOKEN}</eBayAuthToken>
  </RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
  <IncludeItemSpecifics>true</IncludeItemSpecifics>
</GetItemRequest>"""

    root = call_trading("GetItem", body)
    item = root.find(".//e:Item", NS)

    if item is None:
        return {"ItemID": item_id}

    def tx(path):
        return (item.findtext(path, namespaces=NS) or "").strip()

    # Базовые поля
    data = {
        "ItemID": item_id,
        "SKU": tx("e:SKU"),
        "Title": tx("e:Title"),
        "Price": tx("e:SellingStatus/e:CurrentPrice"),
        "Quantity": tx("e:Quantity"),
        "PrimaryCategoryID": tx("e:PrimaryCategory/e:CategoryID"),
        "ConditionID": tx("e:ConditionID"),
        "ConditionName": tx("e:ConditionDisplayName"),
        "Description": tx("e:Description"),
    }

    # Все фотографии
    pics = item.findall(".//e:PictureDetails/e:PictureURL", NS)
    pic_urls = [p.text.strip() for p in pics if p is not None and p.text]

    # Пишем по колонкам PhotoURL1..PhotoURL10
    max_photos = 10
    for i in range(max_photos):
        col_name = f"PhotoURL{i+1}"
        data[col_name] = pic_urls[i] if i < len(pic_urls) else ""

    return data


def main():
    print("Собираю все активные ItemID ...")
    item_ids = get_all_active_ids()
    print(f"Найдено активных листингов: {len(item_ids)}")

    out_file = "ebay_inventory_with_photos.csv"

    # Заголовки CSV
    base_fields = [
        "ItemID", "SKU", "Title", "Price", "Quantity",
        "PrimaryCategoryID", "ConditionID", "ConditionName",
        "Description"
    ]
    photo_fields = [f"PhotoURL{i}" for i in range(1, 11)]
    fieldnames = base_fields + photo_fields

    with open(out_file, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for idx, item_id in enumerate(item_ids, start=1):
            print(f"[{idx}/{len(item_ids)}] GetItem {item_id} ...")
            try:
                data = get_item_details(item_id)
                writer.writerow(data)
            except Exception as e:
                print(f"Ошибка на {item_id}: {e}")

    print(f"\nГотово. Экспортировано в {out_file}")


if __name__ == "__main__":
    main()
