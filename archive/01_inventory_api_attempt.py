import os
import requests, csv, time

TOKEN = os.environ.get("EBAY_TOKEN", "")

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Content-Type": "application/json"
}

BASE = "https://api.ebay.com"

def get_all_offers():
    offers = []
    limit, offset = 200, 0
    while True:
        url = f"{BASE}/sell/inventory/v1/offer?limit={limit}&offset={offset}"
        r = requests.get(url, headers=HEADERS, timeout=60)
        r.raise_for_status()
        data = r.json()
        chunk = data.get("offers", [])
        offers.extend(chunk)
        total = data.get("total", 0)
        offset += limit
        if offset >= total or not chunk:
            break
        time.sleep(0.2)
    return offers

def index_policies():
    # Собираем справочники: policyId -> name
    maps = {"fulfillment": {}, "payment": {}, "return": {}}
    for kind, path in [
        ("fulfillment", "/sell/account/v1/fulfillment_policy"),
        ("payment",     "/sell/account/v1/payment_policy"),
        ("return",      "/sell/account/v1/return_policy"),
    ]:
        r = requests.get(BASE + path, headers=HEADERS, timeout=60)
        r.raise_for_status()
        items = r.json().get(f"{kind}Policies", [])
        for p in items:
            maps[kind][p["fulfillmentPolicyId" if kind=="fulfillment" else f"{kind}PolicyId"]] = p.get("name", "")
    return maps

def get_dimensions_by_sku(sku):
    # Пытаемся получить габариты/вес из Inventory API (если item существует)
    url = f"{BASE}/sell/inventory/v1/inventory_item/{requests.utils.quote(sku)}"
    r = requests.get(url, headers=HEADERS, timeout=30)
    if r.status_code == 200:
        it = r.json()
        pkg = it.get("packageWeightAndSize", {})
        dim = (pkg.get("dimensions") or {})
        w = (pkg.get("weight") or {}).get("value", "")
        return (
            w,
            dim.get("length", ""),
            dim.get("width", ""),
            dim.get("height", ""),
            (pkg.get("weight") or {}).get("unit", ""),
            dim.get("unit", "")
        )
    return ("", "", "", "", "", "")

def main():
    offers = get_all_offers()
    policies = index_policies()

    with open("ebay_offers_export.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow([
            "ListingId","SKU","Title","Quantity","Price","Currency",
            "FulfillmentPolicyId","FulfillmentPolicyName",
            "PaymentPolicyId","PaymentPolicyName",
            "ReturnPolicyId","ReturnPolicyName",
            "Weight","Length","Width","Height","WeightUnit","DimUnit",
            "MarketplaceId","Status"
        ])

        for o in offers:
            sku = o.get("sku","")
            title = o.get("listingDescription") or o.get("marketplaceId", "")
            qty = o.get("quantityLimitPerBuyer") or ""
            price = (o.get("pricingSummary", {}) \
                        .get("price", {}) \
                        .get("value", ""))
            curr = (o.get("pricingSummary", {}) \
                        .get("price", {}) \
                        .get("currency", ""))

            pol = o.get("listingPolicies", {}) or {}
            fid = pol.get("fulfillmentPolicyId","")
            pid = pol.get("paymentPolicyId","")
            rid = pol.get("returnPolicyId","")

            fname = policies["fulfillment"].get(fid, "")
            pname = policies["payment"].get(pid, "")
            rname = policies["return"].get(rid, "")

            weight, L, W, H, w_unit, d_unit = ("","","","","","")
            if sku:
                weight, L, W, H, w_unit, d_unit = get_dimensions_by_sku(sku)

            wr.writerow([
                o.get("listingId",""), sku, title, qty, price, curr,
                fid, fname, pid, pname, rid, rname,
                weight, L, W, H, w_unit, d_unit,
                o.get("marketplaceId",""), o.get("status","")
            ])

    print("✅ Exported to ebay_offers_export.csv")

if __name__ == "__main__":
    main()
