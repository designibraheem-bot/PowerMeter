"""الإعدادات والمسارات وقراءة/كتابة ملفات JSON."""
import json
import os
import re

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
WEB_DIR = os.path.join(APP_DIR, "web")
DATA_DIR = os.environ.get("METER_DATA") or os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)

HOURLY_JSON = os.path.join(DATA_DIR, "hourly.json")
HOURLY_CSV = os.path.join(DATA_DIR, "hourly.csv")
STATE_JSON = os.path.join(DATA_DIR, "state.json")
DB_PATH = os.path.join(DATA_DIR, "meter.db")
LOG_PATH = os.path.join(DATA_DIR, "meter.log")
CFG_PATH = os.path.join(ROOT, "config.json")

DEFAULT_CFG = {
    "price_per_kwh": 0.6,         # سعر الكيلوواط ساعة (يتعدّل من صفحة الإعدادات)
    "currency": "₪",
    "alert_kwh": 1.0,             # هدف شريط التقدّم بالكيلوواط ساعة
    "daily_budget": 0,            # ميزانية يومية بالعملة (0 = معطّلة)
    "monthly_budget": 0,          # ميزانية شهرية بالعملة (0 = معطّلة)
    "high_watts": 0,              # تنبيه لو متوسط 5 دقائق عدّى هالرقم (0 = معطّل)
    # ── إعدادات متقدمة (من هذا الملف فقط) ──
    "other_watts": 14,            # تقدير الشاشة وباقي القطع قبل ما يتعلّمها العداد
    "charger_efficiency": 0.90,   # أعلى كفاءة للشاحن (بالأحمال المتوسطة). بالأحمال الخفيفة بتنزل لحالها حسب منحنى
    "charger_watts": 150,         # قدرة الشاحن المكتوبة عليه (واط) — لمنحنى الكفاءة
    "cpu_idle_watts": 4,          # فقط لو جهازك بدون عدّاد طاقة للمعالج: سحبه وهو خامل
    "cpu_max_watts": 45,          # ... وسحبه بأقصى حمل
    "tiers": [],                  # شرائح الفاتورة، مثال: [{"upto_kwh": 160, "price": 0.5}, {"upto_kwh": null, "price": 0.7}]
    "telegram": {"token": "", "chat_id": "", "daily_at": "22:00"},   # ملخص يومي على تيليجرام (اختياري)
    "smart_plug": {"type": "", "host": ""},  # قابس ذكي على الشبكة: shelly أو tasmota + عنوانه (يتعدّل من اللوحة)
    "app_aliases": {},            # أسماء أوضح للبرامج: {"msedgewebview2": "Edge"} (يتعدّل من تبويب البرامج)
    "app_hidden": [],             # برامج ما بدك تشوفها بالقائمة (تنجمع بسطر «مخفية»)
    "port": 8765,
}
MAX_APP_RULES = 200
MAX_APP_NAME = 60

# الإعدادات اللي تتعدّل من اللوحة: (أقل، أعلى)
EDITABLE = {"price_per_kwh": (0.0001, 1000), "alert_kwh": (0.01, 1000), "daily_budget": (0, 1e6),
            "monthly_budget": (0, 1e7), "high_watts": (0, 2000)}


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:   # يتحمّل BOM لو عدّلت الملف بالنوتباد
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError:                                     # ملف تالف: نحتفظ بنسخة وما نكتب فوقه
        os.replace(path, path + ".bad")
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


cfg = {**DEFAULT_CFG, **load_json(CFG_PATH, {})}
cfg["telegram"] = {**DEFAULT_CFG["telegram"], **(cfg.get("telegram") or {})}
cfg["smart_plug"] = {**DEFAULT_CFG["smart_plug"], **(cfg.get("smart_plug") or {})}
if not os.path.exists(CFG_PATH):
    save_json(CFG_PATH, cfg)

PORT = int(os.environ.get("METER_PORT") or cfg["port"])


def price():
    return float(cfg["price_per_kwh"])


def eff():
    return float(cfg["charger_efficiency"])


def target_wh():
    return float(cfg["alert_kwh"]) * 1000.0


PLUG_TYPES = ("shelly", "tasmota")
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,62})(?::\d{1,5})?$")      # IP أو اسم جهاز، بدون مسار


def _app_name(text):
    return " ".join(str(text).split())[:MAX_APP_NAME]


def parse_aliases(value):
    """«الاسم الأصلي = الاسم الجديد» سطر لكل برنامج (أو قاموس جاهز). يرجع (قاموس، خطأ)."""
    if isinstance(value, dict):
        pairs = list(value.items())
    else:
        pairs = []
        for line in str(value).splitlines():
            if not line.strip():
                continue
            if "=" not in line:
                return None, f"كل سطر لازم يكون: الاسم = الاسم الجديد («{line.strip()[:30]}»)"
            a, b = line.split("=", 1)
            pairs.append((a, b))
    out = {}
    for a, b in pairs:
        a, b = _app_name(a), _app_name(b)
        if a and b:
            out[a.lower()] = b
    if len(out) > MAX_APP_RULES:
        return None, f"الحد {MAX_APP_RULES} اسم"
    return out, None


def parse_hidden(value):
    items = value if isinstance(value, list) else str(value).splitlines()
    out = sorted({_app_name(x).lower() for x in items if _app_name(x)})
    return (out, None) if len(out) <= MAX_APP_RULES else (None, f"الحد {MAX_APP_RULES} برنامج")


def update_settings(changes):
    """يعدّل الإعدادات من اللوحة بعد التحقق، ويحفظها في config.json. يرجع (نجح، رسالة)."""
    clean = {}
    changes = dict(changes or {})
    if "plug_type" in changes or "plug_host" in changes:
        kind = str(changes.pop("plug_type", "") or "").strip().lower()
        host = str(changes.pop("plug_host", "") or "").strip()
        for prefix in ("http://", "https://"):                   # لو نسخ العنوان من المتصفح
            if host.lower().startswith(prefix):
                host = host[len(prefix):]
        host = host.rstrip("/")
        if kind and kind not in PLUG_TYPES:
            return False, "نوع القابس غير معروف"
        if kind and not HOST_RE.match(host):
            return False, "اكتب عنوان القابس على الشبكة، مثل 192.168.1.50"
        clean["smart_plug"] = {"type": kind, "host": host if kind else ""}
    for key, parse in (("app_aliases", parse_aliases), ("app_hidden", parse_hidden)):
        if key in changes:
            value, err = parse(changes.pop(key))
            if err:
                return False, err
            clean[key] = value
    for key, value in changes.items():
        if key == "currency":
            text = str(value).strip()[:8]
            if not text:
                return False, "اكتب اسم العملة"
            clean[key] = text
        elif key in EDITABLE:
            try:
                v = float(str(value).replace(",", "."))
            except ValueError:
                return False, "القيمة لازم تكون رقم"
            lo, hi = EDITABLE[key]
            if not lo <= v <= hi:
                return False, f"القيمة خارج المسموح ({lo:g} – {hi:g})"
            clean[key] = v
    if not clean:
        return False, "ما في شي يتغيّر"
    cfg.update(clean)
    saved = {**load_json(CFG_PATH, {}), **clean}
    save_json(CFG_PATH, saved)
    return True, "انحفظت الإعدادات ✓"
