"""التقرير الشهري: صفحة HTML جاهزة للطباعة (Ctrl+P ← حفظ كـ PDF)."""
import datetime as dtm
from html import escape

import accounting as acc
import analytics
from config import cfg, price

CSS = """
body{font-family:'Segoe UI',Tahoma,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#1b1f27}
h1{margin:0 0 4px} h2{margin:26px 0 8px;font-size:17px;border-bottom:2px solid #e3e6ec;padding-bottom:6px}
.sub{color:#6b7280;font-size:13px} .kpis{display:flex;gap:12px;flex-wrap:wrap;margin-top:14px}
.k{flex:1;min-width:150px;border:1px solid #e3e6ec;border-radius:10px;padding:10px 14px}.k b{display:block;font-size:22px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:6px 8px;border-bottom:1px solid #eceef3;text-align:start}
th{color:#6b7280;font-weight:500}.bar{height:8px;background:#ffb020;border-radius:4px}
.btn{display:inline-block;margin:10px 0;padding:6px 14px;border:1px solid #ccd;border-radius:8px;cursor:pointer;background:#fff}
@media print{.btn{display:none}body{margin:0}}
"""


def render(month, store):
    cur = escape(cfg["currency"])
    hrs = acc.hours_snapshot()
    keys = [k for k in hrs if k.startswith(month)]
    wh = sum(hrs[k]["wh"] for k in keys)
    sec = sum(hrs[k]["sec"] for k in keys)
    peak = max([hrs[k]["peak"] for k in keys] or [0])
    pr = price()
    days = {}
    for k in keys:
        d = days.setdefault(k[:10], [0.0, 0.0, 0.0])
        d[0] += hrs[k]["wh"]
        d[1] += hrs[k]["sec"]
        d[2] = max(d[2], hrs[k]["peak"])
    top_day = max((d[0] for d in days.values()), default=0) or 1
    day_rows = "".join(
        f"<tr><td>{d}</td><td>{v[0] / 1000:.3f}</td><td>{v[0] / 1000 * pr:.2f} {cur}</td>"
        f"<td>{v[0] * 3600 / v[1] if v[1] else 0:.1f}</td><td>{v[2]:.1f}</td>"
        f"<td style='width:30%'><div class='bar' style='width:{v[0] / top_day * 100:.0f}%'></div></td></tr>"
        for d, v in sorted(days.items()))
    apps = store.apps(month)
    apps_total = wh or 1                      # الحصة من استهلاك الشهر كله (مثل اللوحة)
    app_rows = "".join(
        f"<tr><td>{escape(a['app'])}</td><td>{a['wh']:.1f}</td><td>{a['wh'] / apps_total * 100:.1f}%</td>"
        f"<td>{a['wh'] / 1000 * pr:.3f} {cur}</td><td>{a['fg_sec'] / 3600:.1f}</td></tr>" for a in apps[:15])
    y, m = map(int, month.split("-"))
    start = dtm.datetime(y, m, 1)
    end = dtm.datetime(y + (m == 12), m % 12 + 1, 1)
    sess_rows = "".join(
        f"<tr><td>{escape(s['name'])}</td><td>{dtm.datetime.fromtimestamp(s['start']):%m-%d %H:%M}</td>"
        f"<td>{s['sec'] / 60:.0f}</td><td>{s['wh'] / 1000:.4f}</td><td>{s['wh'] / 1000 * pr:.3f} {cur}</td></tr>"
        for s in store.sessions(since=start.timestamp()) if s["start"] < end.timestamp())
    return f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>تقرير {month}</title>
<style>{CSS}</style></head><body>
<h1>⚡ تقرير الكهرباء — {month}</h1><div class="sub">أُنشئ {dtm.datetime.now():%Y-%m-%d %H:%M} · يحسب فقط والجهاز على الشاحن · قياس من داخل الجهاز وليس من عدّاد البيت</div>
<span class="btn" onclick="print()">طباعة / حفظ PDF</span>
<div class="kpis">
 <div class="k">الاستهلاك<b>{wh / 1000:.3f} kWh</b></div>
 <div class="k">التكلفة<b>{analytics.tier_cost(wh / 1000):.2f} {cur}</b></div>
 <div class="k">متوسط السحب<b>{wh * 3600 / sec if sec else 0:.1f} W</b></div>
 <div class="k">أعلى سحب<b>{peak:.1f} W</b></div>
</div>
<h2>الأيام</h2><table><tr><th>اليوم</th><th>kWh</th><th>التكلفة</th><th>متوسط W</th><th>أعلى W</th><th></th></tr>{day_rows}</table>
<h2>أعلى البرامج استهلاكاً (تقدير)</h2><table><tr><th>البرنامج</th><th>Wh</th><th>الحصة</th><th>التكلفة</th><th>ساعات أمامي</th></tr>{app_rows or '<tr><td colspan=5>لا بيانات بعد</td></tr>'}</table>
<h2>الجلسات</h2><table><tr><th>الاسم</th><th>البداية</th><th>دقائق</th><th>kWh</th><th>التكلفة</th></tr>{sess_rows or '<tr><td colspan=5>لا جلسات</td></tr>'}</table>
</body></html>"""
