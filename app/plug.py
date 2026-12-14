"""
قابس ذكي على شبكة البيت: قراءة الواط الحقيقي من الحيط كل ثانيتين (أدق شي ممكن، وبيشتغل على الجهاز المكتبي كمان).

الأنواع المدعومة (كلها عبر واجهة محلية، بدون حساب أو إنترنت):
  shelly  : Shelly Plug / Plus / Pro (الجيل الجديد /rpc والقديم /meter/0)
  tasmota : أي قابس عليه Tasmota (‏Status 8 → ENERGY.Power)
"""
import json
import threading
import time
import urllib.request

from config import HOST_RE, PLUG_TYPES as TYPES, cfg

POLL_SECONDS = 2.0
FRESH_SECONDS = 6.0
MAX_BYTES = 64 * 1024

_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # جهاز على الشبكة المحلية: بدون بروكسي
_lock = threading.RLock()
_state = {"w": None, "t": 0.0, "err": None, "key": None}


def valid_host(host):
    return bool(HOST_RE.match(host or ""))


def _get(host, path, timeout):
    with _opener.open(f"http://{host}{path}", timeout=timeout) as r:
        return json.loads(r.read(MAX_BYTES).decode("utf-8", "replace"))


def _num(x):
    if isinstance(x, list):                          # قوابس بأكثر من مخرج: نجمعها
        return sum(float(v) for v in x)
    return float(x)


def fetch(kind, host, timeout=2.0):
    """يرجع الواط الحالي من القابس، أو يرمي خطأ."""
    if kind not in TYPES or not valid_host(host):
        raise ValueError("نوع القابس أو عنوانه غير صالح")
    if kind == "shelly":
        try:
            return _num(_get(host, "/rpc/Switch.GetStatus?id=0", timeout)["apower"])       # الجيل الثاني وما بعده
        except (KeyError, TypeError, ValueError, OSError):
            return _num(_get(host, "/meter/0", timeout)["power"])                          # الجيل الأول
    data = _get(host, "/cm?cmnd=Status%208", timeout)
    return _num(data["StatusSNS"]["ENERGY"]["Power"])


def configured():
    p = cfg.get("smart_plug") or {}
    return (p.get("type"), p.get("host")) if p.get("type") in TYPES and valid_host(p.get("host")) else None


def reading():
    """آخر قراءة إذا جديدة (أقل من 6 ثواني) ومن نفس الإعداد الحالي، وإلا None."""
    key = configured()
    with _lock:
        if key and _state["key"] == key and _state["w"] is not None and time.time() - _state["t"] <= FRESH_SECONDS:
            return _state["w"]
    return None


def status():
    key = configured()
    with _lock:
        return {"configured": bool(key), "type": key[0] if key else "", "host": key[1] if key else "",
                "w": _state["w"] if _state["key"] == key else None,
                "age": time.time() - _state["t"] if _state["t"] else None, "err": _state["err"] if _state["key"] == key else None,
                "live": reading() is not None}


def _loop():
    while True:
        key = configured()
        if key:
            try:
                w = fetch(*key)
                if not 0 <= w < 5000:
                    raise ValueError(f"قراءة غير معقولة: {w}")
                with _lock:
                    _state.update(w=w, t=time.time(), err=None, key=key)
            except Exception as e:                       # القابس مطفي أو بعيد: نرجع للتقدير لحاله
                with _lock:
                    if _state["key"] != key:                 # إعداد جديد: ما نخلط قراءة القابس القديم
                        _state.update(w=None, t=0.0)
                    _state.update(err=type(e).__name__, key=key)
            time.sleep(POLL_SECONDS)
        else:
            time.sleep(5)


def start():
    threading.Thread(target=_loop, name="plug", daemon=True).start()
