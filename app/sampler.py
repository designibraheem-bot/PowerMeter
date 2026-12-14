"""
القياس من داخل بايثون مباشرة (بدل sampler.ps1): نفس الأرقام، بدون عملية PowerShell شغّالة طول الوقت.

كل قراءة بترجع قاموس بنفس مفاتيح sampler.ps1:
  ts, cpu_pwh, cpu_mw, cpu_util          ← عدّادات ويندوز (PDH) للمعالج
  online, charging, discharging,
  discharge_mw, charge_mw, battery_pct   ← البطارية مباشرة من دراﻳفرها (IOCTL)
  gpu_w, gpu_util, gpu_temp, gpu_sleep   ← NVIDIA عبر nvml.dll (وإلا nvidia-smi)، وما نصحّي الكرت إذا نايم
  brightness                             ← سطوع الشاشة من خطة الطاقة الحالية
أي قطعة ما بتزبط على جهاز معيّن بتنحذف مفاتيحها بس، والحساب بيتصرّف (مثل قبل).
"""
import ctypes
import os
import shutil
import subprocess
import time
import uuid
from ctypes import wintypes

NO_VALUE = -2147483648                 # قيمة ويندوز لـ "غير متاح" (نفس اللي بيفهمها accounting)
NO_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS64 = ctypes.sizeof(ctypes.c_void_p) == 8

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text):
        g = cls()
        ctypes.memmove(ctypes.byref(g), uuid.UUID(text).bytes_le, 16)
        return g


# ───────────────────────── المعالج: عدّادات PDH ─────────────────────────
class _PDH_FMT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("longValue", wintypes.LONG), ("doubleValue", ctypes.c_double), ("largeValue", ctypes.c_longlong)]
    _anonymous_ = ("u",)
    _fields_ = [("CStatus", wintypes.DWORD), ("u", _U)]


class _PDH_RAW(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("TimeStamp", wintypes.FILETIME), ("FirstValue", ctypes.c_longlong),
                ("SecondValue", ctypes.c_longlong), ("MultiCount", wintypes.DWORD)]


PDH_FMT_DOUBLE, PDH_FMT_NOCAP100 = 0x200, 0x8000


class Cpu:
    """طاقة المعالج من عدّاد RAPL اللي بيوفّره ويندوز (إن وُجد) + نسبة الاستخدام. أسماء إنجليزية = مستقل عن لغة ويندوز."""

    def __init__(self):
        self.pdh = ctypes.WinDLL("pdh")
        self.pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
        self.pdh.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
        self.pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
        self.pdh.PdhGetFormattedCounterValue.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_PDH_FMT)]
        self.pdh.PdhGetRawCounterValue.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_PDH_RAW)]
        self.q = ctypes.c_void_p()
        if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)) != 0:
            raise OSError("PdhOpenQuery failed")
        self.energy = self._add(r"\Energy Meter(RAPL_Package0_PKG)\Energy")
        self.power = self._add(r"\Energy Meter(RAPL_Package0_PKG)\Power")
        self.util = self._add(r"\Processor Information(_Total)\% Processor Utility") or self._add(r"\Processor(_Total)\% Processor Time")
        self.pdh.PdhCollectQueryData(self.q)       # أول جمع: عدّادات النسب بتحتاج قراءتين

    def _add(self, path):
        h = ctypes.c_void_p()
        return h if self.pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(h)) == 0 else None

    def _fmt(self, h):
        v = _PDH_FMT()
        if h and self.pdh.PdhGetFormattedCounterValue(h, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, None, ctypes.byref(v)) == 0 and v.CStatus in (0, 1):
            return v.doubleValue
        return None

    def read(self, o):
        o["ts"] = int(time.time() * 1000)          # لحظة قراءة عدّاد الطاقة
        if self.pdh.PdhCollectQueryData(self.q) != 0:
            return
        if self.energy:
            raw = _PDH_RAW()
            if self.pdh.PdhGetRawCounterValue(self.energy, None, ctypes.byref(raw)) == 0 and raw.FirstValue > 0:
                o["cpu_pwh"] = float(raw.FirstValue)
                mw = self._fmt(self.power)
                if mw is not None:
                    o["cpu_mw"] = mw
        u = self._fmt(self.util)
        if u is not None:
            o["cpu_util"] = min(100.0, max(0.0, u))


