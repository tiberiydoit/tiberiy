"""Check the Telegram bot for button presses and answer with a report.

Runs every few minutes from GitHub Actions. Only messages from TG_CHAT_ID count.
"""
import os
import requests

import weekly_report as wr

TOK = os.environ["TG_TOKEN"].strip()
CHAT = os.environ["TG_CHAT_ID"].strip()
API = f"https://api.telegram.org/bot{TOK}"


def main():
    r = requests.get(f"{API}/getUpdates", params={"timeout": 0, "allowed_updates": '["message"]'}, timeout=30)
    r.raise_for_status()
    updates = r.json().get("result", [])
    if not updates:
        print("no updates")
        return
    # acknowledge everything we have seen, so it is not handled twice
    requests.get(f"{API}/getUpdates", params={"offset": updates[-1]["update_id"] + 1, "timeout": 0}, timeout=30)

    want = None
    for u in updates:
        msg = u.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != CHAT:
            continue
        t = (msg.get("text") or "").lower()
        if "сьогодн" in t or t.startswith("/today"):
            want = "today"
        elif "7" in t or "тиж" in t or t.startswith("/week"):
            want = "7d"
        elif t.startswith("/start") or "звіт" in t or t.startswith("/report"):
            want = want or "today"
    if not want:
        print("nothing requested")
        return
    print("report requested:", want)
    text, errors = wr.build_report(want)
    wr.send(text)
    for x in errors:
        print("ERROR:", x[:300])


if __name__ == "__main__":
    main()
