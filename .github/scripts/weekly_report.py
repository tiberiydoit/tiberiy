"""Weekly site report: Google Analytics 4 + Microsoft Clarity -> Telegram."""
import datetime as dt
import json
import os
import sys

GA_PROPERTY = "570638148"
SITE = "tiberiy.online"


def http_json(url, data=None, headers=None):
    import requests
    if data is None:
        r = requests.get(url, headers=headers or {}, timeout=60)
    else:
        r = requests.post(url, json=data, headers=headers or {}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    return r.json()


# ---------- Google Analytics ----------
def ga_token():
    from google.oauth2 import service_account
    import google.auth.transport.requests as gr
    info = json.loads(os.environ["GA_KEY_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/analytics.readonly"])
    creds.refresh(gr.Request())
    return creds.token


def ga_report(token, body):
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{GA_PROPERTY}:runReport"
    return http_json(url, body, {"Authorization": f"Bearer {token}"})


def rows(resp):
    out = []
    for r in resp.get("rows", []):
        d = [x["value"] for x in r.get("dimensionValues", [])]
        m = [x["value"] for x in r.get("metricValues", [])]
        out.append((d, m))
    return out


# Periods: "week" = scheduled Monday report (last full 7 days),
# "today" = today so far, "7d" = last 7 days including today.
PERIODS = {
    "week": ({"startDate": "7daysAgo", "endDate": "yesterday"},
             {"startDate": "14daysAgo", "endDate": "8daysAgo"}, "мин. тижня", 3),
    "today": ({"startDate": "today", "endDate": "today"},
              {"startDate": "yesterday", "endDate": "yesterday"}, "вчора", 1),
    "7d": ({"startDate": "6daysAgo", "endDate": "today"},
           {"startDate": "13daysAgo", "endDate": "7daysAgo"}, "попер. 7 днів", 3),
}
WEEK, PREV, PREV_LABEL, CLARITY_DAYS = PERIODS["week"]


def set_period(mode):
    global WEEK, PREV, PREV_LABEL, CLARITY_DAYS
    WEEK, PREV, PREV_LABEL, CLARITY_DAYS = PERIODS[mode]


def ga_section():
    t = ga_token()
    lines = []

    tot = ga_report(t, {
        "dateRanges": [WEEK, PREV],
        "metrics": [{"name": "activeUsers"}, {"name": "sessions"},
                    {"name": "averageSessionDuration"}, {"name": "engagementRate"}],
    })
    cur = {"u": 0, "s": 0, "d": 0.0, "e": 0.0}
    prev = {"u": 0, "s": 0}
    for r in tot.get("rows", []):
        m = [x["value"] for x in r["metricValues"]]
        rng = r.get("dimensionValues", [{"value": "date_range_0"}])[0]["value"]
        if rng == "date_range_0":
            cur = {"u": int(m[0]), "s": int(m[1]), "d": float(m[2]), "e": float(m[3])}
        else:
            prev = {"u": int(m[0]), "s": int(m[1])}

    def delta(a, b):
        if not b:
            return ""
        p = round((a - b) / b * 100)
        return f" ({'+' if p >= 0 else ''}{p}% до {PREV_LABEL})"

    mins, secs = divmod(int(cur["d"]), 60)
    lines.append(f"👥 Відвідувачів: <b>{cur['u']}</b>{delta(cur['u'], prev['u'])}")
    lines.append(f"🔁 Візитів: {cur['s']}")
    lines.append(f"⏱ Середній візит: {mins} хв {secs} с")
    lines.append(f"🙌 Зацікавлені (не пішли одразу): {round(cur['e'] * 100)}%")

    ev = ga_report(t, {
        "dateRanges": [WEEK],
        "dimensions": [{"name": "eventName"}],
        "metrics": [{"name": "totalUsers"}, {"name": "eventCount"}],
        "limit": 200,
    })
    users = {d[0]: int(m[0]) for d, m in rows(ev)}

    def u(name):
        return users.get(name, 0)

    visitors = cur["u"] or u("page_view")

    def pct(n):
        return f" ({round(n / visitors * 100)}%)" if visitors else ""

    lines.append("")
    lines.append("<b>Воронка запису</b>")
    lines.append(f"Зайшли на сайт: {visitors}")
    lines.append(f"Відкрили запис: {u('booking_open')}{pct(u('booking_open'))}")
    lines.append(f"Вибрали час: {u('booking_time_selected')}{pct(u('booking_time_selected'))}")
    lines.append(f"✅ Записались: <b>{u('booking_scheduled')}</b>{pct(u('booking_scheduled'))}")

    lines.append("")
    lines.append("<b>Що робили на сайті</b>")
    lines.append(f"Почали квіз: {u('quiz_goal')} · дійшли до контакту: {u('quiz_contact')}")
    lines.append(f"Відкрили «Мою історію»: {u('story_open')} · увімкнули відео: {u('story_video_open')} · додивились: {u('story_video_end')}")
    lines.append(f"Збільшували результати клієнтів: {u('result_zoom')}")
    lines.append(f"Перейшли в бот з гайдами: {u('guides_bot')}")
    if u("anketa_done"):
        lines.append(f"Заповнили анкету наставництва: {u('anketa_done')}")

    src = ga_report(t, {
        "dateRanges": [WEEK],
        "dimensions": [{"name": "sessionSource"}],
        "metrics": [{"name": "activeUsers"}],
        "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}],
        "limit": 5,
    })
    names = {"(direct)": "пряме посилання / закладки", "l.instagram.com": "Instagram",
             "instagram.com": "Instagram", "ig": "Instagram", "t.me": "Telegram",
             "google": "Google", "m.facebook.com": "Facebook", "lm.facebook.com": "Facebook"}
    sr = rows(src)
    if sr:
        lines.append("")
        lines.append("<b>Звідки прийшли</b>")
        for d, m in sr:
            lines.append(f"• {names.get(d[0], d[0])}: {m[0]}")

    dev = ga_report(t, {
        "dateRanges": [WEEK],
        "dimensions": [{"name": "deviceCategory"}],
        "metrics": [{"name": "activeUsers"}],
    })
    dn = {"mobile": "телефон", "desktop": "комп'ютер", "tablet": "планшет"}
    dr = rows(dev)
    if dr:
        lines.append("📱 " + ", ".join(f"{dn.get(d[0], d[0])}: {m[0]}" for d, m in dr))
    return lines


# ---------- Clarity ----------
def clarity_section():
    url = f"https://www.clarity.ms/export-data/api/v1/project-live-insights?numOfDays={CLARITY_DAYS}"
    import time
    import requests
    hdr = {"Authorization": "Bearer " + os.environ["CLARITY_TOKEN"].strip(),
           "Accept": "application/json", "User-Agent": "weekly-report/1.0"}
    data, last = None, None
    for attempt in range(3):
        try:
            r = requests.get(url, headers=hdr, timeout=(15, 150))
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            data = r.json()
            break
        except requests.exceptions.RequestException as e:
            last = e
            time.sleep(20)
    if data is None:
        raise RuntimeError(f"Clarity не відповів: {last}")
    by = {x["metricName"]: x.get("information", []) for x in data}

    def first(name):
        v = by.get(name) or [{}]
        return v[0] if v else {}

    span = "сьогодні" if CLARITY_DAYS == 1 else f"останні {CLARITY_DAYS} дні"
    lines = ["", f"<b>Поведінка за {span} (Clarity)</b>"]
    tr = first("Traffic")
    lines.append(f"Візитів: {tr.get('totalSessionCount') or 0}, людей: {tr.get('distinctUserCount') or 0}")
    sd = first("ScrollDepth").get("averageScrollDepth")
    if sd is not None:
        lines.append(f"📜 Гортають у середньому до {round(float(sd))}% сторінки")
    et = first("EngagementTime")
    if et.get("activeTime") is not None:
        lines.append(f"⏱ Активний час на сайті: {int(float(et['activeTime']))} с")
    for key, label in (("RageClickCount", "😤 «Злі» кліки (клацають кілька разів, бо не працює)"),
                       ("DeadClickCount", "🖱 Кліки в місця, що не реагують"),
                       ("QuickbackClick", "↩️ Швидко повернулись назад"),
                       ("ScriptErrorCount", "⚠️ Помилки на сторінці")):
        p = first(key).get("sessionsWithMetricPercentage")
        if p:
            lines.append(f"{label}: {round(float(p))}% візитів")
    return lines


BTN_TODAY = "📊 Звіт за сьогодні"
BTN_7D = "📅 Звіт за 7 днів"
KEYBOARD = {"keyboard": [[{"text": BTN_TODAY}, {"text": BTN_7D}]], "resize_keyboard": True,
            "is_persistent": True}


def send(text):
    import requests
    tok = os.environ["TG_TOKEN"].strip()
    chat = os.environ["TG_CHAT_ID"].strip()
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=30, data={
        "chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": "true",
        "reply_markup": json.dumps(KEYBOARD, ensure_ascii=False)})
    if r.status_code >= 400:
        raise RuntimeError(f"Telegram HTTP {r.status_code}: {r.text[:200]}")