# ───────────────────────── الأجهزة (SetupAPI) ─────────────────────────
_setup = ctypes.WinDLL("setupapi", use_last_error=True)
_cfg = ctypes.WinDLL("cfgmgr32")
HDEVINFO = ctypes.c_void_p
INVALID_HANDLE = ctypes.c_void_p(-1).value
DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x2, 0x10


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", GUID), ("Flags", wintypes.DWORD), ("Reserved", ctypes.c_size_t)]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", GUID), ("DevInst", wintypes.DWORD), ("Reserved", ctypes.c_size_t)]


_setup.SetupDiGetClassDevsW.restype = HDEVINFO
_setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
_setup.SetupDiEnumDeviceInterfaces.argtypes = [HDEVINFO, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)]
_setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [HDEVINFO, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_setup.SetupDiEnumDeviceInfo.argtypes = [HDEVINFO, wintypes.DWORD, ctypes.POINTER(_SP_DEVINFO_DATA)]
_setup.SetupDiGetDeviceRegistryPropertyW.argtypes = [HDEVINFO, ctypes.POINTER(_SP_DEVINFO_DATA), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_setup.SetupDiGetDeviceInstanceIdW.argtypes = [HDEVINFO, ctypes.POINTER(_SP_DEVINFO_DATA), wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_setup.SetupDiDestroyDeviceInfoList.argtypes = [HDEVINFO]
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def _interface_paths(guid_text):
    """مسارات أجهزة صنف معيّن (مثلاً كل البطاريات)."""
    guid = GUID.of(guid_text)
    h = _setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not h or h == INVALID_HANDLE:
        return []
    out = []
    try:
        i = 0
        while True:
            did = _SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA))
            if not _setup.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(did)):
                break
            need = wintypes.DWORD()
            _setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(did), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(max(need.value, 8))
            ctypes.c_uint32.from_buffer(buf).value = 8 if IS64 else 6        # cbSize لـ SP_DEVICE_INTERFACE_DETAIL_DATA_W
            if _setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(did), buf, need, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
            i += 1
    finally:
        _setup.SetupDiDestroyDeviceInfoList(h)
    return out


# ───────────────────────── البطارية ─────────────────────────
GUID_DEVCLASS_BATTERY = "72631e54-78a4-11d0-bcf7-00aa00b7b32a"
IOCTL_BATTERY_QUERY_TAG, IOCTL_BATTERY_QUERY_INFORMATION, IOCTL_BATTERY_QUERY_STATUS = 0x294040, 0x294044, 0x29404C
BATTERY_POWER_ON_LINE, BATTERY_DISCHARGING, BATTERY_CHARGING = 0x1, 0x2, 0x4
BATTERY_CAPACITY_RELATIVE = 0x40000000


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


class _BATTERY_WAIT_STATUS(ctypes.Structure):
    _fields_ = [("BatteryTag", wintypes.ULONG), ("Timeout", wintypes.ULONG), ("PowerState", wintypes.ULONG),
                ("LowCapacity", wintypes.ULONG), ("HighCapacity", wintypes.ULONG)]


class _BATTERY_STATUS(ctypes.Structure):
    _fields_ = [("PowerState", wintypes.ULONG), ("Capacity", wintypes.ULONG), ("Voltage", wintypes.ULONG), ("Rate", wintypes.LONG)]


class _BATTERY_QUERY_INFORMATION(ctypes.Structure):
    _fields_ = [("BatteryTag", wintypes.ULONG), ("InformationLevel", ctypes.c_int), ("AtRate", wintypes.LONG)]


class _BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [("Capabilities", wintypes.ULONG), ("Technology", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte * 3),
                ("Chemistry", ctypes.c_ubyte * 4), ("DesignedCapacity", wintypes.ULONG), ("FullChargedCapacity", wintypes.ULONG),
                ("DefaultAlert1", wintypes.ULONG), ("DefaultAlert2", wintypes.ULONG), ("CriticalBias", wintypes.ULONG),
                ("CycleCount", wintypes.ULONG)]


_k32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]


