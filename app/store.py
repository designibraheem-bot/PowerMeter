"""
قاعدة البيانات (SQLite): تفاصيل ما تتسع لها ملفات JSON.
  samples   : عينة كل ثانيتين (تُحذف بعد 3 أيام)
  minutes   : مجاميع الدقائق (دايماً)
  app_hours : استهلاك كل برنامج لكل ساعة + وقت وطاقة البرنامج الأمامي
  sessions  : جلسات المشاريع
"""
import json
import sqlite3
import threading
import time
from collections import Counter

RAW_KEEP_SECONDS = 3 * 86400
RAW_RANGE_MAX = 6 * 3600          # أي مدى أكبر من هذا يُقرأ من جدول الدقائق

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples(ts INTEGER PRIMARY KEY, w REAL, cpu REAL, gpu REAL, oth REAL, chg REAL, bat INTEGER, fg TEXT);
CREATE TABLE IF NOT EXISTS minutes(m INTEGER PRIMARY KEY, wh REAL, sec REAL, peak REAL, minw REAL);
CREATE TABLE IF NOT EXISTS app_hours(hour TEXT, app TEXT, wh REAL DEFAULT 0, fg_sec REAL DEFAULT 0, fg_wh REAL DEFAULT 0, PRIMARY KEY(hour, app));
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, start REAL, end REAL, wh REAL, sec REAL, peak REAL, apps TEXT);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.RLock()
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;" + SCHEMA)
        self._samples = []
        self._minutes = {}
        self._apps = {}

    # ── كتابة (تتجمّع بالذاكرة ثم flush) ──
    def record(self, info, fg):
        t1 = info["t1"]
        with self.lock:
            self._samples.append((int(t1 * 1000), info["total_w"], info["cpu_w"], info["gpu_w"], info["other_w"],
                                  info["chg_w"], 0, fg))
            d = self._minutes.setdefault(int(t1 // 60), [0.0, 0.0, 0.0, None])
            d[0] += info["total_wh"]
            d[1] += info["dt"]
            d[2] = max(d[2], info["total_w"])
            d[3] = info["total_w"] if d[3] is None else min(d[3], info["total_w"])

    def add_app(self, hour, app, wh, fg_sec=0.0, fg_wh=0.0):
        with self.lock:
            d = self._apps.setdefault((hour, app), [0.0, 0.0, 0.0])
            d[0] += wh
            d[1] += fg_sec
            d[2] += fg_wh

    def flush(self):
        with self.lock:
            samples, minutes, apps = self._samples, self._minutes, self._apps
            self._samples, self._minutes, self._apps = [], {}, {}
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?,?,?,?)", samples)
                self.db.executemany(
                    "INSERT INTO minutes VALUES(?,?,?,?,?) ON CONFLICT(m) DO UPDATE SET wh=wh+excluded.wh, "
                    "sec=sec+excluded.sec, peak=max(peak,excluded.peak), minw=min(minw,excluded.minw)",
                    [(m, *v) for m, v in minutes.items()])
                self.db.executemany(
                    "INSERT INTO app_hours VALUES(?,?,?,?,?) ON CONFLICT(hour,app) DO UPDATE SET wh=wh+excluded.wh, "
                    "fg_sec=fg_sec+excluded.fg_sec, fg_wh=fg_wh+excluded.fg_wh",
                    [(h, a, *v) for (h, a), v in apps.items()])

    def prune(self):
        with self.lock:
            with self.db:
                self.db.execute("DELETE FROM samples WHERE ts < ?", (int((time.time() - RAW_KEEP_SECONDS) * 1000),))

    # ── قراءة ──
    def series(self, seconds, points=240):
        """سلسلة زمنية للرسم: مجمّعة بـ points نقطة كحد أقصى."""
        self.flush()
        now = time.time()
        since = now - seconds
        bucket = seconds / points
        out = {}
        with self.lock:
            if seconds <= RAW_RANGE_MAX:
                rows = self.db.execute("SELECT ts,w,cpu,gpu,oth,chg,fg FROM samples WHERE ts>=? ORDER BY ts",
                                       (int(since * 1000),)).fetchall()
                for ts, w, cpu, gpu, oth, chg, fg in rows:
                    b = out.setdefault(int((ts / 1000 - since) // bucket), {"n": 0, "w": 0, "max": 0, "cpu": 0, "gpu": 0,
                                                                              "oth": 0, "chg": 0, "fg": Counter()})
                    b["n"] += 1
                    b["w"] += w; b["cpu"] += cpu; b["gpu"] += gpu; b["oth"] += oth; b["chg"] += chg
                    b["max"] = max(b["max"], w)
                    if fg:
                        b["fg"][fg] += 1
                res = []
                for i in sorted(out):
                    b = out[i]
                    n = b["n"]
                    res.append({"t": since + (i + .5) * bucket, "w": b["w"] / n, "max": b["max"], "cpu": b["cpu"] / n,
                                "gpu": b["gpu"] / n, "oth": b["oth"] / n, "chg": b["chg"] / n,
                                "fg": b["fg"].most_common(1)[0][0] if b["fg"] else None})
                return res
            rows = self.db.execute("SELECT m,wh,sec,peak,minw FROM minutes WHERE m>=? ORDER BY m", (int(since // 60),)).fetchall()
        for m, wh, sec, peak, minw in rows:
            b = out.setdefault(int((m * 60 - since) // bucket), {"wh": 0.0, "sec": 0.0, "max": 0.0})
            b["wh"] += wh; b["sec"] += sec; b["max"] = max(b["max"], peak)
        return [{"t": since + (i + .5) * bucket, "w": b["wh"] * 3600 / b["sec"] if b["sec"] else 0, "max": b["max"]}
                for i, b in sorted(out.items())]

    def apps(self, hour_prefix):
        """استهلاك البرامج لفترة (بادئة الساعة: 'YYYY-MM-DD HH' أو 'YYYY-MM-DD' أو 'YYYY-MM')."""
        self.flush()
        with self.lock:
            rows = self.db.execute("SELECT app, SUM(wh), SUM(fg_sec), SUM(fg_wh) FROM app_hours WHERE hour LIKE ? GROUP BY app",
                                   (hour_prefix + "%",)).fetchall()
        return sorted(({"app": a, "wh": wh, "fg_sec": fs, "fg_wh": fw} for a, wh, fs, fw in rows), key=lambda r: -r["wh"])

    # ── الجلسات ──
    def add_session(self, name, start, end, wh, sec, peak, apps):
        with self.lock:
            with self.db:
                self.db.execute("INSERT INTO sessions(name,start,end,wh,sec,peak,apps) VALUES(?,?,?,?,?,?,?)",
                                (name, start, end, wh, sec, peak, json.dumps(apps, ensure_ascii=False)))

    def sessions(self, limit=50, since=None):
        with self.lock:
            q = "SELECT id,name,start,end,wh,sec,peak,apps FROM sessions "
            rows = (self.db.execute(q + "WHERE start>=? ORDER BY start DESC", (since,)) if since is not None
                    else self.db.execute(q + "ORDER BY start DESC LIMIT ?", (limit,))).fetchall()
        return [{"id": i, "name": n, "start": s, "end": e, "wh": wh, "sec": sec, "peak": pk,
                 "apps": sorted(json.loads(a).items(), key=lambda kv: -kv[1])[:5]} for i, n, s, e, wh, sec, pk, a in rows]