def build_report(mode="week"):
    """Return (text, errors) for the given period."""
    set_period(mode)
    today = dt.date.today()
    if mode == "week":
        start, end = today - dt.timedelta(days=7), today - dt.timedelta(days=1)
        head = f"тиждень {start:%d.%m}–{end:%d.%m}"
    elif mode == "today":
        head = f"сьогодні, {today:%d.%m} (на цю хвилину)"
    else:
        start = today - dt.timedelta(days=6)
        head = f"7 днів {start:%d.%m}–{today:%d.%m}"
    parts = [f"📊 <b>{SITE}</b> · {head}", ""]
    errors = []
    try:
        parts += ga_section()
    except Exception as e:  # noqa: BLE001
        if "403" in str(e):
            parts += ["ℹ️ Google Analytics ще підключається: цифри відвідувачів і воронки з'являться в наступних звітах."]
        else:
            errors.append(f"Google Analytics: {e}")
    try:
        parts += clarity_section()
    except Exception as e:  # noqa: BLE001
        errors.append(f"Clarity: {e}")
    parts += ["", "Записи візитів: clarity.microsoft.com · Деталі: analytics.google.com"]
    if errors:
        parts += ["", "⚠️ Не вдалося отримати:"] + [f"• {x}"[:300] for x in errors]
    return "\n".join(parts), errors


def main():
    mode = os.environ.get("REPORT_MODE", "week")
    text, errors = build_report(mode)
    if os.environ.get("DRY_RUN"):
        print(text)
    else:
        send(text)
    for x in errors:
        print("ERROR:", x[:300])
    if len(errors) == 2:
        sys.exit(1)


if __name__ == "__main__":
    main()