class Battery:
    """سرعة الشحن والتفريغ (ملي واط) مباشرة من درايفر البطارية — نفس مصدر BatteryStatus بـ WMI بس بدون WMI."""

    def __init__(self):
        self.h, self.tag, self.relative = None, 0, False
        paths = _interface_paths(GUID_DEVCLASS_BATTERY)
        self.path = paths[0] if paths else None

    def _ioctl(self, code, inp, out):
        got = wintypes.DWORD()
        return _k32.DeviceIoControl(self.h, code, ctypes.byref(inp) if inp is not None else None, ctypes.sizeof(inp) if inp is not None else 0,
                                    ctypes.byref(out), ctypes.sizeof(out), ctypes.byref(got), None)

    def _open(self):
        if self.h:
            return True
        if not self.path:
            return False
        h = _k32.CreateFileW(self.path, 0xC0000000, 0x3, None, 3, 0x80, None)      # قراءة/كتابة، مشاركة، OPEN_EXISTING
        if not h or h == INVALID_HANDLE:
            return False
        self.h = h
        wait, tag = wintypes.ULONG(0), wintypes.ULONG(0)
        if not self._ioctl(IOCTL_BATTERY_QUERY_TAG, wait, tag) or not tag.value:
            self.close()
            return False
        self.tag = tag.value
        info = self.information()
        self.relative = bool(info and info.Capabilities & BATTERY_CAPACITY_RELATIVE)   # وحدات نسبية = ما في واط حقيقي
        return True

    def close(self):
        if self.h:
            _k32.CloseHandle(self.h)
        self.h, self.tag = None, 0

    def information(self):
        if not self.h:
            return None
        q, info = _BATTERY_QUERY_INFORMATION(BatteryTag=self.tag, InformationLevel=0), _BATTERY_INFORMATION()
        return info if self._ioctl(IOCTL_BATTERY_QUERY_INFORMATION, q, info) else None

    def health(self):
        """سعة البطارية وهي جديدة والآن وعدد الدورات (بدل تقرير powercfg). None إذا ما توفّرت."""
        if not self._open():
            return None
        info = self.information()
        if not info or self.relative or not info.DesignedCapacity:
            return None
        return {"design_mwh": int(info.DesignedCapacity), "full_mwh": int(info.FullChargedCapacity),
                "health_pct": info.FullChargedCapacity / info.DesignedCapacity * 100.0,
                "cycles": int(info.CycleCount) or None}

    def read(self, o):
        sps = _SYSTEM_POWER_STATUS()
        has_sys = bool(_k32.GetSystemPowerStatus(ctypes.byref(sps)))
        no_battery = has_sys and sps.BatteryFlag != 255 and sps.BatteryFlag & 128
        if has_sys and not no_battery and sps.BatteryLifePercent <= 100:
            o["battery_pct"] = float(sps.BatteryLifePercent)
        st = None
        if not no_battery and self._open():
            st = _BATTERY_STATUS()
            if not self._ioctl(IOCTL_BATTERY_QUERY_STATUS, _BATTERY_WAIT_STATUS(BatteryTag=self.tag), st):
                self.close()                                   # البطارية انشالت أو تغيّر رقمها: نفتحها من جديد المرة الجاية
                st = None
        if st is not None:
            o["online"] = bool(st.PowerState & BATTERY_POWER_ON_LINE)
            o["charging"] = bool(st.PowerState & BATTERY_CHARGING)
            o["discharging"] = bool(st.PowerState & BATTERY_DISCHARGING)
            rate = st.Rate
            if rate == NO_VALUE or self.relative:
                o["discharge_mw"] = o["charge_mw"] = NO_VALUE
            else:
                o["discharge_mw"] = float(-rate) if rate < 0 else 0.0
                o["charge_mw"] = float(rate) if rate > 0 else 0.0
        # الشاحن: مصدر ويندوز العام أولاً (مثل sampler.ps1)؛ بدون بطارية وبدون معلومة = على الكهرباء
        if has_sys and sps.ACLineStatus in (0, 1):
            o["online"] = sps.ACLineStatus == 1


# ───────────────────────── سطوع الشاشة ─────────────────────────
GUID_VIDEO_SUBGROUP = "7516b95f-f776-4464-8c53-06167f40cc99"
GUID_BRIGHTNESS = "aded5e82-b909-4619-9949-f5d71dac0bcb"


