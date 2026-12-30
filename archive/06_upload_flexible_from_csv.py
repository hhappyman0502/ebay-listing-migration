import os
import csv, time, requests, xml.etree.ElementTree as ET

# ==== PROD credentials ====
DEV_ID = os.environ.get("EBAY_DEV_ID", "")
APP_ID = os.environ.get("EBAY_APP_ID", "")
CERT_ID = os.environ.get("EBAY_CERT_ID", "")
TOKEN = os.environ.get("EBAY_TOKEN", "")

# ==== настройки ====
SITE_ID = "2"  # eBay.ca
URL     = "https://api.ebay.com/ws/api.dll"
CSV_IN  = "ebay_active_enriched.csv"   # твой csv
CSV_OUT = "ebay_upload_results.csv"

NS = {"e": "urn:ebay:apis:eBLBaseComponents"}
HEADERS_BASE = {
    "X-EBAY-API-SITEID": SITE_ID,
    "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
    "Content-Type": "text/xml"
}

def call_trading(call_name: str, body_xml: str):
    headers = dict(HEADERS_BASE)
    headers["X-EBAY-API-CALL-NAME"] = call_name
    r = requests.post(URL, headers=headers, data=body_xml, timeout=120)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    ack = root.findtext("e:Ack", "", NS)
    if ack not in ("Success", "Warning"):
        long_msg  = root.findtext(".//e:LongMessage", "", NS)
        short_msg = root.findtext(".//e:ShortMessage", "", NS)
        raise RuntimeError(f"{call_name} failed: {ack} | {short_msg} | {long_msg}")
    return root

def prof_xml(ship_id, ship_name, pay_id, pay_name, ret_id, ret_name):
    parts = ["<SellerProfiles>"]
    if ship_id or ship_name:
        parts.append("<SellerShippingProfile>")
        if ship_id:   parts.append(f"<ShippingProfileID>{ship_id}</ShippingProfileID>")
        if ship_name: parts.append(f"<ShippingProfileName>{ship_name}</ShippingProfileName>")
        parts.append("</SellerShippingProfile>")
    if pay_id or pay_name:
        parts.append("<SellerPaymentProfile>")
        if pay_id:    parts.append(f"<PaymentProfileID>{pay_id}</PaymentProfileID>")
        if pay_name:  parts.append(f"<PaymentProfileName>{pay_name}</PaymentProfileName>")
        parts.append("</SellerPaymentProfile>")
    if ret_id or ret_name:
        parts.append("<SellerReturnProfile>")
        if ret_id:    parts.append(f"<ReturnProfileID>{ret_id}</ReturnProfileID>")
        if ret_name:  parts.append(f"<ReturnProfileName>{ret_name}</ReturnProfileName>")
        parts.append("</SellerReturnProfile>")
    parts.append("</SellerProfiles>")
    return "".join(parts)

def pkg_xml(L, W, H, lb, oz):
    if not any([L, W, H, lb, oz]): return ""
    p = ["<ShippingPackageDetails>"]
    if L:  p.append(f"<PackageDepth>{L}</PackageDepth>")
    if W:  p.append(f"<PackageWidth>{W}</PackageWidth>")
    if H:  p.append(f"<PackageLength>{H}</PackageLength>")
    if lb: p.append(f"<WeightMajor unit=\"lbs\">{lb}</WeightMajor>")
    if oz: p.append(f"<WeightMinor unit=\"oz\">{oz}</WeightMinor>")
    p.append("</ShippingPackageDetails>")
    return "".join(p)

def pics_xml(photo_field):
    if not photo_field: return ""
    urls = [u.strip() for u in str(photo_field).split(";") if u.strip()]
    if not urls: return ""
    s = ["<PictureDetails>"] + [f"<PictureURL>{u}</PictureURL>" for u in urls] + ["</PictureDetails>"]
    return "".join(s)

def norm_price(p):  # "12.99 CAD" -> "12.99"
    return str(p).split()[0].replace(",", "").strip() if p else ""

