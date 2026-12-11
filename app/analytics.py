"""تحليلات فوق سجل الساعات: أيام، خريطة حرارية، مقارنة، توقّع الفاتورة، صحة البطارية."""
import calendar
import datetime as dtm
import os
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET

import accounting as acc
from config import cfg, price

NO_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DAY = "%Y-%m-%d"


def tier_cost(kwh):
    """تكلفة الشهر بالشرائح (إن كانت معرّفة في config.json) وإلا سعر ثابت."""
    tiers = cfg.get("tiers") or []
    if not tiers:
        return kwh * price()
    cost, prev, rate = 0.0, 0.0, price()
    for t in tiers:
        upto, rate = t.get("upto_kwh"), float(t["price"])
        if upto is None or kwh <= float(upto):
            return cost + (kwh - prev) * rate
        cost += (float(upto) - prev) * rate
        prev = float(upto)
    return cost + (kwh - prev) * rate           # فوق آخر شريحة


def period_wh(prefix, hrs=None):
    hrs = hrs if hrs is not None else acc.hours_snapshot()
    return sum(h["wh"] for k, h in hrs.items() if k.startswith(prefix))


def daily(days=30, now=None, hrs=None):
    """آخر days يوم (الأيام الفاضية تظهر بصفر)."""
    now = now or dtm.datetime.now()
    hrs = hrs if hrs is not None else acc.hours_snapshot()
    agg = {}
    for k, h in hrs.items():
        r = agg.setdefault(k[:10], {"wh": 0.0, "sec": 0.0, "peak": 0.0})
        r["wh"] += h["wh"]
        r["sec"] += h["sec"]
        r["peak"] = max(r["peak"], h["peak"])
    out = []
    for i in range(days - 1, -1, -1):
        d = (now - dtm.timedelta(days=i)).strftime(DAY)
        r = agg.get(d, {"wh": 0.0, "sec": 0.0, "peak": 0.0})
        out.append({"date": d, **r, "avg_w": r["wh"] * 3600.0 / r["sec"] if r["sec"] else 0, "cost": r["wh"] / 1000 * price()})
    return out


def heatmap(hrs=None):
    """متوسط السحب (واط) لكل (يوم الأسبوع، الساعة). wd: الأحد=0."""
    hrs = hrs if hrs is not None else acc.hours_snapshot()
    cells = {}
    for k, h in hrs.items():
        if h["sec"] < 300:
            continue
        d = dtm.datetime.strptime(k, "%Y-%m-%d %H")
        c = cells.setdefault(((d.weekday() + 1) % 7, d.hour), [0.0, 0.0])
        c[0] += h["wh"]
        c[1] += h["sec"]
    return [{"wd": wd, "h": hr, "w": wh * 3600.0 / sec} for (wd, hr), (wh, sec) in sorted(cells.items())]


def compare(now=None, hrs=None):
    """اليوم مقابل أمس (بنفس الوقت) ومتوسط آخر 7 أيام."""
    now = now or dtm.datetime.now()
    hrs = hrs if hrs is not None else acc.hours_snapshot()
    today, yest = now.strftime(DAY), (now - dtm.timedelta(days=1)).strftime(DAY)
    today_wh = period_wh(today, hrs)
    yest_total = period_wh(yest, hrs)
    frac = (now.minute * 60 + now.second) / 3600.0
    same_time = sum(h["wh"] for k, h in hrs.items() if k.startswith(yest) and int(k[11:13]) < now.hour)
    same_time += frac * hrs.get(f"{yest} {now.hour:02d}", {"wh": 0.0})["wh"]
    last7 = [r["wh"] for r in daily(8, now, hrs)[:-1] if r["wh"] > 0]
    return {"today_wh": today_wh, "yesterday_wh": yest_total, "yesterday_same_time_wh": same_time,
            "avg7_wh": sum(last7) / len(last7) if last7 else None, "days_with_data": len(last7)}


