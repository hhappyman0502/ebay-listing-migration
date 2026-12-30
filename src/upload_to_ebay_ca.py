import os
import csv
import time
import html
import requests
import xml.etree.ElementTree as ET

# ====== ВСТАВЬ СВОИ PROD-данные ======
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")   # длинная строка v1.1#...

# ====== настройки ======
SITE_ID = "2"  # 2 = eBay.ca
URL     = "https://api.ebay.com/ws/api.dll"
CSV_IN  = "ebay_active_enriched.csv"   # <- имя твоего CSV
CSV_OUT = "ebay_upload_results.csv"

NS = {"e": "urn:ebay:apis:eBLBaseComponents"}
HEADERS_BASE = {
    "X-EBAY-API-SITEID": SITE_ID,
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

# ---------- helpers ----------
def x(s):   # безопасно вставляем текст в XML
    return html.escape(str(s)) if s is not None else ""

def pics_xml(photo_field: str):
    if not photo_field: return ""
    urls = [u.strip() for u in str(photo_field).split(";") if u.strip()]
    if not urls: return ""
    return "<PictureDetails>" + "".join(f"<PictureURL>{x(u)}</PictureURL>" for u in urls) + "</PictureDetails>"

def pkg_xml(L,W,H,lb,oz):
    if not any([L,W,H,lb,oz]): return ""
    parts = ["<ShippingPackageDetails>"]
    if L:  parts.append(f"<PackageDepth>{x(L)}</PackageDepth>")
    if W:  parts.append(f"<PackageWidth>{x(W)}</PackageWidth>")
    if H:  parts.append(f"<PackageLength>{x(H)}</PackageLength>")
    if lb: parts.append(f"<WeightMajor unit=\"lbs\">{x(lb)}</WeightMajor>")
    if oz: parts.append(f"<WeightMinor unit=\"oz\">{x(oz)}</WeightMinor>")
    parts.append("</ShippingPackageDetails>")
    return "".join(parts)

def profiles_xml(ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm):
    # правильный контейнер Trading API для Business Policies
    if not any([ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm]): return ""
    p = ["<SellerProfiles>"]
    if ship_id or ship_nm:
        p += ["<SellerShippingProfile>",
              f"<ShippingProfileID>{x(ship_id)}</ShippingProfileID>" if ship_id else "",
              f"<ShippingProfileName>{x(ship_nm)}</ShippingProfileName>" if ship_nm else "",
              "</SellerShippingProfile>"]
    if pay_id or pay_nm:
        p += ["<SellerPaymentProfile>",
              f"<PaymentProfileID>{x(pay_id)}</PaymentProfileID>" if pay_id else "",
              f"<PaymentProfileName>{x(pay_nm)}</PaymentProfileName>" if pay_nm else "",
              "</SellerPaymentProfile>"]
    if ret_id or ret_nm:
        p += ["<SellerReturnProfile>",
              f"<ReturnProfileID>{x(ret_id)}</ReturnProfileID>" if ret_id else "",
              f"<ReturnProfileName>{x(ret_nm)}</ReturnProfileName>" if ret_nm else "",
              "</SellerReturnProfile>"]
    p.append("</SellerProfiles>")
    return "".join(p)

def call_trading(call_name: str, xml_body: str):
    hd = dict(HEADERS_BASE); hd["X-EBAY-API-CALL-NAME"] = call_name
    r = requests.post(URL, headers=hd, data=xml_body.encode("utf-8"), timeout=120)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    ack = root.findtext("e:Ack", "", NS)
    if ack not in ("Success", "Warning"):
        short = root.findtext(".//e:ShortMessage", "", NS)
        long  = root.findtext(".//e:LongMessage", "", NS)
        raise RuntimeError(f"{call_name} failed: {ack} | {short} | {long}")
    return root

# ---------- builders ----------
def build_add_xml(r: dict) -> str:
    title = x((r.get("Title") or "")[:80])
    desc  = x(r.get("Description") or (r.get("Title") or ""))
    price = str(r.get("Price") or "").split()[0].replace(",", "")
    qty   = r.get("Quantity") or "1"
    currency = r.get("Currency") or "CAD"
    sku   = r.get("SKU") or ""

    cat_id = r.get("PrimaryCategoryID") or ""
    cond   = r.get("ConditionID") or ""

    if not title or not price or not cat_id or not cond:
        raise ValueError("For Add required: Title, Price, PrimaryCategoryID, ConditionID")

    ship_id, ship_nm = r.get("ShippingPolicyID") or "", r.get("ShippingPolicyName") or ""
    pay_id,  pay_nm  = r.get("PaymentPolicyID") or "",  r.get("PaymentPolicyName")  or ""
    ret_id,  ret_nm  = r.get("ReturnPolicyID")  or "",  r.get("ReturnPolicyName")   or ""

    L,W,H = r.get("Length_in") or "", r.get("Width_in") or "", r.get("Height_in") or ""
    lb,oz = r.get("Weight_lb") or "", r.get("Weight_oz") or ""

    photos = pics_xml(r.get("PhotoURL") or "")
    pkg    = pkg_xml(L,W,H,lb,oz)
    profs  = profiles_xml(ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm)

    body = f"""<?xml version="1.0" encoding="utf-8"?>
<AddFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ErrorLanguage>en_US</ErrorLanguage>
  <Version>1149</Version>
  <WarningLevel>High</WarningLevel>
  <Item>
    <Title>{title}</Title>
    <Description>{desc}</Description>
    <PrimaryCategory><CategoryID>{x(cat_id)}</CategoryID></PrimaryCategory>
    <StartPrice currencyID="{x(currency)}">{x(price)}</StartPrice>
    <Quantity>{x(qty)}</Quantity>
    <ListingType>FixedPriceItem</ListingType>
    <Country>CA</Country>
    <Currency>{x(currency)}</Currency>
    <ConditionID>{x(cond)}</ConditionID>
    <DispatchTimeMax>2</DispatchTimeMax>
    <ListingDuration>GTC</ListingDuration>
    <Location>Calgary, AB</Location>
    {f"<SKU>{x(sku)}</SKU>" if sku else ""}
    {profs}
    {pkg}
    {photos}
  </Item>
</AddFixedPriceItemRequest>"""
    return body

def build_revise_xml(r: dict, item_id: str) -> str:
    ship_id, ship_nm = r.get("ShippingPolicyID") or "", r.get("ShippingPolicyName") or ""
    pay_id,  pay_nm  = r.get("PaymentPolicyID") or "",  r.get("PaymentPolicyName")  or ""
    ret_id,  ret_nm  = r.get("ReturnPolicyID")  or "",  r.get("ReturnPolicyName")   or ""

    L,W,H = r.get("Length_in") or "", r.get("Width_in") or "", r.get("Height_in") or ""
    lb,oz = r.get("Weight_lb") or "", r.get("Weight_oz") or ""

    parts = [f"""<?xml version="1.0" encoding="utf-8"?>
<ReviseItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <Item>
    <ItemID>{x(item_id)}</ItemID>"""]

    price = str(r.get("Price") or "").split()[0].replace(",", "")
    if price: parts.append(f'<StartPrice currencyID="CAD">{x(price)}</StartPrice>')
    qty = r.get("Quantity")
    if qty:   parts.append(f"<Quantity>{x(qty)}</Quantity>")

    # можно менять заголовок/описание/категорию/condition при необходимости:
    if r.get("Title"): parts.append(f"<Title>{x((r.get('Title') or '')[:80])}</Title>")
    if r.get("Description"): parts.append(f"<Description>{x(r.get('Description'))}</Description>")
    if r.get("PrimaryCategoryID"): parts.append(f"<PrimaryCategory><CategoryID>{x(r.get('PrimaryCategoryID'))}</CategoryID></PrimaryCategory>")
    if r.get("ConditionID"): parts.append(f"<ConditionID>{x(r.get('ConditionID'))}</ConditionID>")

    parts.append(profiles_xml(ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm))
    parts.append(pkg_xml(L,W,H,lb,oz))
    parts.append(pics_xml(r.get("PhotoURL") or ""))

    parts.append("""  </Item>
</ReviseItemRequest>""")
    return "\n".join(parts)

# ---------- main ----------
def main():
    results = []
    with open(CSV_IN, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    for i, r in enumerate(rows, 1):
        try:
            action = (r.get("Action") or "").strip().lower()
            ca_id  = (r.get("CA_ItemID") or r.get("ItemID") or "").strip()

            if action == "add" or (not action and not ca_id):
                body = build_add_xml(r)
                root = call_trading("AddFixedPriceItem", body)
                new_id = root.findtext(".//e:ItemID", "", NS)
                results.append({"Row": i, "SKU": r.get("SKU",""), "Action": "Add", "ItemID": new_id, "OK": 1, "Error": ""})
                print(f"[{i}/{len(rows)}] ADD  SKU={r.get('SKU','')} -> {new_id}")

            else:
                if not ca_id: raise ValueError("CA_ItemID (или ItemID) обязателен для Revise")
                body = build_revise_xml(r, ca_id)
                call_trading("ReviseItem", body)
                results.append({"Row": i, "SKU": r.get("SKU",""), "Action": "Revise", "ItemID": ca_id, "OK": 1, "Error": ""})
                print(f"[{i}/{len(rows)}] REV  SKU={r.get('SKU','')} -> {ca_id}")

        except Exception as e:
            err = str(e)
            results.append({"Row": i, "SKU": r.get("SKU",""), "Action": action or ('Add' if not (r.get('CA_ItemID') or r.get('ItemID')) else 'Revise'),
                            "ItemID": ca_id if 'ca_id' in locals() else "", "OK": 0, "Error": err})
            print(f"[{i}/{len(rows)}] ERROR SKU={r.get('SKU','')}: {err}")

        if i % 15 == 0:
            time.sleep(0.5)  # мягкий троттлинг

    with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Row","SKU","Action","ItemID","OK","Error"])
        w.writeheader(); w.writerows(results)
    print(f"\n✅ Done. Report saved: {CSV_OUT}")

if __name__ == "__main__":
    main()
