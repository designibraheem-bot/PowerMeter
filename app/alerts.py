"""التنبيهات: إشعار ويندوز + تيليجرام (اختياري)، ميزانية يومية/شهرية، سحب عالي، ملخص يومي."""
import base64
import datetime as dtm
import subprocess
import threading
import urllib.parse
import urllib.request

import accounting as acc
import analytics
from config import cfg, price

NO_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HIGH_WINDOW = 300           # متوسط آخر 5 دقائق
HIGH_COOLDOWN = 1800        # ما نكرر تنبيه السحب العالي قبل نص ساعة


notifier = None                 # أيقونة الساعة (tray.py) لما تكون شغّالة: إشعار بدون تشغيل PowerShell


def toast(title, text):
    """إشعار ويندوز مع صوت (يظهر حتى لو المتصفح مسكّر)."""
    if notifier:
        try:
            if notifier(title, text):
                return
        except Exception as e:
            print("notify error:", type(e).__name__)

    def esc(s):
        return s.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;Add-Type -AssemblyName System.Drawing;"
        "$n=New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
        "[System.Media.SystemSounds]::Exclamation.Play();"
        f"$n.ShowBalloonTip(15000,'{esc(title)}','{esc(text)}',[System.Windows.Forms.ToolTipIcon]::Info);"
        "Start-Sleep 16;$n.Dispose()"
    )
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-EncodedCommand", enc],
                         creationflags=NO_FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("toast error:", type(e).__name__)


def telegram(text):
    """يرسل رسالة لتيليجرام إذا الإعدادات مضبوطة. يرجع True إذا بدأ الإرسال."""
    tg = cfg["telegram"]
    if not (tg["token"] and tg["chat_id"]):
        return False

    def run():
        try:
            data = urllib.parse.urlencode({"chat_id": tg["chat_id"], "text": text}).encode()
            urllib.request.urlopen(urllib.request.Request(
                f"https://api.telegram.org/bot{tg['token']}/sendMessage", data=data), timeout=10)
        except Exception as e:             # نطبع نوع الخطأ فقط: الرسالة ممكن تحتوي المفتاح
            print("telegram error:", type(e).__name__)
    threading.Thread(target=run, daemon=True).start()
    return True


def send(title, text):
    toast(title, text)
    telegram(f"{title}\n{text}")


def _budget_alerts(now, flags):
    out = []
    cur = cfg["currency"]
    hrs = acc.hours_snapshot()
    for scope, budget, prefix, cost in (
            ("اليوم", float(cfg["daily_budget"]), now.strftime("%Y-%m-%d"), None),
            ("الشهر", float(cfg["monthly_budget"]), now.strftime("%Y-%m"), analytics.tier_cost)):
        if budget <= 0:
            continue
        key = ("d", "m")[scope == "الشهر"]
        if flags.get(key) != prefix:                         # يوم/شهر جديد: نصفّر الأعلام
            flags.update({key: prefix, key + "80": False, key + "100": False})
        wh = analytics.period_wh(prefix, hrs)
        spent = cost(wh / 1000) if cost else wh / 1000 * price()
        for pct, flag in ((100, key + "100"), (80, key + "80")):
            if spent >= budget * pct / 100 and not flags[flag]:
                flags[key + "80"] = True
                flags[flag] = True
                out.append((f"ميزانية {scope}", f"صرفت {spent:.2f} {cur} من {budget:.2f} {cur} ({pct}%)"))
                break
    return out


def _high_draw_alert(now_ts, flags, top_app):
    limit = float(cfg["high_watts"])
    if limit <= 0 or now_ts < flags.get("high_until", 0):
        return []
    with acc.lock:
        pts = [w for t, w in acc.recent if t >= now_ts - HIGH_WINDOW]
    if len(pts) < 60 or sum(pts) / len(pts) <= limit:      # لازم بيانات دقيقتين على الأقل
        return []
    flags["high_until"] = now_ts + HIGH_COOLDOWN
    who = f" — أعلى برنامج: {top_app}" if top_app else ""
    return [("سحب عالي", f"متوسط آخر 5 دقائق {sum(pts) / len(pts):.0f} واط (الحد {limit:.0f}){who}")]


def check_periodic(now=None, top_app=None):
    """يُستدعى كل ~15 ثانية: ميزانيات + سحب عالي. يرسل التنبيهات ويرجعها."""
    now = now or dtm.datetime.now()
    with acc.lock:
        flags = acc.calib["alerts"]
        found = _budget_alerts(now, flags) + _high_draw_alert(now.timestamp(), flags, top_app)
    for title, text in found:
        send(title, text)
    return found


def maybe_daily_summary(apps_today_fn, now=None):
    """ملخص يومي على تيليجرام (بس إذا مفعّل) بعد الوقت المحدد، مرة باليوم."""
    now = now or dtm.datetime.now()
    tg = cfg["telegram"]
    if not (tg["token"] and tg["chat_id"]):
        return False
    with acc.lock:
        flags = acc.calib["alerts"]
        today = now.strftime("%Y-%m-%d")
        if now.strftime("%H:%M") < tg["daily_at"] or flags.get("summary_day") == today:
            return False
        flags["summary_day"] = today
    telegram(analytics.summary_text(apps_today_fn(), now))
    return True