class Brightness:
    """السطوع الحالي كما بتحفظه ويندوز بخطة الطاقة الفعّالة (شريط السطوع بيكتب فيها)."""

    def __init__(self):
        self.pp = ctypes.WinDLL("powrprof")
        self.pp.PowerGetActiveScheme.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(GUID))]
        for fn in (self.pp.PowerReadACValueIndex, self.pp.PowerReadDCValueIndex):
            fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(GUID), ctypes.POINTER(GUID), ctypes.POINTER(wintypes.DWORD)]
        self.sub, self.key = GUID.of(GUID_VIDEO_SUBGROUP), GUID.of(GUID_BRIGHTNESS)
        _k32.LocalFree.argtypes = [ctypes.c_void_p]

    def read(self, online):
        scheme = ctypes.POINTER(GUID)()
        if self.pp.PowerGetActiveScheme(None, ctypes.byref(scheme)) != 0:
            return None
        try:
            v = wintypes.DWORD()
            fn = self.pp.PowerReadACValueIndex if online is not False else self.pp.PowerReadDCValueIndex
            if fn(None, scheme, ctypes.byref(self.sub), ctypes.byref(self.key), ctypes.byref(v)) != 0:
                return None
            return float(v.value) if v.value <= 100 else None
        finally:
            _k32.LocalFree(ctypes.cast(scheme, ctypes.c_void_p))


# ───────────────────────── كرت NVIDIA ─────────────────────────
GUID_DEVCLASS_DISPLAY = "4d36e968-e325-11ce-bfc1-08002be10318"
SPDRP_HARDWAREID = 1


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.ULONG)]


_cfg.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
_cfg.CM_Get_DevNode_PropertyW.argtypes = [wintypes.DWORD, ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
_POWER_DATA = _DEVPROPKEY(GUID.of("a45c254e-df1c-4efd-8020-67d146a850e0"), 32)    # DEVPKEY_Device_PowerData


def nvidia_instance_id():
    """رقم جهاز كرت NVIDIA (VEN_10DE) بين كروت الشاشة، أو None."""
    guid = GUID.of(GUID_DEVCLASS_DISPLAY)
    h = _setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT)
    if not h or h == INVALID_HANDLE:
        return None
    try:
        i = 0
        while True:
            dev = _SP_DEVINFO_DATA(cbSize=ctypes.sizeof(_SP_DEVINFO_DATA))
            if not _setup.SetupDiEnumDeviceInfo(h, i, ctypes.byref(dev)):
                return None
            buf = ctypes.create_unicode_buffer(1024)
            if _setup.SetupDiGetDeviceRegistryPropertyW(h, ctypes.byref(dev), SPDRP_HARDWAREID, None, buf, ctypes.sizeof(buf), None) \
                    and "VEN_10DE" in buf.value.upper():
                ids = ctypes.create_unicode_buffer(512)
                if _setup.SetupDiGetDeviceInstanceIdW(h, ctypes.byref(dev), ids, 512, None):
                    return ids.value
            i += 1
    finally:
        _setup.SetupDiDestroyDeviceInfoList(h)


def device_power_state(instance_id):
    """1 = شغّال (D0)، 2–4 = نايم (D1–D3)، 0 = غير معروف. ما بيصحّي الكرت."""
    dev = wintypes.DWORD()
    if _cfg.CM_Locate_DevNodeW(ctypes.byref(dev), instance_id, 0) != 0:
        return 0
    buf, size, typ = (ctypes.c_ubyte * 64)(), wintypes.ULONG(64), wintypes.ULONG()
    if _cfg.CM_Get_DevNode_PropertyW(dev.value, ctypes.byref(_POWER_DATA), ctypes.byref(typ), buf, ctypes.byref(size), 0) != 0 or size.value < 8:
        return 0
    return int.from_bytes(bytes(buf[4:8]), "little", signed=True)


