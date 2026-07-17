#!/usr/bin/env python3
"""Order + tracking lookup against Shopline (SG + MY stores).

Answers "where is my order" with the real order status and tracking info,
instead of a placeholder "let me check and get back to you."

Usage:
    python3 tools/order_lookup.py --order 106383
    python3 tools/order_lookup.py --email customer@email.com
    python3 tools/order_lookup.py --phone 85228036
    python3 tools/order_lookup.py --order 106383 --store my   # MY store instead of SG

Programmatic:
    from tools.order_lookup import lookup_order
    result = lookup_order(order_number="106383")
"""
import os, sys, json, argparse, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(HERE, ".env")


def _env():
    env = {}
    for line in open(ENV_PATH):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


ENV = _env()

STORES = {
    "sg": {
        "url": ENV.get("SHOPLINE_STORE_URL", "https://sunnystep.myshopline.com"),
        "token": ENV.get("SHOPLINE_ACCESS_TOKEN", ""),
    },
    "my": {
        "url": ENV.get("SHOPLINE_MY_STORE_URL", "https://sunnystepmy.myshopline.com"),
        "token": ENV.get("SHOPLINE_MY_ACCESS_TOKEN", ""),
    },
}
API_VERSION = ENV.get("SHOPLINE_API_VERSION", "v20260901")

# From knowledge/shopline_api_guide.md — SG store locations.
LOCATION_NAMES = {
    "5865050260003101895": "ION Orchard",
    "5864830361855095228": "VivoCity",
    "7175211961331530934": "Causeway Point",
    "5864830428460621090": "Jurong Point",
    "5865050277317188812": "NEX",
    "5865050201836495203": "Bugis Junction",
    "6059065582442803050": "Westgate",
    "5865050285538025846": "Tampines Mall",
    "6059063994210850763": "Suntec City",
    "6244689029083438751": "Chinatown Point",
    "6566143943179531633": "Pasir Ris Mall",
    "5865050243813089642": "Square 2",
    "5865067145130176948": "TANGS",
    "6488609320174625327": "T4 (Changi)",
    "6835719475414463970": "Warehouse",
}


def _get(store, path, params=None):
    cfg = STORES[store]
    url = f"{cfg['url']}/admin/openapi/{API_VERSION}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {cfg['token']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _clean(v):
    """Shopline returns the literal string "null" for some unset fields
    instead of JSON null — normalize both to None."""
    return None if v in (None, "null", "") else v


def _extract_tracking(order):
    out = []
    for f in order.get("fulfillments", []) or []:
        line_items = f.get("line_items") or []
        location_id = str((line_items[0].get("location_id") if line_items else None) or "")
        out.append({
            "tracking_number": _clean(f.get("tracking_number")),
            "tracking_url": _clean(f.get("tracking_url")),
            "carrier": _clean(f.get("tracking_company")),
            "shipment_status": _clean(f.get("shipment_status")),
            "fulfilled_at": f.get("updated_at") or f.get("created_at"),
            "location_id": location_id or None,
            "location_name": LOCATION_NAMES.get(location_id),
        })
    return out


def lookup_order(order_number=None, email=None, phone=None, store="sg"):
    """Returns a dict: {found, order_number, order_id, financial_status,
    fulfillment_status, created_at, line_items, tracking: [...], raw}
    or {found: False} if nothing matches in that store."""
    params = {"status": "any", "limit": 10}
    if order_number:
        # Shopline order "name" is usually prefixed with # — try both forms.
        params["name"] = order_number if order_number.startswith("#") else f"#{order_number}"
    elif email:
        params["email"] = email
    elif phone:
        params["phone"] = phone
    else:
        raise ValueError("Provide order_number, email, or phone")

    data = _get(store, "orders.json", params)
    orders = data.get("orders", [])
    if not orders and order_number and not order_number.startswith("#"):
        # retry without the # in case the store doesn't prefix names
        params["name"] = order_number
        data = _get(store, "orders.json", params)
        orders = data.get("orders", [])

    if not orders:
        return {"found": False, "store": store}

    results = []
    for o in orders:
        results.append({
            "found": True,
            "store": store,
            "order_number": o.get("name"),
            "order_id": o.get("id"),
            "email": o.get("email"),
            "phone": o.get("phone"),
            "financial_status": o.get("financial_status"),
            "fulfillment_status": _clean(o.get("fulfillment_status")) or "unfulfilled",
            "created_at": o.get("created_at"),
            "total_price": o.get("total_price"),
            "line_items": [
                {"title": li.get("title"), "variant": li.get("variant_title"), "quantity": li.get("quantity")}
                for li in (o.get("line_items") or [])
            ],
            "tracking": _extract_tracking(o),
            "cancel_reason": o.get("cancel_reason"),
        })
    return results[0] if len(results) == 1 else {"found": True, "store": store, "multiple": results}


def lookup_order_both_stores(order_number=None, email=None, phone=None):
    """Try SG first, then MY, if not found — since CS doesn't always know which store."""
    r = lookup_order(order_number, email, phone, store="sg")
    if r.get("found"):
        return r
    return lookup_order(order_number, email, phone, store="my")


def format_for_customer(result):
    """Human-readable WISMO answer, ready to paste into a reply."""
    if not result.get("found"):
        return "No order found matching that reference — worth double-checking the order number/email/phone."
    items = ", ".join(f"{li['title']} ({li['variant']}) x{li['quantity']}" for li in result["line_items"]) or "(no line items)"
    lines = [f"Order {result['order_number']} — {items}",
             f"Payment: {result['financial_status']} · Fulfillment: {result['fulfillment_status']}"]
    if result["tracking"]:
        for t in result["tracking"]:
            if t["tracking_number"]:
                lines.append(f"Tracking: {t['tracking_number']} ({t['carrier'] or 'carrier n/a'}) — "
                              f"{t['shipment_status'] or 'status n/a'} — {t['tracking_url'] or 'no link'}")
            elif t["location_name"]:
                lines.append(f"Fulfilled via in-store collection at {t['location_name']} (as of {t['fulfilled_at']}) — no courier tracking.")
            else:
                lines.append(f"Fulfilled as of {t['fulfilled_at']}, but no tracking number on file.")
    else:
        lines.append("No tracking number yet — order hasn't been fulfilled/shipped.")
    if result.get("cancel_reason"):
        lines.append(f"⚠️ Order was cancelled: {result['cancel_reason']}")
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--order")
    p.add_argument("--email")
    p.add_argument("--phone")
    p.add_argument("--store", choices=["sg", "my", "both"], default="both")
    args = p.parse_args()

    if args.store == "both":
        result = lookup_order_both_stores(args.order, args.email, args.phone)
    else:
        result = lookup_order(args.order, args.email, args.phone, store=args.store)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    print()
    print("--- customer-facing ---")
    print(format_for_customer(result) if not result.get("multiple") else f"{len(result['multiple'])} orders matched — narrow down with --order.")
