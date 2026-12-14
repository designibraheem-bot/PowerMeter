"""
نقطة التشغيل: يربط القياس (sampler.py) بالحساب والتخزين والتنبيهات والواجهة.
  accounting : الحساب والساعات     store     : قاعدة البيانات     procs  : البرامج
  sessions   : جلسات المشاريع       analytics : تحليلات وتوقّع      alerts : تنبيهات
  report     : التقرير الشهري       tray      : أيقونة الساعة      plug   : قابس ذكي
  web/       : الواجهة
"""
import atexit
import csv
import datetime as dtm
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # بايثون المدمج ما بيضيف مجلد السكربت لحاله

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import accounting as acc
import alerts
import analytics
import plug
import procs
import report
import sessions
from config import APP_DIR, DATA_DIR, DB_PATH, LOG_PATH, PORT, WEB_DIR, cfg, eff, price, update_settings
from store import Store

if sys.stdout is None:              # تشغيل بدون نافذة (pythonw): الرسائل والأخطاء تروح لملف سجل صغير
    if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 512 * 1024:
        os.replace(LOG_PATH, LOG_PATH + ".old")
    sys.stdout = sys.stderr = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    print(f"── {time.strftime('%Y-%m-%d %H:%M:%S')} بدء التشغيل")
else:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

NO_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SAMPLE_SECONDS = 2
MAX_LAG = 10
LOOPBACK = ("127.0.0.1", "localhost")
RANGES = {"5m": 300, "1h": 3600, "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}

store = Store(DB_PATH)
attributor = procs.Attributor(store)
sampler_proc = None
native = None                       # القياس من داخل بايثون (sampler.py)
tray_icon = None                    # أيقونة الساعة (tray.py)
EXIT_ALREADY_RUNNING = 3            # run-hidden.vbs بيفهم منه إنه ما يعيد التشغيل


# ───────────────────────── الخلفية ─────────────────────────
def handle_sample(s):
    info = acc.process(s)
    if not info:
        return
    step = attributor.step(info)
    store.record(info, step["fg"])
    sessions.tick(info, step["apps"])
    for title, text in info["alerts"]:
        alerts.send(title, text)


def init_native():
    """يجهّز القياس داخل بايثون. إذا ما زبط على هالجهاز بنرجع لـ sampler.ps1."""
    global native
    try:
        import sampler
        native = sampler.Sampler()
        if not (native.cpu or native.battery):
            raise OSError("no counters")
        analytics.native_battery = native.battery_health
    except Exception as e:
        print("native sampler unavailable:", type(e).__name__, e)
        native = None
    return native is not None


def native_loop():
    """القياس داخل نفس العملية كل ثانيتين بإيقاع ثابت."""
    nxt = time.monotonic()
    while True:
        try:
            handle_sample(native.read())
        except Exception as e:              # عينة تالفة: نتجاهلها
            print("sample error:", type(e).__name__, e)
        nxt += SAMPLE_SECONDS
        delay = nxt - time.monotonic()
        if delay < -MAX_LAG:                # الجهاز نام أو تعلّق: نبدأ الإيقاع من جديد
            nxt, delay = time.monotonic(), 0
        time.sleep(max(0.05, delay))


def sampler_loop():
    if native:
        native_loop()
    else:
        powershell_loop()


def powershell_loop():
    """الطريقة القديمة (احتياط): sampler.ps1 كعملية منفصلة."""
    global sampler_proc
    ps1 = os.path.join(APP_DIR, "sampler.ps1")
    while True:
        try:
            sampler_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1,
                 "-Interval", str(SAMPLE_SECONDS), "-ParentPid", str(os.getpid())],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                creationflags=NO_FLAGS)
            for line in sampler_proc.stdout:
                if not line.startswith("{"):
                    continue
                try:
                    handle_sample(json.loads(line))
                except Exception as e:      # عينة تالفة: نتجاهلها
                    print("sample error:", e)
        except Exception as e:
            print("sampler error:", e)
        acc.prev.update(t=None, pwh=None, gpu=None, dis=None, online=None)
        time.sleep(3)


def stop_sampler():
    if sampler_proc and sampler_proc.poll() is None:
        sampler_proc.terminate()


def save_everything(write_csv=True):
    acc.save_all(write_csv)
    store.flush()