class _NvUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class Nvml:
    """قراءة الكرت من مكتبة NVIDIA داخل نفس العملية (بدل تشغيل nvidia-smi.exe كل مرة)."""
    PATHS = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI", "nvml.dll")]

    def __init__(self):
        path = next((p for p in self.PATHS if os.path.isfile(p)), None)
        if not path:
            raise OSError("nvml.dll not found")
        self.lib = ctypes.CDLL(path)
        self.dev = None

    def _start(self):
        if self.dev is not None:
            return True
        if self.lib.nvmlInit_v2() != 0:
            return False
        h = ctypes.c_void_p()
        if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) != 0:
            self.lib.nvmlShutdown()
            return False
        self.dev = h
        return True

    def release(self):
        """لما الكرت ينام نفلت المكتبة، عشان ما نضل ماسكينه."""
        if self.dev is not None:
            self.dev = None
            self.lib.nvmlShutdown()

    def read(self):
        if not self._start():
            return None
        mw, util, temp = ctypes.c_uint(), _NvUtil(), ctypes.c_uint()
        if self.lib.nvmlDeviceGetPowerUsage(self.dev, ctypes.byref(mw)) != 0:
            self.release()
            return None
        self.lib.nvmlDeviceGetUtilizationRates(self.dev, ctypes.byref(util))
        self.lib.nvmlDeviceGetTemperature(self.dev, 0, ctypes.byref(temp))
        return mw.value / 1000.0, float(util.gpu), float(temp.value)


def _smi_read():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=power.draw,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, creationflags=NO_FLAGS).stdout
        p = [x.strip() for x in out.splitlines()[0].split(",")]
        return float(p[0]), float(p[1]), float(p[2])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


class Gpu:
    IDLE_EVERY = 10.0           # الكرت صاحي بس فاضي: نسأله كل 10 ثواني بس عشان نخلّيه ينام

    def __init__(self):
        self.id = nvidia_instance_id()
        try:
            self.nvml = Nvml()
        except OSError:
            self.nvml = None
        self.has_smi = bool(shutil.which("nvidia-smi"))
        self.last, self.at = None, -1e9

    @property
    def present(self):
        return bool(self.id or self.nvml or self.has_smi)

    def read(self, o):
        state = device_power_state(self.id) if self.id else 0
        if state >= 2:                                     # نايم: سحبه ≈ صفر، وما نسأله لأن السؤال بيصحّيه
            o.update(gpu_w=0.0, gpu_util=0.0, gpu_sleep=True)
            if self.nvml:
                self.nvml.release()
            return
        if not (self.nvml or self.has_smi):
            return
        now = time.monotonic()
        if self.last is None or self.last[1] > 0 or now - self.at >= self.IDLE_EVERY:
            g = self.nvml.read() if self.nvml else None
            if g is None and self.has_smi:
                g = _smi_read()
            if g is not None:
                self.last, self.at = g, now
        if self.last:
            o["gpu_w"], o["gpu_util"], o["gpu_temp"] = self.last


# ───────────────────────── المجموع ─────────────────────────
class Sampler:
    BRIGHT_EVERY = 5            # السطوع ما بيتغيّر كثير: كل 5 عينات بيكفي

    def __init__(self):
        self.cpu = _safe(Cpu)
        self.battery = _safe(Battery)
        self.bright = _safe(Brightness)
        self.gpu = _safe(Gpu)
        self.n, self.b = 0, None

    def read(self):
        o = {}
        for part in (self.cpu, self.battery, self.gpu):
            if part:
                try:
                    part.read(o)
                except Exception as e:                    # قطعة وحدة خربت: الباقي بيكمل
                    print("sampler part error:", type(part).__name__, type(e).__name__, e)
        if "ts" not in o:
            o["ts"] = int(time.time() * 1000)
        if self.bright and self.n % self.BRIGHT_EVERY == 0:
            try:
                self.b = self.bright.read(o.get("online"))
            except Exception:
                self.b = None
        if self.b is not None:
            o["brightness"] = self.b
        self.n += 1
        return o

    def battery_health(self):
        return self.battery.health() if self.battery else None


def _safe(cls):
    try:
        return cls()
    except Exception as e:
        print("sampler init:", cls.__name__, type(e).__name__, e)
        return None


if __name__ == "__main__":                       # تجربة سريعة: python app/sampler.py
    import json
    s = Sampler()
    print("battery health:", s.battery_health())
    for _ in range(4):
        print(json.dumps(s.read()))
        time.sleep(2)
