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
srv.shutdown()
config.CFG_PATH = orig_cfg_path

bad = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(bad)}/{len(results)} نجح" + (("  | فشل: " + " ، ".join(bad)) if bad else ""))
sys.exit(1 if bad else 0)
