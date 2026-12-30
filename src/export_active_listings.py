import os
import requests
import xml.etree.ElementTree as ET
import csv
import time

# ==== ВСТАВЬ СВОИ ДАННЫЕ ====
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")   # из User Tokens (Prod)

# US=0, Canada=2 (если основной инвентарь на .com — оставь 0)
SITE_ID = "0"

URL = "https://api.ebay.com/ws/api.dll"
HEADERS_BASE = {
    "X-EBAY-API-SITEID": SITE_ID,
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

NS = {"e": "urn:ebay:apis:eBLBaseComponents"}

def call_trading(call_name: str, body_xml: str):
    headers = dict(HEADERS_BASE)
    headers["X-EBAY-API-CALL-NAME"] = call_name
    resp = requests.post(URL, headers=headers, data=body_xml, timeout=60)
    resp.raise_for_status()
    root = ET.fromstring(resp.text)
    ack = root.findtext("e:Ack", "", NS)
    if ack not in ("Success", "Warning"):
        # выведем текст ошибки eBay, если есть
        err = root.findtext(".//e:LongMessage", "", NS)
        raise RuntimeError(f"{call_name} failed: {ack} {err}")
    return root

def get_all_active_item_ids():
    """Пагинация по всем активным листингам."""
    item_ids = []
    page = 1
    while True:
        body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ActiveList>
    <Include>true</Include>
    <Pagination>
      <EntriesPerPage>200</EntriesPerPage>
      <PageNumber>{page}</PageNumber>
    </Pagination>
  </ActiveList>
</GetMyeBaySellingRequest>"""
        root = call_trading("GetMyeBaySelling", body)
        items = root.findall(".//e:ActiveList//e:Item", NS)
        if not items:
            break
        for it in items:
            item_id = it.findtext("e:ItemID", "", NS)
            if item_id:
                item_ids.append(item_id)
        # проверим есть ли ещё страницы
        total_pages = root.findtext(".//e:ActiveList//e:PaginationResult//e:TotalNumberOfPages", "1", NS)
        if page >= int(total_pages):
            break
        page += 1
        time.sleep(0.2)  # маленькая пауза, чтобы не спамить API
    return item_ids

def get_item_details(item_id: str):
    """Подробности по конкретному лоту (фото, политики, габариты/вес, цена и т.п.)."""
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
  <IncludeItemSpecifics>true</IncludeItemSpecifics>
</GetItemRequest>"""
    root = call_trading("GetItem", body)

    def tx(path):
        return root.findtext(path, "", NS)

    # Базовые поля
    title    = tx(".//e:Item/e:Title")
    sku      = tx(".//e:Item/e:SKU")
    qty      = tx(".//e:Item/e:Quantity")
    price_el = root.find(".//e:Item/e:SellingStatus/e:CurrentPrice", NS) or root.find(".//e:Item/e:StartPrice", NS)
    price    = price_el.text if price_el is not None else ""
    currency = price_el.attrib.get("currencyID", "") if price_el is not None else ""
    status   = tx(".//e:Item/e:ListingDetails/e:ListingStatus")

    # Фото: берём первый URL (или все через ; )
    pic_urls = [el.text for el in root.findall(".//e:Item/e:PictureDetails/e:PictureURL", NS)]
    photo    = pic_urls[0] if pic_urls else ""

    # Business Policies (ID-шники)
    ship_policy_id   = tx(".//e:Item/e:SellerProfiles/e:SellerShippingProfile/e:ShippingProfileID")
    pay_policy_id    = tx(".//e:Item/e:SellerProfiles/e:SellerPaymentProfile/e:PaymentProfileID")
    return_policy_id = tx(".//e:Item/e:SellerProfiles/e:SellerReturnProfile/e:ReturnProfileID")

    # Габариты/вес (если заданы на уровне лота)
    # В Trading API это ShippingPackageDetails
    length = tx(".//e:Item/e:ShippingPackageDetails/e:PackageDepth")   # в дюймах, если задано
    width  = tx(".//e:Item/e:ShippingPackageDetails/e:PackageWidth")
    height = tx(".//e:Item/e:ShippingPackageDetails/e:PackageLength")  # да, у них иногда названия путаются
    w_major = tx(".//e:Item/e:ShippingPackageDetails/e:WeightMajor")   # фунты
    w_minor = tx(".//e:Item/e:ShippingPackageDetails/e:WeightMinor")   # унции

    return {
        "ItemID": item_id,
        "Title": title, "SKU": sku, "Quantity": qty,
        "Price": price, "Currency": currency, "Status": status,
        "PhotoURL": photo,
        "ShippingPolicyID": ship_policy_id,
        "PaymentPolicyID":  pay_policy_id,
        "ReturnPolicyID":   return_policy_id,
        "Length_in": length, "Width_in": width, "Height_in": height,
        "Weight_lb": w_major, "Weight_oz": w_minor,
    }

def main():
    print("→ Собираю все активные ItemID ...")
    item_ids = get_all_active_item_ids()
    print(f"Найдено активных листингов: {len(item_ids)}")

    with open("ebay_active_full.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow([
            "ItemID","SKU","Title","Quantity","Price","Currency","Status",
            "ShippingPolicyID","PaymentPolicyID","ReturnPolicyID",
            "Length_in","Width_in","Height_in","Weight_lb","Weight_oz",
            "PhotoURL"
        ])

        for i, item_id in enumerate(item_ids, 1):
            try:
                d = get_item_details(item_id)
                wr.writerow([
                    d["ItemID"], d["SKU"], d["Title"], d["Quantity"], d["Price"], d["Currency"], d["Status"],
                    d["ShippingPolicyID"], d["PaymentPolicyID"], d["ReturnPolicyID"],
                    d["Length_in"], d["Width_in"], d["Height_in"], d["Weight_lb"], d["Weight_oz"],
                    d["PhotoURL"]
                ])
            except Exception as e:
                # Чтобы не падать на одном сбое — пишем пустую строку с ошибкой в конце
                wr.writerow([item_id, "", f"ERROR: {e}"])
            if i % 25 == 0:
                time.sleep(0.3)  # плавное обращение к API

    print("✅ Готово: ebay_active_full.csv")

if __name__ == "__main__":
    main()
