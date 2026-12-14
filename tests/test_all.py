"""اختبارات العداد كاملة (بدون ما تلمس بياناتك: كل شي بمجلد مؤقت).

التشغيل من مجلد المشروع:   python tests/test_all.py
"""
import datetime as dtm
import http.client
import json
import os
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

app_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
os.environ["METER_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, app_dir)
import accounting as acc  # noqa: E402
import alerts  # noqa: E402
import analytics  # noqa: E402
import meter  # noqa: E402
import procs  # noqa: E402
import sessions  # noqa: E402
from config import cfg  # noqa: E402
from store import Store  # noqa: E402

NO_VALUE = -2147483648
EFF = float(cfg["charger_efficiency"])
results = []
SENT = []
alerts.send = lambda t, x: SENT.append((t, x))          # بدون إشعارات حقيقية
alerts.toast = lambda t, x: None


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (("  -> " + str(detail)) if (detail and not cond) else ""))


def reset():
    acc.hours.clear()
    acc.total_wh_run = 0.0
    acc.prev.update(t=None, pwh=None, gpu=None, dis=None, online=None)
    acc.sess.update(wh=0.0, sec=0.0, peak=0.0, min=None, bat_sec=0.0)
    acc.recent.clear()
    acc.live.update(mode="start", online=None, total_w=0.0)
    acc.calib.update(other_w=None, n=0, cal_offset_w=0.0, alerts={}, scr=None, calibrated_at=None)
    acc.live.update(brightness=None)
    acc.calib.pop("session", None)
    acc.calib["cycle"] = {"base_wh": 0.0, "kilos": 0, "acked": 0, "warned": False}
    SENT.clear()


def sample(t, pwh, gpu=10.0, online=True, charging=False, dis=NO_VALUE, chg=0, gpu_util=0):
    return {"ts": int(t * 1000), "cpu_pwh": pwh, "cpu_mw": 20000.0, "gpu_w": gpu, "gpu_util": gpu_util, "online": online,
            "charging": charging, "discharging": (not online), "discharge_mw": dis, "charge_mw": chg}


def pwh_for(watts, secs):
    return watts * secs / 3600.0 * 1e12


def run(n, t0, cpu_w=20, **kw):
    infos, pwh = [], 1e15
    for i in range(n):
        r = acc.process(sample(t0 + 2 * i, pwh, **kw))
        if r:
            infos.append(r)
        pwh += pwh_for(cpu_w, 2)
    return infos


def wall(cpu=20, gpu=10, other=None, chg=0):
    """السحب المتوقّع من الحيط حسب نموذج السلسلة (للمقارنة)."""
    other = cfg["other_watts"] if other is None else other
    dc = cpu / acc.VRM_EFF + gpu + other + chg / acc.CHARGE_EFF
    return dc / acc.charger_eff(dc)


def total_hours_wh():
    return sum(h["wh"] for h in acc.hours.values())


HS = dtm.datetime.now().replace(minute=0, second=0, microsecond=0).timestamp()
T0 = HS + 600

# ───── الحساب الأساسي ─────
reset(); run(5, T0)
exp = wall() * 8 / 3600
check("AC: الطاقة = سلسلة (معالج÷VRM + كرت + باقي) ÷ كفاءة الشاحن", abs(total_hours_wh() - exp) < 1e-6, (total_hours_wh(), exp))
h = next(iter(acc.hours.values()))
check("AC: مجموع التوزيع = الإجمالي", abs(h["wh"] - (h["cpu"] + h["gpu"] + h["other"] + h["chg"])) < 1e-9)

reset()
acc.process(sample(HS + 3600 - 1, 1e15)); acc.process(sample(HS + 3600 + 1, 1e15 + pwh_for(20, 2)))
ks = sorted(acc.hours)
check("حد الساعة: ساعتين بانقسام متساوي", len(ks) == 2 and abs(acc.hours[ks[0]]["wh"] - acc.hours[ks[1]]["wh"]) < 1e-9)