def forecast(now=None, hrs=None):
    """توقّع استهلاك وفاتورة آخر الشهر حسب متوسط أيامك الأخيرة."""
    now = now or dtm.datetime.now()
    hrs = hrs if hrs is not None else acc.hours_snapshot()
    month, today = now.strftime("%Y-%m"), now.strftime(DAY)
    days_in_month = calendar.monthrange(now.year, now.month)[1]
    month_wh = period_wh(month, hrs)
    today_wh = period_wh(today, hrs)
    full = [r["wh"] for r in daily(8, now, hrs)[:-1] if r["wh"] > 0]
    out = {"month_wh": month_wh, "month_cost": tier_cost(month_wh / 1000), "days_in_month": days_in_month,
           "day_of_month": now.day, "full_days": len(full), "avg_daily_wh": None, "forecast_wh": None,
           "forecast_cost": None, "confidence": "low"}
    if full:
        avg = sum(full) / len(full)
        out["confidence"] = "ok" if len(full) >= 3 else "low"
    else:                                        # أول يوم: نقدّر من وتيرة اليوم منذ أول قياس فيه
        today_hours = [k for k in hrs if k.startswith(today)]
        if not today_hours or today_wh <= 0:
            return out
        first = min(int(k[11:13]) for k in today_hours)
        elapsed = max(1.0, now.hour + now.minute / 60.0 - first)
        avg = today_wh * 24.0 / elapsed
    remaining_days = days_in_month - now.day
    forecast_wh = (month_wh - today_wh) + max(today_wh, avg) + avg * remaining_days
    out.update(avg_daily_wh=avg, forecast_wh=forecast_wh, forecast_cost=tier_cost(forecast_wh / 1000))
    return out


# ───────────────────────── صحة البطارية ─────────────────────────
_battery = {}


def battery_health():
    return dict(_battery)


def refresh_battery():
    """يقرأ تقرير البطارية من ويندوز (powercfg): السعة الأصلية والحالية وعدد الدورات."""
    path = os.path.join(tempfile.gettempdir(), f"meter_battery_{os.getpid()}.xml")
    try:
        subprocess.run(["powercfg", "/batteryreport", "/xml", "/output", path], capture_output=True, timeout=30,
                       creationflags=NO_FLAGS)
        battery = next(el for el in ET.parse(path).getroot().iter() if el.tag.split("}")[-1] == "Battery")
        f = {c.tag.split("}")[-1]: c.text for c in battery}
        design, full = int(f["DesignCapacity"]), int(f["FullChargeCapacity"])
        _battery.update(design_mwh=design, full_mwh=full, health_pct=full / design * 100.0 if design else None,
                        cycles=int(f["CycleCount"]) if f.get("CycleCount") else None)
    except Exception as e:                       # لابتوب بلا بطارية أو powercfg غير متاح
        print("battery report error:", type(e).__name__)
    finally:
        if os.path.exists(path):
            os.remove(path)


def start_battery_refresh():
    def loop():
        while True:
            refresh_battery()
            threading.Event().wait(3600)
    threading.Thread(target=loop, daemon=True).start()


def summary_text(apps_today, now=None):
    """ملخص اليوم (يُرسل على تيليجرام لو مفعّل)."""
    now = now or dtm.datetime.now()
    hrs = acc.hours_snapshot()
    today_wh = period_wh(now.strftime(DAY), hrs)
    f = forecast(now, hrs)
    cur = cfg["currency"]
    lines = [f"⚡ ملخص اليوم {now.strftime(DAY)}",
             f"الاستهلاك: {today_wh / 1000:.3f} kWh ≈ {today_wh / 1000 * price():.2f} {cur}"]
    if apps_today:
        lines.append("أعلى البرامج: " + "، ".join(f"{a['app']} {a['wh']:.1f} Wh" for a in apps_today[:3]))
    lines.append(f"الشهر لحد الآن: {f['month_wh'] / 1000:.2f} kWh ≈ {f['month_cost']:.2f} {cur}")
    if f["forecast_cost"] is not None:
        lines.append(f"توقّع آخر الشهر: {f['forecast_wh'] / 1000:.1f} kWh ≈ {f['forecast_cost']:.2f} {cur}")
    return "\n".join(lines)
