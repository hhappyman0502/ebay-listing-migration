import os
import csv
import time
import requests
import xml.etree.ElementTree as ET

# ==== ВСТАВЬ СВОИ ДАННЫЕ ПРОДАВЦА (PRODUCTION) ====
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")   # из User Tokens (Prod)

# ==== НАСТРОЙКИ ====
SITE_ID = "2"  # 2 = Canada (.ca)
URL     = "https://api.ebay.com/ws/api.dll"
CSV_IN  = "ebay_active_full.csv"   # твой готовый CSV
CSV_OUT = "ebay_upload_results.csv"

# ==== СООТВЕТСТВИЯ ПОЛИТИК .com -> .ca ====
# Заполни один из вариантов: по ID или по имени.
# Узнать свои CA-политики можно в Seller Hub (Business Policies) на канадском аккаунте.
POLICY_MAPS = {
    "shipping": {
        # "US_ID": "CA_ID",
        # "1915xxxxx": "23xxxxx",
    },
    "payment": {
        # "US_ID": "CA_ID",
    },
    "return": {
        # "US_ID": "CA_ID",
    },
    # Если удобнее по именам (рекомендую сделать одинаковые названия в US и CA):
    "shipping_by_name": {
        # "US Policy Name": "CA Policy Name"
    },
    "payment_by_name": {
        # "US Policy Name": "CA Policy Name"
    },
    "return_by_name": {
        # "US Policy Name": "CA Policy Name"
    }
}

NS = {"e": "urn:ebay:apis:eBLBaseComponents"}