# ───── على البطارية: ما ينحسب شي ─────
reset(); infos = run(4, T0, online=False, dis=40000)
check("بطارية: ما ينحسب أي استهلاك", total_hours_wh() == 0 and not infos and acc.total_wh_run == 0)
check("بطارية: الحالة واقف وتعرض سحب البطارية 40W", acc.live["mode"] == "battery" and abs(acc.live["total_w"] - 40) < 1e-6, acc.live)
check("بطارية: يتعلّم الشاشة وباقي القطع (40 − 20÷VRM − 10)", acc.calib["other_w"] is not None and abs(acc.calib["other_w"] - (40 - 20 / acc.VRM_EFF - 10)) < 0.01, acc.calib["other_w"])
check("بطارية: وقت البطارية ينحسب لحاله (6 ث)", abs(acc.sess["bat_sec"] - 6) < 1e-6 and acc.sess["wh"] == 0, acc.sess)
reset(); run(3, T0, online=False, dis=NO_VALUE)
check("بطارية بدون قراءة: برضه ما ينحسب", total_hours_wh() == 0 and acc.live["mode"] == "battery")
reset()
seq = [True, True, False, False, True, True, True]          # موصول ← شلت الشاحن ← رجّعته
pwh = 1e15
for i, on in enumerate(seq):
    acc.process(sample(T0 + 2 * i, pwh, online=on, dis=int((30 + cfg["other_watts"]) * 1000) if not on else NO_VALUE)); pwh += pwh_for(20, 2)
exp = (wall() + 2 * wall(other=acc.other_watts_now())) * 2 / 3600       # أول فترة بالتقدير الأولي، والباقي بعد ما تعلّم من البطارية
check("تبديل: بس الفترات اللي طرفيها على الشاحن تنحسب (3 فترات)", abs(total_hours_wh() - exp) < 1e-9, (total_hours_wh(), exp))
reset(); acc.process({"ts": int(T0 * 1000), "cpu_pwh": 1e15, "gpu_w": 10.0})
acc.process({"ts": int((T0 + 2) * 1000), "cpu_pwh": 1e15 + pwh_for(20, 2), "gpu_w": 10.0})
check("جهاز مكتبي بدون بطارية: يحسب", total_hours_wh() > 0 and acc.live["mode"] == "plugged")
reset(); acc.process(sample(T0, 1e15)); acc.process(sample(T0 + 60, 1e15 + pwh_for(20, 60)))
check("فجوة 60 ث ما تنحسب", total_hours_wh() == 0)
reset(); acc.process(sample(T0, 5e14)); acc.process(sample(T0 + 2, 1e12))
check("تصفير عدّاد CPU آمن", 0 <= total_hours_wh() < 1)
reset(); run(3, T0, charging=True, chg=30000)
dc = 20 / acc.VRM_EFF + 10 + cfg["other_watts"] + 30 / acc.CHARGE_EFF
check("شحن: طاقة الشحن = شحن ÷ دارة الشحن ÷ الشاحن", abs(next(iter(acc.hours.values()))["chg"] - 30 / acc.CHARGE_EFF / acc.charger_eff(dc) * 4 / 3600) < 1e-9)

# ───── نماذج الدقة ─────
check("كفاءة الشاحن: أقل بالحمل الخفيف، وما بتعدّي الأعلى", acc.charger_eff(5) < acc.charger_eff(30) < acc.charger_eff(90) <= EFF and acc.charger_eff(5) > 0.75,
      [round(acc.charger_eff(w), 3) for w in (5, 30, 90)])
reset(); run(4, T0, gpu=0.0)
w_awake = acc.live["total_w"]
reset()
for i in range(4):
    smp = sample(T0 + 2 * i, 1e15 + i * pwh_for(20, 2), gpu=0.0); smp["gpu_sleep"] = True; acc.process(smp)