def saver_loop():
    last = None
    while True:
        time.sleep(15)
        now = dtm.datetime.now()
        key = acc.hour_key(now)
        save_everything(write_csv=(key != last))   # الـ CSV يُكتب عند تغيّر الساعة وعند الإغلاق فقط
        if key != last:
            store.prune()
        last = key
        alerts.check_periodic(now, acc.live.get("top_app"))
        alerts.maybe_daily_summary(lambda: store.apps(now.strftime("%Y-%m-%d")), now)


# ───────────────────────── واجهة البيانات ─────────────────────────
def display_name(name):
    """الاسم اللي اختاره المستخدم للبرنامج (إن وُجد)."""
    return cfg["app_aliases"].get(str(name).lower(), name) if name else name


def group_apps(rows, hide=True):
    """يدمج البرامج اللي إلها نفس الاسم الجديد، ويفصل المخفية. يرجع (الظاهرة، طاقة المخفية)."""
    hidden = set(cfg["app_hidden"])
    merged, hidden_wh = {}, 0.0
    for r in rows:
        name = display_name(r["app"])
        if hide and (r["app"].lower() in hidden or str(name).lower() in hidden):
            hidden_wh += r["wh"]
            continue
        m = merged.setdefault(name, {"app": name, "wh": 0.0, "fg_sec": 0.0, "fg_wh": 0.0, "raw": []})
        for k in ("wh", "fg_sec", "fg_wh"):
            m[k] += r[k] or 0.0
        m["raw"].append(r["app"])
    return sorted(merged.values(), key=lambda r: -r["wh"]), hidden_wh


def apps_view(prefix, hrs):
    raw = store.apps(prefix)
    rows, hidden_wh = group_apps(raw)
    total = analytics.period_wh(prefix, hrs)
    return {"rows": rows, "total_wh": total, "hidden_wh": hidden_wh,
            "system_wh": max(0.0, total - sum(r["wh"] for r in raw))}


def named_apps(pairs):
    """[(برنامج، طاقة)] بعد الأسماء الجديدة والدمج."""
    out = {}
    for name, wh in pairs:
        out[display_name(name)] = out.get(display_name(name), 0.0) + wh
    return sorted(out.items(), key=lambda kv: -kv[1])


def state_view():
    st = {**acc.state_snapshot(), "session_active": sessions.active()}
    st["now"]["top_app"] = display_name(st["now"].get("top_app"))
    st["now"]["fg_app"] = display_name(st["now"].get("fg_app"))
    if st["session_active"]:
        st["session_active"]["apps"] = named_apps(st["session_active"]["apps"])[:5]
    return st


def api_details():
    now = dtm.datetime.now()
    hrs = acc.hours_snapshot()
    month_wh = analytics.period_wh(now.strftime("%Y-%m"), hrs)
    today_wh = analytics.period_wh(now.strftime("%Y-%m-%d"), hrs)
    with acc.lock:
        calibration = {"offset_w": acc.calib["cal_offset_w"], "learned_other_w": acc.calib["other_w"], "n": acc.calib["n"]}
        live = dict(acc.live)
    month_apps = apps_view(now.strftime("%Y-%m"), hrs)
    recent_sessions = store.sessions(20)
    for s in recent_sessions:
        s["apps"] = named_apps(s["apps"])[:5]
    return {
        "apps": {"hour": apps_view(acc.hour_key(now), hrs), "today": apps_view(now.strftime("%Y-%m-%d"), hrs),
                 "month": month_apps},
        "tips": analytics.tips(now, hrs, month_apps["rows"], live),
        "plug": plug.status(),
        "app_rules": {"aliases": "\n".join(f"{k} = {v}" for k, v in sorted(cfg["app_aliases"].items())),
                      "hidden": "\n".join(cfg["app_hidden"])},
        "daily": analytics.daily(30, now, hrs), "heatmap": analytics.heatmap(hrs),
        "compare": analytics.compare(now, hrs), "forecast": analytics.forecast(now, hrs),
        "battery": analytics.battery_health(),
        "sessions": {"active": sessions.active(), "recent": recent_sessions},
        "budgets": {"daily": float(cfg["daily_budget"]), "monthly": float(cfg["monthly_budget"]),
                    "today_cost": today_wh / 1000 * price(), "month_cost": analytics.tier_cost(month_wh / 1000)},
        "settings": {"price_per_kwh": price(), "currency": cfg["currency"], "alert_kwh": float(cfg["alert_kwh"]),
                     "daily_budget": float(cfg["daily_budget"]), "monthly_budget": float(cfg["monthly_budget"]),
                     "high_watts": float(cfg["high_watts"]), "eff": eff(), "tiers": cfg["tiers"],
                     "other_default": float(cfg["other_watts"]), "telegram": bool(cfg["telegram"]["token"] and cfg["telegram"]["chat_id"])},
        "calibration": calibration,
        "month": now.strftime("%Y-%m"),
    }


