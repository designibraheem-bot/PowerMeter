"""يكتب السعر والعملة في config.json (يُستدعى من INSTALL.bat).
   setup_config.py price <x>        يتحقق أن السعر رقم موجب
   setup_config.py save <x> <cur>   يحفظ الإعدادات"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))


def valid_price(text):
    try:
        v = float(str(text).replace(",", ".").strip())
    except ValueError:
        return None
    return v if 0 < v < 1000 else None


if __name__ == "__main__":
    cmd, price = sys.argv[1], valid_price(sys.argv[2] if len(sys.argv) > 2 else "")
    if price is None:
        sys.exit(1)
    if cmd == "save":
        os.environ.setdefault("METER_DATA", os.path.join(ROOT, "data"))
        from config import CFG_PATH, DEFAULT_CFG, load_json, save_json
        cfg = {**DEFAULT_CFG, **load_json(CFG_PATH, {})}
        cfg["price_per_kwh"] = price
        cfg["currency"] = (sys.argv[3] if len(sys.argv) > 3 else "$").strip()[:6] or "$"
        save_json(CFG_PATH, cfg)
