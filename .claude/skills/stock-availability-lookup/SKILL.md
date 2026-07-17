# stock-availability-lookup

Live per-store stock/size availability against Sunnystep's Shopline stores
(SG + MY). Answers "is X available in size Y at store Z" with real inventory,
instead of "let me check and get back to you." Use whenever a customer asks
about size/colour availability, whether a store has stock, or where to find
a specific pair.

## What it does

- Client-side title search across the product catalog (Shopline's search
  endpoint has no server-side title filter, so this fetches and filters —
  the catalog is small, ~240 products, so this is fast)
- Matches the requested size (and colour, if given) to a specific variant
- Returns real-time per-store inventory, filtered to actual **retail**
  locations only — excludes Warehouse, HQ Office, Defective Shoes, Online
  Sales, Event, and other internal/non-customer-facing locations
- Falls back from SG → MY store automatically if not found/in stock in SG
- Asks for disambiguation (not a guess) when a size matches multiple
  colours, or lists the sizes that ARE available when the requested one
  isn't carried

## Setup required

Reads Shopline credentials from `.env` — same requirements as
`order-tracking-lookup` (see that skill's SKILL.md). No credentials are
embedded in the script.

## Usage

```
python3 reference/stock_lookup.py --product "Balance Oxford" --size 39
python3 reference/stock_lookup.py --product "Balance Oxford" --size 39 --colour "Olive Suede"
python3 reference/stock_lookup.py --product "Balance Oxford" --size 39 --store-name "ION Orchard"
```

Programmatic:
```python
from stock_lookup import lookup_stock_both_stores, format_for_customer
result = lookup_stock_both_stores(product="Balance Oxford", size="39", colour="Olive Suede")
print(format_for_customer(result))
```

## Job Routing

| Situation | What to do |
|---|---|
| Size matches multiple colours | `reason: ambiguous_variant` — ask the customer which colour, don't guess |
| Requested size not carried at all | `reason: no_variant_match` — tell them exactly which sizes ARE available |
| Product name doesn't match anything | `reason: no_product_match` — double-check the model name with the customer |
| In stock in MY but not SG (or vice versa) | Surface this explicitly — it changes what you can promise (e.g. no local pickup) |
| Zero stock everywhere | Say so plainly — don't imply it's coming back without checking restock info separately |