def csv_text(header, rows):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows)
    return ("﻿" + out.getvalue()).encode("utf-8")      # BOM عشان إكسل يقرأ العربي


EXPORTS = {
    "hours.csv": lambda: csv_text(acc.HOURS_HEADER, acc.hours_rows(acc.hours_snapshot())),
    "apps.csv": lambda: csv_text(["البرنامج", "Wh", "ساعات أمامي", "Wh أثناء الأمامي"],
                                 [[r["app"], round(r["wh"], 3), round(r["fg_sec"] / 3600, 3), round(r["fg_wh"], 3)]
                                  for r in group_apps(store.apps(""), hide=False)[0]]),
    "sessions.csv": lambda: csv_text(["الاسم", "البداية", "دقائق", "kWh", "التكلفة", "أعلى W"],
                                     [[s["name"], dtm.datetime.fromtimestamp(s["start"]).strftime("%Y-%m-%d %H:%M"), round(s["sec"] / 60, 1),
                                       round(s["wh"] / 1000, 5), round(s["wh"] / 1000 * price(), 4), round(s["peak"], 1)]
                                      for s in store.sessions(10000)]),
}


STOP_FLAG = os.path.join(DATA_DIR, "stopped.flag")     # إيقاف مقصود: أيقونة الساعة ما بترجّع تشغّله


def shutdown_soon():
    def run():
        try:
            with open(STOP_FLAG, "w") as f:
                f.write(str(time.time()))
        except OSError:
            pass
        if tray_icon:
            tray_icon.remove()
        time.sleep(0.4)
        save_everything()
        stop_sampler()
        os._exit(0)
    threading.Thread(target=run, daemon=True).start()


