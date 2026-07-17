# order-tracking-lookup

Real order + tracking status lookup against Sunnystep's Shopline stores (SG +
MY). Answers "where is my order" with the actual order status, instead of a
placeholder like "let me check and get back to you." Use whenever a customer
asks about order status, delivery, tracking, or "did my order ship."

## What it does

- Searches an order by order number, email, or phone across both the SG
  (`sunnystep.myshopline.com`) and MY (`sunnystepmy.myshopline.com`) stores
- Returns payment status, fulfillment status, line items, and tracking
- Distinguishes **courier shipment** (tracking number + carrier) from
  **in-store pickup** (fulfilled at a named store location, no courier
  tracking — this is normal, not missing data) so a reply doesn't wrongly
  imply something went wrong
- Produces a ready-to-paste customer-facing summary

## Setup required

The script reads Shopline credentials from a `.env` file — it does **not**
embed any credentials itself. You need, at minimum:

```
SHOPLINE_STORE_URL=https://sunnystep.myshopline.com
SHOPLINE_API_VERSION=v20260901
SHOPLINE_ACCESS_TOKEN=<token>
SHOPLINE_MY_STORE_URL=https://sunnystepmy.myshopline.com
SHOPLINE_MY_ACCESS_TOKEN=<token>
```

Place `reference/order_lookup.py` next to (or reachable from) a `.env` file
with the above, or point `ENV_PATH` in the script at your actual `.env`
location. Get Shopline Admin API credentials from the Shopline admin's app
settings — never commit real tokens to this repo.

## Usage

```
python3 reference/order_lookup.py --order 111266
python3 reference/order_lookup.py --email customer@email.com
python3 reference/order_lookup.py --phone 85228036 --store my
```

Programmatic:
```python
from order_lookup import lookup_order_both_stores, format_for_customer
result = lookup_order_both_stores(order_number="111266")
print(format_for_customer(result))
```

## Job Routing

| Situation | What to do |
|---|---|
| Customer gives an order number | `lookup_order(order_number=...)` — try SG first, fall back to MY |
| Customer gives only email/phone | Same function with `email=` / `phone=` — may return multiple orders |
| No tracking number but `fulfillment_status: fulfilled` | Check `tracking[].location_name` — it's an in-store pickup, not a delivery failure |
| Order not found in either store | Say so plainly, ask the customer to double check the reference — don't guess |
