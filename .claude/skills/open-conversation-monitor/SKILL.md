# open-conversation-monitor

Flags Zaapi (Sunnystep's CS inbox) conversations sitting unanswered past
6/24/48h thresholds, plus drafts that were written but never actually sent.
Use this to catch customers falling through the cracks *before* it becomes
a public complaint or bad review — not after.

## Why this exists

A real case: a customer left a 1-star Judge.me review saying she'd emailed
and WhatsApp'd for over a week with no reply. Nobody caught it until it went
public. This skill is the fix — a standing sweep that surfaces stale
conversations proactively.

## What it does

- Wraps the existing `zaapi-poll.js` conversations API client (already
  working — no browser automation needed, Zaapi has a real REST API at
  `api.zaapi.co`)
- Buckets open conversations by how long they've sat unanswered: 🟡 6h+,
  🟠 24h+, 🔴 48h+
- Separately flags **pending drafts** — replies that were written but never
  sent, which is the same failure mode as no reply at all
- Excludes the `gmail` channel — in this deployment it only carries
  Lark calendar-sync/notification noise, not real customer email (Gmail
  customer email already has its own separate workflow)
- Optionally posts the summary to a Lark chat

## ⚠️ Known limitation — read before relying on this

`zaapi-poll.js` dedupes against a local `processedIds` state file. A
conversation that was marked "handled" in the past (skipped, or a draft
made) but where the customer never actually got a *real* reply will **not**
resurface here — it only catches conversations the state file still
considers open. This monitor catches *future* cases like the one above; it
won't retroactively find ones already marked processed. Cross-check public
reviews / direct complaints for those.

## Setup required

Needs `zaapi-poll.js` (and its sibling scripts) plus a `state/zaapi-creds.json`
(Zaapi email + password, used to mint an access token) reachable at the
paths this script expects relative to itself: `../env` for Lark credentials,
and `zaapi-poll.js` in the same directory. **Never commit `zaapi-creds.json`
or any `.env`/`env` file to this repo** — they hold live credentials.

Lark credentials (for the optional `--live` posting) are read from an `env`
file, not hardcoded:
```
LARK_APP_ID=<app id>
LARK_APP_SECRET=<app secret>
LARK_CHAT_SOCIAL_MEDIA=<chat id to post the summary to>
```

## Usage

```
python3 reference/open-conversation-monitor.py                 # dry run, prints only
python3 reference/open-conversation-monitor.py --hours 168      # widen the scan window
python3 reference/open-conversation-monitor.py --live           # also posts the summary to Lark
```

## Job Routing

| Situation | What to do |
|---|---|
| Anything in the 🔴 48h+ bucket | Treat as urgent — this is exactly the failure mode that produced a public 1-star review before |
| Pending draft section has entries | Someone wrote a reply and it never got sent — check why, not just re-draft |
| Want a standing safety net, not a one-off check | Schedule this (cron/launchd) rather than running it manually |
