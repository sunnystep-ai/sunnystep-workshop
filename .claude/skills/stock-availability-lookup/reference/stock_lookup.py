#!/usr/bin/env python3
"""Live stock/size availability lookup against Shopline (SG + MY stores).

Answers "is X available in size Y at store Z" with real per-store inventory,
instead of "let me check and get back to you."

Usage:
    python3 tools/stock_lookup.py --product "Balance Oxford" --size 39
    python3 tools/stock_lookup.py --product "Balance Oxford" --size 39 --colour "Rose Suede"
    python3 tools/stock_lookup.py --product "Balance Oxford" --size 39 --store "ION Orchard"
    python3 tools/stock_lookup.py --product "Balance Oxford" --size 39 --store my

Programmatic:
    from tools.stock_lookup import lookup_stock
    result = lookup_stock(product="Balance Oxford", size="39")
"""
import os, sys, json, argparse

from order_lookup import _get, _clean  # reuse the same env/auth/store config

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# Internal/non-retail locations — never surface these in a customer-facing answer.
NON_RETAIL_KEYWORDS = ("warehouse", "hq office", "event", "defective", "online sales",
                        "default location", "nuh", "cant use")

_LOCATIONS_CACHE = {}


def _locations(store):
    if store not in _LOCATIONS_CACHE:
        d = _get(store, "locations.json")
        _LOCATIONS_CACHE[store] = {l["id"]: l["name"] for l in d.get("locations", [])}
    return _LOCATIONS_CACHE[store]


def _is_retail(name):
    n = (name or "").lower()
    return not any(k in n for k in NON_RETAIL_KEYWORDS)


def find_products(query, store="sg", max_pages=5):
    """Client-side title search — Shopline's search endpoint has no server-side
    title filter (per shopline_api_guide.md)."""
    q = query.lower()
    matches = []
    for page in range(1, max_pages + 1):
        d = _get(store, "products/search.json", {"limit": 100, "page": page})
        prods = d.get("products", [])
        if not prods:
            break
        for p in prods:
            if q in (p.get("title") or "").lower():
                matches.append(p)
        if len(prods) < 100:
            break
    return matches


def lookup_stock(product, size=None, colour=None, store="sg", store_name_filter=None, retail_only=True):
    """Returns {found, product_title, variant, per_store: [{store, available}], total_available}
    or {found: False, candidates: [...]} if no exact product match."""
    matches = find_products(product, store=store)
    if not matches:
        return {"found": False, "reason": "no_product_match", "query": product, "store": store}

    # Prefer an exact (case-insensitive) title match over a substring match
    # (so "Balance Oxford" doesn't accidentally resolve to "Balance Oxford (SALE)").
    exact = [p for p in matches if p.get("title", "").lower() == product.lower()]
    chosen = exact[0] if exact else matches[0]
    other_titles = sorted({p.get("title") for p in matches if p is not chosen})

    variants = chosen.get("variants") or []
    candidates = variants
    if size is not None:
        candidates = [v for v in candidates if str(v.get("option2") or v.get("option1") or "").strip() == str(size).strip()
                      or str(size).strip() in (v.get("title") or "")]
    if colour is not None:
        candidates = [v for v in candidates if colour.lower() in (v.get("title") or "").lower()]

    if not candidates:
        avail_sizes = sorted({v.get("option2") or v.get("title") for v in variants})
        return {"found": False, "reason": "no_variant_match", "product_title": chosen.get("title"),
                "requested_size": size, "requested_colour": colour, "available_variants": avail_sizes}
    if len(candidates) > 1:
        return {"found": False, "reason": "ambiguous_variant", "product_title": chosen.get("title"),
                "matches": [v.get("title") for v in candidates],
                "note": "Give both size and colour to disambiguate."}

    variant = candidates[0]
    inv_item_id = variant.get("inventory_item_id")
    locs = _locations(store)
    inv = _get(store, "inventory_levels.json", {"inventory_item_ids": inv_item_id})

    per_store = []
    for lvl in inv.get("inventory_levels", []):
        name = locs.get(lvl.get("location_id"), lvl.get("location_id"))
        if retail_only and not _is_retail(name):
            continue
        if store_name_filter and store_name_filter.lower() not in name.lower():
            continue
        available = lvl.get("available") or 0
        if available > 0 or not retail_only:
            per_store.append({"store": name, "available": available})

    per_store.sort(key=lambda x: -x["available"])
    return {
        "found": True,
        "store": store,
        "product_title": chosen.get("title"),
        "variant_title": variant.get("title"),
        "sku": variant.get("sku"),
        "per_store": per_store,
        "total_available": sum(s["available"] for s in per_store),
        "other_matching_products": other_titles or None,
    }


def lookup_stock_both_stores(product, size=None, colour=None, store_name_filter=None):
    r = lookup_stock(product, size, colour, store="sg", store_name_filter=store_name_filter)
    if r.get("found") and r.get("total_available", 0) > 0:
        return r
    r_my = lookup_stock(product, size, colour, store="my", store_name_filter=store_name_filter)
    if r_my.get("found") and r_my.get("total_available", 0) > 0:
        return r_my
    return r if r.get("found") else r_my


def format_for_customer(result):
    if not result.get("found"):
        reason = result.get("reason")
        if reason == "no_product_match":
            return f"Couldn't find a product matching \"{result['query']}\" — worth double-checking the model name."
        if reason == "no_variant_match":
            return (f"{result['product_title']}: no exact match for size {result.get('requested_size')}"
                    f"{' / ' + result['requested_colour'] if result.get('requested_colour') else ''}. "
                    f"Available options: {', '.join(str(s) for s in result['available_variants'])}")
        if reason == "ambiguous_variant":
            return f"{result['product_title']}: multiple matches ({', '.join(result['matches'])}) — {result['note']}"
        return "Not found."

    if not result["per_store"]:
        return f"{result['product_title']} ({result['variant_title']}) — currently out of stock at all retail stores."

    lines = [f"{result['product_title']} ({result['variant_title']}) — in stock at:"]
    for s in result["per_store"]:
        lines.append(f"  • {s['store']}: {s['available']} pair(s)")
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--product", required=True)
    p.add_argument("--size")
    p.add_argument("--colour")
    p.add_argument("--store-name", help="filter to a single store name, e.g. 'ION Orchard'")
    p.add_argument("--store", choices=["sg", "my", "both"], default="both")
    p.add_argument("--include-internal", action="store_true", help="include warehouse/HQ/etc locations")
    args = p.parse_args()

    kwargs = dict(product=args.product, size=args.size, colour=args.colour, store_name_filter=args.store_name)
    if args.store == "both":
        result = lookup_stock_both_stores(**kwargs)
    else:
        result = lookup_stock(**kwargs, store=args.store, retail_only=not args.include_internal)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print()
    print("--- customer-facing ---")
    print(format_for_customer(result))
