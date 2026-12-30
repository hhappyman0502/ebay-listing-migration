# eBay Listing Migration Tool (eBay.com → eBay.ca)

A Python tool I built in October 2025 for Rebound Centre, a Calgary reseller, to move an active eBay catalogue from a US seller account to eBay Canada. I designed and ran it myself, using AI (ChatGPT) as a pair programmer.

## The problem
The business sold on eBay.com and needed the same catalogue live on eBay.ca. eBay offers no one-click copy between marketplaces, and manual re-listing of hundreds of items, each with photos, dimensions, weight, category, condition and business policies, would take weeks.

## What I built
| Step | Script | What it does |
|---|---|---|
| 1. Export | `src/export_active_listings.py` | Pulls **every** active listing from any US or Canadian seller account (Trading API `GetMyeBaySelling` with pagination, then `GetItem` per listing): price, quantity, SKU, business policy IDs, package dimensions and weight, photo URL |
| 2. Enrich | `src/export_enriched.py`, `src/export_with_photos_description.py` | Adds category, condition, policy names, full HTML description and up to 10 photo URLs per listing |
| 3. Upload | `src/upload_to_ebay_ca.py` | Reads the CSV and creates (`AddFixedPriceItem`) or updates (`ReviseItem`) listings on eBay.ca with business policies, package details and photos; writes a per-row results report |

`archive/` keeps the earlier iterations (Inventory API attempt, first exports, first upload versions) to show how the solution evolved.

## Results
- **Export: fully working.** Exported all 577 active listings (the first version stopped at 200 until I added pagination) and worked on other US and Canadian accounts.
- **Upload: partly working.** Listings were created and revised on eBay.ca, but a full hands-off migration was not reached. The blockers were marketplace rules, not code: US business policy IDs do not exist on eBay.ca, prices need USD→CAD conversion, and many categories require item specifics and identifiers (UPC) the catalogue did not have.

## What I learned
- eBay's two API families (Trading XML vs. REST Sell Inventory) and when each one fits; the Inventory API returned nothing for listings made outside it.
- Auth'n'Auth tokens, Production vs. Sandbox keys, pagination and rate-friendly batching.
- Cross-marketplace constraints matter more than the code: currency, site-specific policies, categories and identifiers.
- Working with AI as a coding partner: fast iterations, but every version still has to be tested against the live system.

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your own keys, then export them to the environment
python src/export_active_listings.py
```
Credentials come from environment variables only; nothing secret is stored in the code. `samples/` holds a made-up CSV showing the export format.

## Status
Historical project (2025). eBay is retiring the Trading API by June 30, 2027; a current version would move to the REST Sell Inventory, Account and Taxonomy APIs with OAuth.

Built with Python, requests, eBay Trading API (XML), CSV.