# ───────────────────────── الخادم ─────────────────────────
class Server(ThreadingHTTPServer):
    """ويندوز يسمح افتراضياً لبرنامجين يفتحوا نفس المنفذ؛ هون نمنعه عشان ما يشتغل العداد مرتين ويعدّ مرتين."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


POSTS = {
    "/api/reset_cycle": lambda b: acc.reset_cycle() or {},
    "/api/ack": lambda b: acc.ack_cycle() or {},
    "/api/session/start": lambda b: dict(zip(("ok", "msg"), sessions.start(b.get("name")))),
    "/api/session/stop": lambda b: {"ok": sessions.stop(store) is not None},
    "/api/calibrate": lambda b: dict(zip(("ok", "msg"), acc.calibrate(float(b.get("watts", 0))))),
    "/api/calibrate/reset": lambda b: acc.reset_calibration() or {},
    "/api/settings": lambda b: dict(zip(("ok", "msg"), update_settings(b))),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _allowed(self, post):
        """يمنع صفحات المواقع الغريبة من التحكم بالعداد: الـ Host لازم يكون محلي، والـ Origin (إن وُجد) نفس اللوحة."""
        host = self.headers.get("Host") or ""
        if host.rsplit(":", 1)[0] not in LOOPBACK:
            return False
        origin = self.headers.get("Origin")
        return not (post and origin and urlparse(origin).netloc != host)

    def _file(self, name):
        path = os.path.join(WEB_DIR, name)
        ext = os.path.splitext(name)[1]
        if os.sep in name or "/" in name or ext not in MIME or not os.path.isfile(path):
            return self._send(404, b"not found", "text/plain")
        with open(path, "rb") as f:
            self._send(200, f.read(), MIME[ext])

    def do_GET(self):
        if not self._allowed(False):
            return self._send(403, b"forbidden", "text/plain")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                self._file("index.html")
            elif u.path.startswith("/static/"):
                self._file(u.path[len("/static/"):])
            elif u.path == "/api/state":
                self._json(state_view())
            elif u.path == "/api/details":
                self._json(api_details())
            elif u.path == "/api/series":
                self._json(store.series(RANGES.get(q.get("range", ["1h"])[0], 3600)))
            elif u.path == "/report":
                month = (q.get("month") or [dtm.date.today().strftime("%Y-%m")])[0]
                try:
                    dtm.datetime.strptime(month, "%Y-%m")
                except ValueError:
                    return self._json({"error": "الشهر لازم يكون بصيغة YYYY-MM"}, 400)
                self._send(200, report.render(month, store).encode("utf-8"), MIME[".html"])
            elif u.path.startswith("/export/") and u.path[8:] in EXPORTS:
                name = u.path[8:]
                body = EXPORTS[name]()
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send(404, b"not found", "text/plain")
        except Exception as e:
            print("GET error:", u.path, type(e).__name__, e)
            self._json({"error": "internal"}, 500)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        raw = self.rfile.read(n) if 0 < n <= 4096 else b""      # نقرأ الطلب قبل الرد (حتى الرفض)، وإلا ويندوز بيقطع الاتصال
        if not self._allowed(True):
            return self._send(403, b"forbidden", "text/plain")
        path = urlparse(self.path).path
        try:
            body = json.loads(raw or b"{}") if n <= 4096 else {}
            if path == "/api/shutdown":
                self._json({"ok": True})
                return shutdown_soon()
            if path == "/api/plug/test":
                return self._json(plug_test(body))
            if path not in POSTS:
                return self._send(404, b"not found", "text/plain")
            result = POSTS[path](body)
            save_everything(write_csv=False)
            self._json({"ok": True, **result})
        except (ValueError, TypeError) as e:
            self._json({"ok": False, "msg": f"طلب غير صالح: {e}"}, 400)
        except Exception as e:
            print("POST error:", path, type(e).__name__, e)
            self._json({"ok": False, "msg": "خطأ داخلي"}, 500)


def plug_test(body):
    """يجرّب قابس قبل الحفظ: يرجع الواط إذا ردّ."""
    kind = str(body.get("type", "")).strip().lower()
    host = str(body.get("host", "")).strip()
    for prefix in ("http://", "https://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix):]
    host = host.rstrip("/")
    if kind not in plug.TYPES or not plug.valid_host(host):
        return {"ok": False, "msg": "اختار نوع القابس واكتب عنوانه، مثل 192.168.1.50"}
    try:
        w = plug.fetch(kind, host, timeout=3)
    except Exception as e:
        return {"ok": False, "msg": f"القابس ما ردّ ({type(e).__name__}). تأكد من العنوان وإنه على نفس الشبكة."}
    return {"ok": True, "w": w, "msg": f"القابس ردّ: {w:.1f} واط ✓"}


_tray_cache = {"t": 0.0, "month": None, "forecast": None}


def tray_state():
    """الأرقام اللي بتعرضها أيقونة الساعة والنافذة الصغيرة (كل 3 ثواني)."""
    now = dtm.datetime.now()
    today = now.strftime("%Y-%m-%d")
    with acc.lock:
        n = dict(acc.live)
        today_wh = sum(h["wh"] for k, h in acc.hours.items() if k.startswith(today))
    if time.time() - _tray_cache["t"] > 60:          # توقّع الشهر ما بيتغيّر بسرعة: مرة بالدقيقة بيكفي
        fc = analytics.forecast(now)
        _tray_cache.update(t=time.time(), month=fc["month_cost"],
                           forecast=fc["forecast_cost"] if fc["confidence"] == "ok" else None)
    return {"w": n["total_w"], "mode": n["mode"], "today_wh": today_wh, "today_cost": today_wh / 1000 * price(),
            "month_so_far": _tray_cache["month"], "month_cost": _tray_cache["forecast"], "currency": cfg["currency"]}


def start_tray():
    global tray_icon
    try:
        import tray
        tray_icon = tray.start(tray_state, shutdown_soon, f"http://127.0.0.1:{PORT}", os.path.join(DATA_DIR, "ui.json"))
    except Exception as e:
        print("tray unavailable:", type(e).__name__, e)
        tray_icon = None
    if tray_icon:
        alerts.notifier = tray_icon.notify
        atexit.register(tray_icon.remove)


def main():
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        print(f"المنفذ {PORT} مشغول — غالباً العداد شغّال أصلاً. افتح http://127.0.0.1:{PORT}")
        sys.exit(EXIT_ALREADY_RUNNING)
    try:
        os.remove(STOP_FLAG)                      # اشتغل من جديد: ما عاد في إيقاف مقصود
    except OSError:
        pass
    atexit.register(stop_sampler)
    atexit.register(save_everything)
    acc.wall_reading = plug.reading
    plug.start()
    init_native()
    threading.Thread(target=sampler_loop, daemon=True).start()
    threading.Thread(target=saver_loop, daemon=True).start()
    analytics.start_battery_refresh()
    if "--no-tray" not in sys.argv:
        start_tray()
    print(f"عداد الكهرباء شغّال → http://127.0.0.1:{PORT}   (Ctrl+C للإيقاف)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
