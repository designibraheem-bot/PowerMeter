"""جلسات المشاريع: ابدأ جلسة باسم (مثلاً «مونتاج فيديو 5») وشوف كم كلّفت طاقة وفلوس."""
import time

import accounting as acc

MAX_NAME = 60


def start(name):
    name = (name or "").strip()[:MAX_NAME] or "جلسة بدون اسم"
    with acc.lock:
        if acc.calib.get("session"):
            return False, "في جلسة شغّالة، أوقفها أول"
        acc.calib["session"] = {"name": name, "start": time.time(), "wh": 0.0, "sec": 0.0, "peak": 0.0, "apps": {}}
    return True, name


def tick(info, apps):
    """يُستدعى بعد كل فترة قياس: يضيف الطاقة وحصة البرامج للجلسة الشغّالة."""
    with acc.lock:
        s = acc.calib.get("session")
        if not s:
            return
        s["wh"] += info["total_wh"]
        s["sec"] += info["dt"]
        s["peak"] = max(s["peak"], info["total_w"])
        for app, wh in apps.items():
            s["apps"][app] = s["apps"].get(app, 0.0) + wh


def stop(store):
    with acc.lock:
        s = acc.calib.pop("session", None)
    if not s:
        return None
    s["end"] = time.time()
    store.add_session(s["name"], s["start"], s["end"], s["wh"], s["sec"], s["peak"], s["apps"])
    return s


def active():
    with acc.lock:
        s = acc.calib.get("session")
        if not s:
            return None
        return {"name": s["name"], "start": s["start"], "wh": s["wh"], "sec": s["sec"], "peak": s["peak"],
                "avg_w": s["wh"] * 3600.0 / s["sec"] if s["sec"] else 0,
                "apps": sorted(s["apps"].items(), key=lambda kv: -kv[1])[:5]}
