import os
import requests, xml.etree.ElementTree as ET, csv, time

# === Твои ключи PROD ===
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")

SITE_ID = "0"  # US=0 (если активы на .com). Оставляем 0: мы только читаем.
URL = "https://api.ebay.com/ws/api.dll"
NS  = {"e":"urn:ebay:apis:eBLBaseComponents"}

HEADERS_BASE = {
    "X-EBAY-API-SITEID": SITE_ID,
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

def call_trading(call, body):
    h = dict(HEADERS_BASE); h["X-EBAY-API-CALL-NAME"] = call
    r = requests.post(URL, headers=h, data=body, timeout=90); r.raise_for_status()
    root = ET.fromstring(r.text)
    ack = root.findtext("e:Ack","",NS)
    if ack not in ("Success","Warning"):
        msg = root.findtext(".//e:LongMessage","",NS)
        raise RuntimeError(f"{call} failed: {ack} {msg}")
    return root

def get_all_active_ids():
    ids, page = [], 1
    while True:
        body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ActiveList><Include>true</Include>
    <Pagination><EntriesPerPage>200</EntriesPerPage><PageNumber>{page}</PageNumber></Pagination>
  </ActiveList>
</GetMyeBaySellingRequest>"""
        root = call_trading("GetMyeBaySelling", body)
        items = root.findall(".//e:ActiveList//e:Item", NS)
        if not items: break
        ids += [it.findtext("e:ItemID","",NS) for it in items if it.findtext("e:ItemID","",NS)]
        total_pages = int(root.findtext(".//e:ActiveList//e:PaginationResult//e:TotalNumberOfPages","1",NS))
        if page >= total_pages: break
        page += 1; time.sleep(0.2)
    return ids

def get_item_details(item_id:str):
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ItemID>{item_id}</ItemID>
  <DetailLevel>ReturnAll</DetailLevel>
  <IncludeItemSpecifics>true</IncludeItemSpecifics>
</GetItemRequest>"""
    root = call_trading("GetItem", body)
    tx  = lambda p: root.findtext(p,"",NS)

    # price
    price_el = root.find(".//e:Item/e:SellingStatus/e:CurrentPrice",NS)
    if price_el is None: price_el = root.find(".//e:Item/e:StartPrice",NS)
    price    = price_el.text if price_el is not None else ""
    currency = price_el.attrib.get("currencyID","") if price_el is not None else ""

    # photos
    photos = [n.text for n in root.findall(".//e:Item/e:PictureDetails/e:PictureURL",NS)]
    photo1 = photos[0] if photos else ""

    # policies (ID + Name)
    ship_id  = tx(".//e:Item/e:SellerProfiles/e:SellerShippingProfile/e:ShippingProfileID")
    ship_nm  = tx(".//e:Item/e:SellerProfiles/e:SellerShippingProfile/e:ShippingProfileName")
    pay_id   = tx(".//e:Item/e:SellerProfiles/e:SellerPaymentProfile/e:PaymentProfileID")
    pay_nm   = tx(".//e:Item/e:SellerProfiles/e:SellerPaymentProfile/e:PaymentProfileName")
    ret_id   = tx(".//e:Item/e:SellerProfiles/e:SellerReturnProfile/e:ReturnProfileID")
    ret_nm   = tx(".//e:Item/e:SellerProfiles/e:SellerReturnProfile/e:ReturnProfileName")

    # category + condition
    cat_id   = tx(".//e:Item/e:PrimaryCategory/e:CategoryID")
    cat_nm   = tx(".//e:Item/e:PrimaryCategory/e:CategoryName")
    cond_id  = tx(".//e:Item/e:ConditionID")
    cond_nm  = tx(".//e:Item/e:ConditionDisplayName")

    # dims/weight (если указаны на лоте)
    L = tx(".//e:Item/e:ShippingPackageDetails/e:PackageDepth")
    W = tx(".//e:Item/e:ShippingPackageDetails/e:PackageWidth")
    H = tx(".//e:Item/e:ShippingPackageDetails/e:PackageLength")
    lb = tx(".//e:Item/e:ShippingPackageDetails/e:WeightMajor")
    oz = tx(".//e:Item/e:ShippingPackageDetails/e:WeightMinor")

    return {
        "ItemID": item_id,
        "SKU":     tx(".//e:Item/e:SKU"),
        "Title":   tx(".//e:Item/e:Title"),
        "Quantity":tx(".//e:Item/e:Quantity"),
        "Price": price, "Currency": currency,
        "PrimaryCategoryID": cat_id, "PrimaryCategoryName": cat_nm,
        "ConditionID": cond_id, "ConditionName": cond_nm,
        "ShippingPolicyID": ship_id, "ShippingPolicyName": ship_nm,
        "PaymentPolicyID":  pay_id,  "PaymentPolicyName":  pay_nm,
        "ReturnPolicyID":   ret_id,  "ReturnPolicyName":   ret_nm,
        "Length_in": L, "Width_in": W, "Height_in": H, "Weight_lb": lb, "Weight_oz": oz,
        "PhotoURL": photo1
    }

def main():
    ids = get_all_active_ids()
    print(f"Найдено активных: {len(ids)}")
    fields = ["ItemID","SKU","Title","Quantity","Price","Currency",
              "PrimaryCategoryID","PrimaryCategoryName",
              "ConditionID","ConditionName",
              "ShippingPolicyID","ShippingPolicyName",
              "PaymentPolicyID","PaymentPolicyName",
              "ReturnPolicyID","ReturnPolicyName",
              "Length_in","Width_in","Height_in","Weight_lb","Weight_oz","PhotoURL"]
    with open("ebay_active_enriched.csv","w",newline="",encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=fields); wr.writeheader()
        for i, item_id in enumerate(ids,1):
            try:
                d = get_item_details(item_id)
                wr.writerow(d)
            except Exception as e:
                wr.writerow({"ItemID": item_id, "Title": f"ERROR: {e}"})
            if i % 25 == 0: time.sleep(0.4)
    print("✅ Saved: ebay_active_enriched.csv")

if __name__ == "__main__":
    main()
