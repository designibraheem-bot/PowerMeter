"""يبني ملف التنزيل dist/PowerMeter.zip مع بايثون مدمج (للمطوّر بس).

    python tools/build_release.py

بينزّل نسخة بايثون الرسمية الصغيرة (embeddable) من python.org أول مرة،
بيتأكد من بصمتها، وبيحطها بمجلد runtime/python جوّا الحزمة.
"""
import hashlib
import os
import shutil
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_VER = "3.12.10"
PY_URL = f"https://www.python.org/ftp/python/{PY_VER}/python-{PY_VER}-embed-amd64.zip"
PY_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
CACHE = os.path.join(ROOT, "runtime", f"python-{PY_VER}-embed-amd64.zip")

FILES = ["INSTALL.bat", "UNINSTALL.bat", "START-HERE.html", "STOP.bat", "run.bat", "run-hidden.vbs", "LICENSE"]
DIRS = ["app", "tools"]
SKIP = {"__pycache__", "build_release.py"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def get_python():
    if not os.path.exists(CACHE):
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        print("downloading", PY_URL)
        urllib.request.urlretrieve(PY_URL, CACHE)
    if sha256(CACHE) != PY_SHA256:
        os.remove(CACHE)
        sys.exit("[X] the Python download does not match the expected SHA-256; deleted it")
    return CACHE


def main():
    py_zip = get_python()
    dist = os.path.join(ROOT, "dist")
    stage = os.path.join(dist, "PowerMeter")
    shutil.rmtree(dist, ignore_errors=True)
    os.makedirs(stage)
    for name in FILES:
        shutil.copy2(os.path.join(ROOT, name), stage)
    for d in DIRS:
        shutil.copytree(os.path.join(ROOT, d), os.path.join(stage, d),
                        ignore=lambda _dir, names: [n for n in names if n in SKIP])
    with zipfile.ZipFile(py_zip) as z:
        z.extractall(os.path.join(stage, "runtime", "python"))
    out = os.path.join(dist, "PowerMeter.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for folder, _dirs, files in os.walk(stage):
            for f in files:
                full = os.path.join(folder, f)
                z.write(full, os.path.relpath(full, dist))
    print(f"[OK] {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