HEADERS_BASE = {
    "X-EBAY-API-SITEID": SITE_ID,
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

def call_trading(call_name: str, body_xml: str):
    headers = dict(HEADERS_BASE)
    headers["X-EBAY-API-CALL-NAME"] = call_name
    r = requests.post(URL, headers=headers, data=body_xml, timeout=90)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    ack = root.findtext("e:Ack", "", NS)
    if ack not in ("Success", "Warning"):
        long_msg = root.findtext(".//e:LongMessage", "", NS)
        short_msg = root.findtext(".//e:ShortMessage", "", NS)
        raise RuntimeError(f"{call_name} failed: {ack} | {short_msg} | {long_msg}")
    return root

def seller_policies_xml(ship_id=None, pay_id=None, ret_id=None, ship_name=None, pay_name=None, ret_name=None):
    # Можно передавать ID или Name. Если передаёшь Name — eBay сопоставит актуальный ID этой политики.
    parts = ["<SellerProfiles>"]
    if ship_id or ship_name:
        parts.append("<SellerShippingProfile>")
        if ship_id:  parts.append(f"<ShippingProfileID>{ship_id}</ShippingProfileID>")
        if ship_name: parts.append(f"<ShippingProfileName>{ship_name}</ShippingProfileName>")
        parts.append("</SellerShippingProfile>")
    if pay_id or pay_name:
        parts.append("<SellerPaymentProfile>")
        if pay_id:  parts.append(f"<PaymentProfileID>{pay_id}</PaymentProfileID>")
        if pay_name: parts.append(f"<PaymentProfileName>{pay_name}</PaymentProfileName>")
        parts.append("</SellerPaymentProfile>")
    if ret_id or ret_name:
        parts.append("<SellerReturnProfile>")
        if ret_id:  parts.append(f"<ReturnProfileID>{ret_id}</ReturnProfileID>")
        if ret_name: parts.append(f"<ReturnProfileName>{ret_name}</ReturnProfileName>")
        parts.append("</SellerReturnProfile>")
    parts.append("</SellerProfiles>")
    return "".join(parts)

def shipping_package_xml(length_in, width_in, height_in, weight_lb, weight_oz):
    # Поля опциональны — передаём только если есть значения
    if not any([length_in, width_in, height_in, weight_lb, weight_oz]):
        return ""
    p = ["<ShippingPackageDetails>"]
    if length_in: p.append(f"<PackageDepth>{length_in}</PackageDepth>")
    if width_in:  p.append(f"<PackageWidth>{width_in}</PackageWidth>")
    if height_in: p.append(f"<PackageLength>{height_in}</PackageLength>")
    if weight_lb or weight_oz:
        if weight_lb: p.append(f"<WeightMajor unit=\"lbs\">{weight_lb}</WeightMajor>")
        if weight_oz: p.append(f"<WeightMinor unit=\"oz\">{weight_oz}</WeightMinor>")
    p.append("</ShippingPackageDetails>")
    return "".join(p)

def normalize_price(price_str):
    # "12.99 CAD" -> "12.99"
    return str(price_str).split()[0].replace(",", "").strip()

def build_add_fixed_price_item_xml(row, policy_names=False):
    title   = row.get("Title","")[:80]  # eBay лимит 80 символов
    price   = normalize_price(row.get("Price",""))
    qty     = row.get("Quantity") or "1"
    sku     = row.get("SKU","")
    photo   = row.get("PhotoURL","")

    length  = row.get("Length_in","")
    width   = row.get("Width_in","")
    height  = row.get("Height_in","")
    w_lb    = row.get("Weight_lb","")
    w_oz    = row.get("Weight_oz","")

    # сопоставляем политики
    ship_id = POLICY_MAPS["shipping"].get(row.get("ShippingPolicyID",""), "")
    pay_id  = POLICY_MAPS["payment"].get(row.get("PaymentPolicyID",""), "")
    ret_id  = POLICY_MAPS["return"].get(row.get("ReturnPolicyID",""), "")

    ship_name = POLICY_MAPS["shipping_by_name"].get(row.get("ShippingPolicyName",""), "") if policy_names else ""
    pay_name  = POLICY_MAPS["payment_by_name"].get(row.get("PaymentPolicyName",""), "")  if policy_names else ""
    ret_name  = POLICY_MAPS["return_by_name"].get(row.get("ReturnPolicyName",""), "")    if policy_names else ""

    profiles_xml = seller_policies_xml(
        ship_id=ship_id or None, pay_id=pay_id or None, ret_id=ret_id or None,
        ship_name=ship_name or None, pay_name=pay_name or None, ret_name=ret_name or None
    )
    pkg_xml = shipping_package_xml(length, width, height, w_lb, w_oz)
    photos_xml = f"<PictureDetails><PictureURL>{photo}</PictureURL></PictureDetails>" if photo else ""

    body = f"""<?xml version="1.0" encoding="utf-8"?>
<AddFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ErrorLanguage>en_US</ErrorLanguage>
  <Version>1149</Version>
  <WarningLevel>High</WarningLevel>
  <Item>
    <Title>{title}</Title>
    <Description>{title}</Description>
    <PrimaryCategory>
      <CategoryID>57990</CategoryID> <!-- TODO: подставь нужную категорию на .ca -->
    </PrimaryCategory>
    <StartPrice currencyID="CAD">{price}</StartPrice>
    <Quantity>{qty}</Quantity>
    <ListingType>FixedPriceItem</ListingType>
    <Country>CA</Country>
    <Currency>CAD</Currency>
    <ConditionID>3000</ConditionID> <!-- 1000 new, 3000 used; поправь под свои данные -->
    <DispatchTimeMax>2</DispatchTimeMax>
    <ListingDuration>GTC</ListingDuration>
    <Location>Calgary, AB</Location>
    <SKU>{sku}</SKU>
    {profiles_xml}
    {pkg_xml}
    {photos_xml}
  </Item>
</AddFixedPriceItemRequest>"""
    return body

def build_revise_item_xml(ca_item_id, row, policy_names=False):
    # те же поля, но с <ItemID>
    price   = normalize_price(row.get("Price",""))
    qty     = row.get("Quantity") or "1"
    length  = row.get("Length_in","")
    width   = row.get("Width_in","")
    height  = row.get("Height_in","")
    w_lb    = row.get("Weight_lb","")
    w_oz    = row.get("Weight_oz","")
    photo   = row.get("PhotoURL","")

    ship_id = POLICY_MAPS["shipping"].get(row.get("ShippingPolicyID",""), "")
    pay_id  = POLICY_MAPS["payment"].get(row.get("PaymentPolicyID",""), "")
    ret_id  = POLICY_MAPS["return"].get(row.get("ReturnPolicyID",""), "")

    ship_name = POLICY_MAPS["shipping_by_name"].get(row.get("ShippingPolicyName",""), "") if policy_names else ""
    pay_name  = POLICY_MAPS["payment_by_name"].get(row.get("PaymentPolicyName",""), "")  if policy_names else ""
    ret_name  = POLICY_MAPS["return_by_name"].get(row.get("ReturnPolicyName",""), "")    if policy_names else ""

    profiles_xml = seller_policies_xml(
        ship_id=ship_id or None, pay_id=pay_id or None, ret_id=ret_id or None,
        ship_name=ship_name or None, pay_name=pay_name or None, ret_name=ret_name or None
    )
    pkg_xml = shipping_package_xml(length, width, height, w_lb, w_oz)
    photos_xml = f"<PictureDetails><PictureURL>{photo}</PictureURL></PictureDetails>" if photo else ""

    body = f"""<?xml version="1.0" encoding="utf-8"?>
<ReviseItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <Item>
    <ItemID>{ca_item_id}</ItemID>
    <StartPrice currencyID="CAD">{price}</StartPrice>
    <Quantity>{qty}</Quantity>
    {profiles_xml}
    {pkg_xml}
    {photos_xml}
  </Item>
</ReviseItemRequest>"""
    return body

def main():
    results = []
    with open(CSV_IN, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    for i, row in enumerate(rows, 1):
        try:
            ca_item_id = row.get("CA_ItemID", "").strip() if "CA_ItemID" in row else ""
            if ca_item_id:
                body = build_revise_item_xml(ca_item_id, row)
                root = call_trading("ReviseItem", body)
                new_id = ca_item_id
                action = "Revised"
            else:
                body = build_add_fixed_price_item_xml(row)
                root = call_trading("AddFixedPriceItem", body)
                new_id = root.findtext(".//e:ItemID", "", NS)
                action = "Added"
            results.append({"SKU": row.get("SKU",""), "Action": action, "CA_ItemID": new_id, "OK": "1", "Error": ""})
            print(f"[{i}/{len(rows)}] {action} SKU={row.get('SKU','')} → {new_id}")
        except Exception as e:
            results.append({"SKU": row.get("SKU",""), "Action": "Error", "CA_ItemID": "", "OK": "0", "Error": str(e)})
            print(f"[{i}/{len(rows)}] ERROR SKU={row.get('SKU','')}: {e}")
        if i % 20 == 0:
            time.sleep(0.5)

    # сохраняем отчёт
    with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["SKU","Action","CA_ItemID","OK","Error"])
        w.writeheader()
        w.writerows(results)
    print(f"✅ Done. See {CSV_OUT}")

if __name__ == "__main__":
    main()