def build_add_xml(r):
    title = (r.get("Title") or "").strip()[:80]
    desc  = (r.get("Description") or title).strip()
    price = norm_price(r.get("Price"))
    qty   = r.get("Quantity") or "1"
    sku   = (r.get("SKU") or "").strip()

    cat   = (r.get("PrimaryCategoryID") or "").strip()
    cond  = (r.get("ConditionID") or "").strip()  # 1000=new, 3000=used, etc.

    ship_id  = (r.get("ShippingPolicyID") or "").strip()
    ship_nm  = (r.get("ShippingPolicyName") or "").strip()
    pay_id   = (r.get("PaymentPolicyID") or "").strip()
    pay_nm   = (r.get("PaymentPolicyName") or "").strip()
    ret_id   = (r.get("ReturnPolicyID") or "").strip()
    ret_nm   = (r.get("ReturnPolicyName") or "").strip()

    L = r.get("Length_in") or ""
    W = r.get("Width_in") or ""
    H = r.get("Height_in") or ""
    lb = r.get("Weight_lb") or ""
    oz = r.get("Weight_oz") or ""
    photo = r.get("PhotoURL") or ""

    if not cat:   raise ValueError("PrimaryCategoryID is required for Add")
    if not cond:  raise ValueError("ConditionID is required for Add")
    if not price: raise ValueError("Price is required for Add")

    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<AddFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <ErrorLanguage>en_US</ErrorLanguage>
  <Version>1149</Version>
  <WarningLevel>High</WarningLevel>
  <Item>
    <Title>{title}</Title>
    <Description>{desc}</Description>
    <PrimaryCategory><CategoryID>{cat}</CategoryID></PrimaryCategory>
    <StartPrice currencyID="CAD">{price}</StartPrice>
    <Quantity>{qty}</Quantity>
    <ListingType>FixedPriceItem</ListingType>
    <Country>CA</Country>
    <Currency>CAD</Currency>
    <ConditionID>{cond}</ConditionID>
    <DispatchTimeMax>2</DispatchTimeMax>
    <ListingDuration>GTC</ListingDuration>
    <Location>Calgary, AB</Location>
    {f"<SKU>"+sku+"</SKU>" if sku else ""}
    {prof_xml(ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm)}
    {pkg_xml(L, W, H, lb, oz)}
    {pics_xml(photo)}
  </Item>
</AddFixedPriceItemRequest>"""
    return xml

def build_revise_xml(r, item_id):
    price = norm_price(r.get("Price"))
    qty   = r.get("Quantity") or ""
    ship_id  = (r.get("ShippingPolicyID") or "").strip()
    ship_nm  = (r.get("ShippingPolicyName") or "").strip()
    pay_id   = (r.get("PaymentPolicyID") or "").strip()
    pay_nm   = (r.get("PaymentPolicyName") or "").strip()
    ret_id   = (r.get("ReturnPolicyID") or "").strip()
    ret_nm   = (r.get("ReturnPolicyName") or "").strip()
    L = r.get("Length_in") or ""
    W = r.get("Width_in") or ""
    H = r.get("Height_in") or ""
    lb = r.get("Weight_lb") or ""
    oz = r.get("Weight_oz") or ""
    photo = r.get("PhotoURL") or ""

    parts = [f"""<?xml version="1.0" encoding="utf-8"?>
<ReviseItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
  <RequesterCredentials><eBayAuthToken>{TOKEN}</eBayAuthToken></RequesterCredentials>
  <Item>
    <ItemID>{item_id}</ItemID>"""]

    if price: parts.append(f'<StartPrice currencyID="CAD">{price}</StartPrice>')
    if qty:   parts.append(f"<Quantity>{qty}</Quantity>")

    parts.append(prof_xml(ship_id, ship_nm, pay_id, pay_nm, ret_id, ret_nm))
    parts.append(pkg_xml(L, W, H, lb, oz))
    parts.append(pics_xml(photo))

    parts.append("""  </Item>
</ReviseItemRequest>""")
    return "\n".join(parts)

def main():
    results = []
    with open(CSV_IN, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    for i, r in enumerate(rows, 1):
        try:
            action = (r.get("Action") or "").strip().lower()
            ca_id  = (r.get("CA_ItemID") or "").strip()

            if action == "add" or (not action and not ca_id):
                body = build_add_xml(r)
                root = call_trading("AddFixedPriceItem", body)
                new_id = root.findtext(".//e:ItemID", "", NS)
                results.append({"Row": i, "Action": "Add", "SKU": r.get("SKU",""), "CA_ItemID": new_id, "OK": "1", "Error": ""})
                print(f"[{i}/{len(rows)}] ADD  SKU={r.get('SKU','')} -> {new_id}")
            else:
                if not ca_id: raise ValueError("CA_ItemID is required for Revise")
                body = build_revise_xml(r, ca_id)
                call_trading("ReviseItem", body)
                results.append({"Row": i, "Action": "Revise", "SKU": r.get("SKU",""), "CA_ItemID": ca_id, "OK": "1", "Error": ""})
                print(f"[{i}/{len(rows)}] REV  SKU={r.get('SKU','')} -> {ca_id}")

        except Exception as e:
            msg = str(e)
            results.append({"Row": i, "Action": action or ('Add' if not ca_id else 'Revise'),
                            "SKU": r.get("SKU",""), "CA_ItemID": ca_id, "OK": "0", "Error": msg})
            print(f"[{i}/{len(rows)}] ERROR SKU={r.get('SKU','')}: {msg}")

        if i % 15 == 0:
            time.sleep(0.5)  # мягкий троттлинг

    with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["Row","Action","SKU","CA_ItemID","OK","Error"])
        w.writeheader(); w.writerows(results)
    print(f"✅ Done. Report: {CSV_OUT}")

if __name__ == "__main__":
    main()
