#!/usr/bin/env python3
"""Open-conversation SLA monitor — flags Zaapi conversations sitting unanswered
past 6/24/48h thresholds, and pending drafts that were made but never sent.

Wraps the existing zaapi-poll.js (already-working Zaapi conversations API
client). "gmail" channel entries are excluded — Zaapi's Gmail sync here only
carries Lark calendar-invite/notification noise, not real customer email
(Gmail customer email has its own separate workflow already).

KNOWN LIMITATION: zaapi-poll.js dedupes against drafter-state.json's
processedIds. A thread marked "processed" (skipped/handled) in the past but
where the customer never actually got a real reply will NOT resurface here —
this only catches conversations the state file still considers open. Cross-
check against Judge.me reviews / direct customer complaints for cases that
slipped through that gap (e.g. the Jan Ong review).

Usage:
    python3 open-conversation-monitor.py                  # dry run, prints only
    python3 open-conversation-monitor.py --hours 168       # widen the scan window
    python3 open-conversation-monitor.py --live            # also posts a Lark summary
"""
import os, sys, json, subprocess, argparse
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(os.path.dirname(HERE), "env")  # ../env relative to scripts/


def _load_env():
    env = {}
    if os.path.exists(ENV_PATH):
        for line in open(ENV_PATH):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


_ENV = _load_env()
LARK_APP_ID = _ENV.get("LARK_APP_ID", "")
LARK_APP_SECRET = _ENV.get("LARK_APP_SECRET", "")
LARK_CHAT = _ENV.get("LARK_CHAT_SOCIAL_MEDIA") or "oc_3ceb3b08254aad15c58fc39f66dbda34"  # Gmail + Reviews group

EXCLUDED_CHANNELS = {"gmail"}  # calendar/notification noise, not real CS here

TIERS = [(48, "🔴 urgent (48h+)"), (24, "🟠 flagged (24h+)"), (6, "🟡 watch (6h+)")]


def run_poll(hours):
    out = subprocess.run(["node", os.path.join(HERE, "zaapi-poll.js"), "--hours", str(hours)],
                          capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"zaapi-poll.js failed: {out.stderr[:300]}")
    return json.loads(out.stdout)


def age_hours(iso_ts):
    dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - dt).total_seconds() / 3600


def tier_for(hours):
    for threshold, label in TIERS:
        if hours >= threshold:
            return label
    return None  # under 6h — not flagged yet


def bucket(conversations):
    buckets = {label: [] for _, label in TIERS}
    for c in conversations:
        if c["channel"] in EXCLUDED_CHANNELS:
            continue
        hrs = age_hours(c["lastMsgAt"])
        label = tier_for(hrs)
        if label:
            c["_age_hours"] = round(hrs, 1)
            buckets[label].append(c)
    return buckets


def lark_token():
    req = json.dumps({"app_id": LARK_APP_ID, "app_secret": LARK_APP_SECRET}).encode()
    import urllib.request
    r = urllib.request.Request("https://open.larksuite.com/open-apis/auth/v3/tenant_access_token/internal",
                                data=req, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.load(resp)["tenant_access_token"]


def post_lark_summary(text):
    import urllib.request
    tok = lark_token()
    body = json.dumps({"receive_id": LARK_CHAT, "msg_type": "text", "content": json.dumps({"text": text})}).encode()
    r = urllib.request.Request("https://open.larksuite.com/open-apis/im/v1/messages?receive_id_type=chat_id",
                                data=body, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                                method="POST")
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.load(resp).get("code")


def build_summary(buckets, pending_drafts, hours):
    today = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")
    lines = [f"Open-conversation monitor — {today} (scanned last {hours}h)"]
    total_flagged = sum(len(v) for v in buckets.values())
    if total_flagged == 0 and not pending_drafts:
        lines.append("Nothing unanswered past 6h. ✅")
        return "\n".join(lines)

    for label in [l for _, l in TIERS]:
        items = buckets[label]
        if not items:
            continue
        lines.append(f"\n{label} — {len(items)}")
        for c in sorted(items, key=lambda x: -x["_age_hours"]):
            snippet = (c.get("lastMsgSnippet") or "").replace("\n", " ")[:90]
            lines.append(f"  • [{c['channel']}] {c['name']} — {c['_age_hours']}h ago — \"{snippet}\"")

    if pending_drafts:
        lines.append(f"\n📝 Pending drafts never sent — {len(pending_drafts)}")
        for c in pending_drafts:
            lines.append(f"  • [{c['channel']}] {c['name']} — drafted {c.get('draft', {}).get('draftedAt', '?')}")

    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=int, default=48)
    p.add_argument("--live", action="store_true")
    args = p.parse_args()

    data = run_poll(args.hours)
    buckets = bucket(data.get("newConversations", []))
    pending = [c for c in data.get("pendingDrafts", []) if c["channel"] not in EXCLUDED_CHANNELS]

    summary = build_summary(buckets, pending, args.hours)
    print(summary)

    if args.live:
        code = post_lark_summary(summary)
        print(f"\n(posted to Lark, code={code})")


if __name__ == "__main__":
    main()