check("كرت نايم: سحبه صفر والحالة معروفة", acc.live["gpu_w"] == 0 and acc.live["gpu_sleep"] is True and abs(acc.live["total_w"] - w_awake) < 1e-9)
reset()
for i in range(900):                                   # على البطارية والسطوع بيتغيّر: الشاشة = 3 + 0.08×السطوع
    b = 20 + ((i // 20) % 9) * 10
    smp = sample(T0 + 2 * i, 1e15 + i * pwh_for(20, 2), online=False, dis=int((20 / acc.VRM_EFF + 10 + 3 + 0.08 * b) * 1000)); smp["brightness"] = b
    acc.process(smp)
k = acc.bright_slope()
check("سطوع: يتعلّم أثر السطوع (≈0.08 واط لكل 1%)", 0.06 < k < 0.09, k)
acc.live["brightness"] = 100; hi = acc.other_watts_now(); acc.live["brightness"] = 20; lo = acc.other_watts_now()
check("سطوع: الشاشة الأسطع بتسحب أكثر (≈ +6 واط من 20% لـ 100%)", 4.5 < hi - lo < 7, (hi, lo))
reset(); run(20, T0)
lvl = acc.state_snapshot()["accuracy"]
check("دقة: نسبة المقاس مباشرة ومستوى الثقة", lvl["level"] == "good" and 40 < lvl["measured_pct"] < 80, lvl)

# ───── شريط الكيلو ─────
reset(); acc.calib["cycle"]["base_wh"] = -(0.9 * acc.target_wh() - 0.05)
al = [a for i in run(12, T0) for a in i["alerts"]]
check("كيلو: تحذير 90% مرة واحدة", sum("قرّبت" in a[0] for a in al) == 1, al)
reset(); acc.calib["cycle"]["base_wh"] = -(acc.target_wh() - 0.05)
al = [a for i in run(12, T0) for a in i["alerts"]]
check("كيلو: تنبيه الوصول مرة واحدة وبداية من جديد", sum("وصلت" in a[0] for a in al) == 1 and acc.calib["cycle"]["kilos"] == 1, al)

# ───── المعايرة اليدوية ─────
reset(); run(4, T0)
before = acc.live["total_w"]
ok, msg = acc.calibrate(before + 10)
infos = run(4, T0 + 100)
check("معايرة: بعد الضبط التقدير يقترب من قراءة القابس", ok and abs(infos[-1]["total_w"] - (before + 10)) < 1.0, (ok, msg, infos[-1]["total_w"], before + 10))
acc.reset_calibration()
check("معايرة: التصفير", acc.calib["cal_offset_w"] == 0.0)
reset(); run(3, T0, online=False, dis=40000)
check("معايرة: ترفض على البطارية", acc.calibrate(50)[0] is False)
reset(); run(4, T0)
check("معايرة: ترفض قراءة غير معقولة", acc.calibrate(2000)[0] is False)

# ───── التخزين ─────
db = Store(os.path.join(tempfile.mkdtemp(), "t.db"))
reset(); infos = run(30, time.time() - 70)
for i in infos:
    db.record(i, "chrome")
db.flush()
rows = db.series(300)
check("store: سلسلة خام بنقاط ومتوسط منطقي", rows and 40 < rows[0]["w"] < 80 and rows[0]["fg"] == "chrome", rows[:1])
mins = db.db.execute("SELECT SUM(wh) FROM minutes").fetchone()[0]
check("store: مجموع الدقائق = مجموع الطاقة", abs(mins - sum(i["total_wh"] for i in infos)) < 1e-9, (mins, sum(i["total_wh"] for i in infos)))
for i in infos[:5]:
    db.record(i, None)
db.flush()
mins2 = db.db.execute("SELECT SUM(wh) FROM minutes").fetchone()[0]
check("store: التجميع على دفعات (upsert) يجمع ولا يستبدل", mins2 > mins, (mins, mins2))
db.add_app("2026-12-09 20", "x", 1.0, 2.0, 3.0); db.flush(); db.add_app("2026-12-09 20", "x", 1.0, 2.0, 3.0); db.flush()
a = db.apps("2026-12-09")
check("store: برامج تتراكم", a and abs(a[0]["wh"] - 2.0) < 1e-9 and abs(a[0]["fg_sec"] - 4.0) < 1e-9, a)
check("store: سلسلة 24س من الدقائق", isinstance(db.series(86400), list))
db.db.execute("INSERT INTO samples VALUES(1,1,1,1,1,1,0,'old')"); db.prune()
check("store: prune يحذف القديم", db.db.execute("SELECT COUNT(*) FROM samples WHERE ts=1").fetchone()[0] == 0)

# ───── توزيع البرامج ─────
db2 = Store(os.path.join(tempfile.mkdtemp(), "a.db"))
state = {"t": {}, "fg": "premiere"}


def fake_snapshot():
    return dict(state["t"])


att = procs.Attributor(db2, fake_snapshot, lambda snap: state["fg"])


def info_of(cpu_w, gpu_w=12.0, gpu_util=0, dt=2.0, t1=None):
    return {"t1": t1 or time.time(), "dt": dt, "cpu_w": cpu_w, "gpu_w": gpu_w, "gpu_util": gpu_util,
            "total_wh": 50 * dt / 3600, "total_w": 50.0, "cpu_wh": 0, "gpu_wh": 0, "other_wh": 0, "chg_wh": 0,
            "other_w": 0, "chg_w": 0, "on_battery": False}


cpu_t = {1: 0, 2: 0}
for i in range(40):                         # خامل: القاع 5W
    state["t"] = {1: ("A", cpu_t[1]), 2: ("B", cpu_t[2])}
    att.step(info_of(5.0))
state["t"] = {1: ("A", cpu_t[1] + int(3e7)), 2: ("B", cpu_t[2] + int(1e7))}     # A 3 ثواني، B 1 ثانية
step = att.step(info_of(25.0, gpu_w=40.0, gpu_util=50))
dyn = (25 - 5) * 2 / 3600
check("برامج: التوزيع حسب حصة وقت المعالج (A=75%)", abs(step["apps"]["A"] - dyn * 0.75) < 1e-9 and abs(step["apps"]["B"] - dyn * 0.25) < 1e-9, step)
gpu_dyn = (40 - 12) * 2 / 3600
check("برامج: الكرت للبرنامج الأمامي", abs(step["apps"]["premiere"] - gpu_dyn) < 1e-9, step)
check("برامج: المجموع ≤ الطاقة الكلية", sum(step["apps"].values()) <= 50 * 2 / 3600, step)
db2.flush(); fgrow = [r for r in db2.apps("") if r["app"] == "premiere"][0]
check("برامج: وقت وطاقة البرنامج الأمامي", fgrow["fg_sec"] > 80 and fgrow["fg_wh"] > 0, fgrow)
state["t"] = {1: ("A", 10 ** 12), 3: ("C", 5)}                                   # عملية انتهت وجديدة بدأت
check("برامج: العمليات الجديدة/المنتهية ما تخرّب", att.step(info_of(30.0))["apps"] is not None)

# ───── الجلسات ─────
reset(); sdb = Store(os.path.join(tempfile.mkdtemp(), "s.db"))
check("جلسة: بدء", sessions.start("مونتاج فيديو 5")[0])
check("جلسة: ما تبدأ ثانية فوقها", sessions.start("x")[0] is False)
for i in run(5, T0):
    sessions.tick(i, {"chrome": 0.01})
act = sessions.active()
check("جلسة: تتراكم الطاقة", act and act["wh"] > 0 and act["apps"][0][0] == "chrome", act)
fin = sessions.stop(sdb)
rec = sdb.sessions(5)
check("جلسة: تنحفظ بالقاعدة وتنتهي", fin and rec and rec[0]["name"] == "مونتاج فيديو 5" and sessions.active() is None, rec)

# ───── التحليلات ─────
now = dtm.datetime(2026, 12, 15, 14, 30)
H = {}
for d in range(1, 15):
    for hr in range(24):
        H[f"2026-12-{d:02d} {hr:02d}"] = {"wh": 50.0, "sec": 3600.0, "peak": 90.0, "min": 40.0, "cpu": 0, "gpu": 0, "other": 0, "chg": 0, "bat_sec": 0}
H["2026-12-15 13"] = {"wh": 60.0, "sec": 3600.0, "peak": 95.0, "min": 40.0, "cpu": 0, "gpu": 0, "other": 0, "chg": 0, "bat_sec": 0}
fc = analytics.forecast(now, H)
check("توقّع: متوسط يومي 1200Wh وثقة جيدة", abs(fc["avg_daily_wh"] - 1200) < 1e-6 and fc["confidence"] == "ok", fc)
exp_wh = 14 * 1200 + 60 + (1200 - 60) + 1200 * 16        # الشهر لحد الآن + نهاية اليوم + الباقي
check("توقّع: الإجمالي الشهري", abs(fc["forecast_wh"] - exp_wh) < 1.0, (fc["forecast_wh"], exp_wh))
cm = analytics.compare(now, H)
check("مقارنة: أمس كامل 1200 وبنفس الوقت 14.5×50", abs(cm["yesterday_wh"] - 1200) < 1e-6 and abs(cm["yesterday_same_time_wh"] - (14 * 50 + .5 * 50)) < 1e-6, cm)
dly = analytics.daily(30, now, H)
check("أيام: 30 يوم والفاضي بصفر", len(dly) == 30 and dly[0]["wh"] == 0 and abs(dly[-1]["wh"] - 60) < 1e-9, (len(dly), dly[0], dly[-1]))
hm = analytics.heatmap(H)
check("خريطة حرارية: كل الخلايا 50W", hm and all(abs(c["w"] - 50) < 1e-6 for c in hm if c["h"] != 13), hm[:2])
cfg["tiers"] = [{"upto_kwh": 100, "price": 0.5}, {"upto_kwh": 300, "price": 0.7}, {"upto_kwh": None, "price": 1.0}]
check("شرائح: 400kWh = 50+140+100", abs(analytics.tier_cost(400) - 290) < 1e-9 and abs(analytics.tier_cost(50) - 25) < 1e-9, analytics.tier_cost(400))
cfg["tiers"] = []
check("شرائح: بدون شرائح = سعر ثابت", abs(analytics.tier_cost(10) - 10 * float(cfg["price_per_kwh"])) < 1e-9)

# ───── التنبيهات ─────
reset()
today = dtm.datetime.now()
acc.hours[acc.hour_key(today)] = {"wh": 0.0, **{k: 0.0 for k in ("cpu", "gpu", "other", "chg", "sec", "bat_sec", "peak")}, "min": None}
cfg["daily_budget"] = 1.0
price = float(cfg["price_per_kwh"])
acc.hours[acc.hour_key(today)]["wh"] = 1000 * 0.85 / price                     # 85% من الميزانية
f1 = alerts.check_periodic(today)
f2 = alerts.check_periodic(today)
check("ميزانية: تنبيه 80% مرة واحدة", len(f1) == 1 and "80%" in f1[0][1] and f2 == [], (f1, f2))
acc.hours[acc.hour_key(today)]["wh"] = 1000 * 1.2 / price
f3 = alerts.check_periodic(today); f4 = alerts.check_periodic(today)
check("ميزانية: تنبيه 100% مرة واحدة", len(f3) == 1 and "100%" in f3[0][1] and f4 == [], (f3, f4))
nxt = today + dtm.timedelta(days=1)
acc.hours[acc.hour_key(nxt)] = {"wh": 1000 * 0.9 / price, "sec": 1, "peak": 0, "min": 0, "cpu": 0, "gpu": 0, "other": 0, "chg": 0, "bat_sec": 0}
check("ميزانية: يوم جديد = أعلام جديدة", len(alerts.check_periodic(nxt)) == 1)
cfg["daily_budget"] = 0.0
reset(); cfg["high_watts"] = 50.0
for i in range(100):
    acc.recent.append((time.time() - 200 + i * 2, 80.0))
hi = alerts.check_periodic(top_app="premiere")
check("سحب عالي: ينبّه مرة مع اسم البرنامج", len(hi) == 1 and "premiere" in hi[0][1] and alerts.check_periodic() == [], hi)
cfg["high_watts"] = 0.0
check("تيليجرام: بدون إعداد ما يرسل", alerts.telegram("x") is False and alerts.maybe_daily_summary(lambda: []) is False)
calls = []
import urllib.request  # noqa: E402
orig = urllib.request.urlopen
urllib.request.urlopen = lambda req, timeout=0: calls.append((req.full_url, req.data))
cfg["telegram"].update(token="TKN", chat_id="42", daily_at="00:00")
reset()
sent = alerts.maybe_daily_summary(lambda: [{"app": "chrome", "wh": 5.0}], dtm.datetime(2026, 12, 9, 22, 0))
time.sleep(0.5)
again = alerts.maybe_daily_summary(lambda: [], dtm.datetime(2026, 12, 9, 23, 0))
check("تيليجرام: ملخص يومي مرة وحدة وبمفتاح البوت", sent and calls and "botTKN/sendMessage" in calls[0][0] and again is False, calls)
urllib.request.urlopen = orig
cfg["telegram"].update(token="", chat_id="")

# ───── الإعدادات من اللوحة ─────
import config  # noqa: E402
orig_cfg_path = config.CFG_PATH
config.CFG_PATH = os.path.join(tempfile.mkdtemp(), "config.json")
old_price = cfg["price_per_kwh"]
ok, msg = config.update_settings({"price_per_kwh": "0.5", "currency": "USD", "alert_kwh": 2})
check("إعدادات: حفظ قيم صحيحة وتطبيقها فوراً", ok and config.price() == 0.5 and acc.target_wh() == 2000 and abs(analytics.tier_cost(10) - 5) < 1e-9, msg)
saved = json.load(open(config.CFG_PATH, encoding="utf-8"))
check("إعدادات: انكتبت بالملف", saved["price_per_kwh"] == 0.5 and saved["currency"] == "USD")
check("إعدادات: سعر سالب مرفوض", config.update_settings({"price_per_kwh": -1})[0] is False and config.price() == 0.5)
check("إعدادات: نص بدل رقم مرفوض", config.update_settings({"alert_kwh": "abc"})[0] is False)
check("إعدادات: مفاتيح غريبة تنتجاهل", config.update_settings({"port": 1})[0] is False and cfg["port"] != 1)
cfg.update(price_per_kwh=old_price, currency="₪", alert_kwh=1.0)

# ───── إعدادات جديدة: قابس ذكي وأسماء البرامج ─────
ok, msg = config.update_settings({"plug_type": "shelly", "plug_host": "http://192.168.1.50/"})
check("قابس: حفظ نوع وعنوان (وتنظيف http:// و /)", ok and cfg["smart_plug"] == {"type": "shelly", "host": "192.168.1.50"}, (msg, cfg["smart_plug"]))
check("قابس: عنوان فيه مسار مرفوض", config.update_settings({"plug_type": "shelly", "plug_host": "1.2.3.4/evil?x"})[0] is False)
check("قابس: نوع غريب مرفوض", config.update_settings({"plug_type": "kasa", "plug_host": "1.2.3.4"})[0] is False)
ok, _ = config.update_settings({"plug_type": "", "plug_host": "whatever"})
check("قابس: «بدون قابس» بيمسح العنوان", ok and cfg["smart_plug"] == {"type": "", "host": ""})
ok, msg = config.update_settings({"app_aliases": "msedgewebview2 = Edge\nmsedge = Edge\n\n  Code  =  VS Code ", "app_hidden": "svchost\nSvcHost\n"})
check("أسماء: تنقرا سطر سطر (بدون فراغات زايدة، وحروف صغيرة للمفتاح)",
      ok and cfg["app_aliases"] == {"msedgewebview2": "Edge", "msedge": "Edge", "code": "VS Code"} and cfg["app_hidden"] == ["svchost"], (msg, cfg["app_aliases"], cfg["app_hidden"]))
check("أسماء: سطر بدون = مرفوض", config.update_settings({"app_aliases": "chrome"})[0] is False)
rows = [{"app": "msedge", "wh": 2.0, "fg_sec": 10.0, "fg_wh": 1.0}, {"app": "msedgewebview2", "wh": 1.0, "fg_sec": 0.0, "fg_wh": 0.0},
        {"app": "svchost", "wh": 5.0, "fg_sec": 0.0, "fg_wh": 0.0}, {"app": "chrome", "wh": 0.5, "fg_sec": 3.0, "fg_wh": 0.2}]
vis, hid = meter.group_apps(rows)
check("أسماء: الدمج تحت الاسم الجديد والمخفي ينفصل", [r["app"] for r in vis] == ["Edge", "chrome"] and vis[0]["wh"] == 3.0
      and sorted(vis[0]["raw"]) == ["msedge", "msedgewebview2"] and hid == 5.0, (vis, hid))
check("أسماء: التصدير بيدمج بس ما بيخفي", [r["app"] for r in meter.group_apps(rows, hide=False)[0]] == ["svchost", "Edge", "chrome"])
check("أسماء: الاسم اللي بيظهر بالحالة", meter.display_name("MSEDGE") == "Edge" and meter.display_name(None) is None)
cfg.update(app_aliases={}, app_hidden=[])

# ───── القابس الذكي: قراءة حقيقية من سيرفر مزيّف ─────
import plug  # noqa: E402
from http.server import BaseHTTPRequestHandler  # noqa: E402
FAKE = {"/rpc/Switch.GetStatus?id=0": {"apower": 41.5}, "/cm?cmnd=Status%208": {"StatusSNS": {"ENERGY": {"Power": [10, 5]}}}}


class FakePlug(BaseHTTPRequestHandler):
    gen1 = False

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = {"power": 33.0} if (self.path == "/meter/0" and FakePlug.gen1) else FAKE.get(self.path)
        if body is None or (FakePlug.gen1 and self.path.startswith("/rpc")):
            self.send_response(404); self.end_headers(); return
        data = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakePlug)
threading.Thread(target=fake.serve_forever, daemon=True).start()
fh = f"127.0.0.1:{fake.server_address[1]}"
check("قابس: Shelly الجيل الجديد", plug.fetch("shelly", fh) == 41.5)
FakePlug.gen1 = True
check("قابس: Shelly الجيل الأول (/meter/0)", plug.fetch("shelly", fh) == 33.0)
FakePlug.gen1 = False
check("قابس: Tasmota بأكثر من مخرج = المجموع", plug.fetch("tasmota", fh) == 15.0)
try:
    plug.fetch("shelly", "127.0.0.1:1", timeout=1); refused = False
except Exception:
    refused = True
check("قابس: عنوان ما بيرد = خطأ (والعداد بيرجع للتقدير)", refused)
cfg["smart_plug"] = {"type": "shelly", "host": fh}
with plug._lock:
    plug._state.update(w=41.5, t=time.time(), err=None, key=plug.configured())
check("قابس: قراءة جديدة بتنقرا", plug.reading() == 41.5 and plug.status()["live"])
with plug._lock:
    plug._state["t"] = time.time() - 60
check("قابس: قراءة قديمة ما بتنقرا", plug.reading() is None)

# ───── الحساب مع القابس ─────
reset()
acc.wall_reading = lambda: 50.0
infos = run(6, T0, cpu_w=20)
check("قابس بالحساب: الإجمالي = قراءة القابس بالضبط", infos and all(abs(i["total_w"] - 50.0) < 1e-9 for i in infos), [i["total_w"] for i in infos])
h = next(iter(acc.hours.values()))
check("قابس بالحساب: التوزيع لسا مجموعه = الإجمالي", abs(h["wh"] - (h["cpu"] + h["gpu"] + h["other"] + h["chg"])) < 1e-9)
check("قابس بالحساب: الدقة «ممتازة» و100% مقاس", acc.state_snapshot()["accuracy"]["level"] == "excellent" and acc.state_snapshot()["accuracy"]["measured_pct"] == 100.0)
reset()
run(6, T0 + 100, cpu_w=20, online=False, dis=40000)
check("قابس بالحساب: على البطارية ما بينحسب حتى لو القابس بيقرأ", total_hours_wh() == 0)
acc.wall_reading = lambda: None
reset()
infos = run(6, T0, cpu_w=20)
check("بدون قابس: رجع للنموذج", infos and abs(infos[-1]["total_w"] - wall()) < 0.5 and acc.live["wall_source"] == "model", (infos[-1]["total_w"], wall()))
cfg["smart_plug"] = {"type": "", "host": ""}

# ───── نصائح ─────
now = dtm.datetime(2026, 12, 20, 12, 0)
hrs = {}
for d in range(1, 8):
    day = (now - dtm.timedelta(days=d)).strftime("%Y-%m-%d")
    for hh in range(24):                              # شغّال 24 ساعة: 40 واط بالنهار و35 بالليل
        w = 35.0 if hh < 6 else 40.0
        hrs[f"{day} {hh:02d}"] = {"wh": w, "sec": 3600.0, "cpu": 0, "gpu": 0, "other": 0, "chg": 0, "peak": w, "min": w}
apps_month = [{"app": "chrome", "wh": 1000.0, "fg_sec": 9000.0, "fg_wh": 500.0}, {"app": "OneDrive", "wh": 300.0, "fg_sec": 0.0, "fg_wh": 0.0}]
tp = analytics.tips(now, hrs, apps_month, {"brightness": 90, "gpu_w": 12.0, "gpu_util": 0, "gpu_sleep": False})
titles = " | ".join(t["title"] for t in tp)
check("نصائح: أغلى برنامج، خلفية، سطوع، ليل، خامل، كرت", all(k in titles for k in ("chrome", "OneDrive", "السطوع", "بالليل", "أقل سحب", "كرت")), titles)
check("نصائح: مرتبة حسب التوفير والأرقام منطقية", [t["saving"] or 0 for t in tp] == sorted([t["saving"] or 0 for t in tp], reverse=True)
      and all((t["saving"] is None or 0 < t["saving"] < 1000) for t in tp), [(t["title"], t["saving"]) for t in tp])
check("نصائح: بدون بيانات = ولا نصيحة", analytics.tips(now, {}, [], {}) == [])

# ───── القياس من الجهاز (sampler.py) وقائمة العمليات ─────
import sampler  # noqa: E402
smp = sampler.Sampler()
o1 = smp.read(); time.sleep(1.1); o2 = smp.read()
allowed = {"ts", "cpu_pwh", "cpu_mw", "cpu_util", "online", "charging", "discharging", "discharge_mw", "charge_mw",
           "battery_pct", "gpu_w", "gpu_util", "gpu_temp", "gpu_sleep", "brightness"}
check("قياس: نفس مفاتيح sampler.ps1 وأنواع رقمية", set(o2) <= allowed and isinstance(o2["ts"], int)
      and all(isinstance(v, (int, float, bool)) for v in o2.values()), o2)
check("قياس: عدّاد الطاقة بيزيد (إذا الجهاز فيه)", "cpu_pwh" not in o2 or o2["cpu_pwh"] >= o1.get("cpu_pwh", 0), (o1.get("cpu_pwh"), o2.get("cpu_pwh")))
snap = procs.snapshot()
check("عمليات: قائمة كاملة فيها هالعملية نفسها ووقتها بيزيد", os.getpid() in snap and snap[os.getpid()][1] > 0 and 0 not in snap, len(snap))
old = procs.snapshot_toolhelp()
common = set(snap) & set(old)
check("عمليات: الطريقة الجديدة بتطابق القديمة وبتشوف أكثر", common and len(snap) >= len(old)
      and all(snap[p][0] == old[p][0] for p in common), (len(snap), len(old)))

# ───── الخادم HTTP ─────
reset(); run(6, time.time() - 20)
srv = ThreadingHTTPServer(("127.0.0.1", 0), meter.Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()


def req(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = dict(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    if data:
        h["Content-Length"] = str(len(data))
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    return r.status, r.read()


s, b = req("GET", "/api/state")
check("http: /api/state", s == 200 and "now" in json.loads(b) and "session_active" in json.loads(b))
s, b = req("GET", "/api/details"); d = json.loads(b) if s == 200 else {}
check("http: /api/details فيه كل الأقسام", s == 200 and all(k in d for k in ("apps", "daily", "heatmap", "compare", "forecast", "battery", "sessions", "budgets", "settings", "calibration")), (s, list(d)))
s, b = req("GET", "/api/series?range=5m"); check("http: /api/series", s == 200 and isinstance(json.loads(b), list))
s, b = req("GET", "/api/series?range=bogus"); check("http: مدى غير معروف يرجع للافتراضي", s == 200)
s, b = req("POST", "/api/session/start", {"name": "اختبار"}); check("http: بدء جلسة", s == 200 and json.loads(b)["ok"])
s, b = req("POST", "/api/session/start", {"name": "ثاني"}); check("http: جلسة ثانية مرفوضة", s == 200 and json.loads(b)["ok"] is False)
s, b = req("POST", "/api/session/stop", {}); check("http: إيقاف جلسة", s == 200 and json.loads(b)["ok"])
s, b = req("POST", "/api/calibrate", {"watts": "abc"}); check("http: معايرة بقيمة خربانة = 400", s == 400)
s, b = req("POST", "/api/calibrate", {"watts": 60}); check("http: معايرة صالحة", s == 200 and json.loads(b)["ok"], b)
s, b = req("POST", "/api/calibrate/reset", {}); check("http: تصفير المعايرة", s == 200)
s, b = req("POST", "/api/settings", {"high_watts": 150}); check("http: حفظ الإعدادات", s == 200 and json.loads(b)["ok"] and cfg["high_watts"] == 150, b)
s, b = req("POST", "/api/settings", {"high_watts": "x"}); check("http: إعداد خربان مرفوض", s == 200 and json.loads(b)["ok"] is False)
cfg["high_watts"] = 0.0
s, b = req("POST", "/api/nope", {}); check("http: مسار غير معروف 404", s == 404)
for name in ("hours.csv", "apps.csv", "sessions.csv"):
    s, b = req("GET", "/export/" + name)
    check(f"http: تصدير {name} بـ BOM", s == 200 and b.startswith(b"\xef\xbb\xbf"))
s, b = req("GET", "/export/evil.csv"); check("http: تصدير غير معروف 404", s == 404)
s, b = req("GET", "/report?month=2026-12"); check("http: التقرير الشهري", s == 200 and "تقرير الكهرباء".encode() in b)
s, b = req("GET", "/report?month=bad"); check("http: شهر خربان = 400 مضبوط", s == 400)
for p in ("/static/..%5capp.py", "/static/../meter.py", "/static/x.py", "/static/"):
    s, _ = req("GET", p); check(f"http: منع الخروج من web ({p})", s == 404)
check("أمان: Origin غريب مرفوض", req("POST", "/api/ack", {}, {"Origin": "http://evil.example"})[0] == 403)
check("أمان: Host غريب مرفوض", req("GET", "/api/state", None, {"Host": "evil.example"})[0] == 403)
check("أمان: Origin نفس اللوحة مقبول", req("POST", "/api/ack", {}, {"Origin": f"http://127.0.0.1:{port}"})[0] == 200)
s, b = req("GET", "/api/details"); d = json.loads(b)
check("http: details فيه النصائح والقابس وأسماء البرامج", all(k in d for k in ("tips", "plug", "app_rules")) and "hidden_wh" in d["apps"]["today"], list(d))
s, b = req("POST", "/api/plug/test", {"type": "shelly", "host": fh}); r = json.loads(b)
check("http: تجربة القابس", s == 200 and r["ok"] and r["w"] == 41.5, r)
s, b = req("POST", "/api/plug/test", {"type": "shelly", "host": "bad host/x"}); check("http: تجربة قابس بعنوان خربان", json.loads(b)["ok"] is False)
check("أمان: تجربة القابس من موقع غريب مرفوضة", req("POST", "/api/plug/test", {"type": "shelly", "host": fh}, {"Origin": "http://evil.example"})[0] == 403)
s, b = req("POST", "/api/settings", {"app_aliases": "chrome = Chrome"}); check("http: حفظ أسماء البرامج", json.loads(b)["ok"] and cfg["app_aliases"] == {"chrome": "Chrome"})
cfg["app_aliases"] = {}
fake.shutdown()
srv.shutdown()
config.CFG_PATH = orig_cfg_path

bad = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(bad)}/{len(results)} نجح" + (("  | فشل: " + " ، ".join(bad)) if bad else ""))
sys.exit(1 if bad else 0)
