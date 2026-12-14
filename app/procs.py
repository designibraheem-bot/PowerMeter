"""
توزيع الاستهلاك على البرامج (تقدير) وتتبّع البرنامج الأمامي.

الفكرة: طاقة المعالج فوق "القاع" (أقل سحب معتاد وهو خامل) تُوزّع على البرامج حسب حصة كل برنامج من وقت المعالج.
طاقة الكرت فوق قاعها تُنسب للبرنامج الأمامي (قراءة الكرت لكل برنامج مكلفة جداً على ويندوز).
الباقي (الخامل والشاشة والشحن وفقد الشاحن) يظل تحت "النظام".
"""
import ctypes
from collections import deque
from ctypes import wintypes
from datetime import datetime

import accounting as acc

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
TH32CS_SNAPPROCESS = 0x2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MIN_BASE_SAMPLES = 30


class _PROCESSENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
_k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32)]
_u32.GetForegroundWindow.restype = wintypes.HWND
_u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
INVALID_HANDLE = wintypes.HANDLE(-1).value


def _ft(f):
    return (f.dwHighDateTime << 32) | f.dwLowDateTime


def _name(exe):
    return exe[:-4] if exe.lower().endswith(".exe") else exe


class _SYSTEM_PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("NextEntryOffset", wintypes.ULONG), ("NumberOfThreads", wintypes.ULONG), ("WorkingSetPrivateSize", ctypes.c_longlong),
                ("HardFaultCount", wintypes.ULONG), ("NumberOfThreadsHighWatermark", wintypes.ULONG), ("CycleTime", ctypes.c_ulonglong),
                ("CreateTime", ctypes.c_longlong), ("UserTime", ctypes.c_longlong), ("KernelTime", ctypes.c_longlong),
                ("NameLength", wintypes.USHORT), ("NameMaxLength", wintypes.USHORT), ("NameBuffer", ctypes.c_void_p),
                ("BasePriority", wintypes.LONG), ("UniqueProcessId", ctypes.c_void_p)]


try:
    _nt = ctypes.WinDLL("ntdll")
    _nt.NtQuerySystemInformation.restype = ctypes.c_long
    _nt.NtQuerySystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
except (OSError, AttributeError):
    _nt = None
_buf = ctypes.create_string_buffer(512 * 1024)
STATUS_INFO_LENGTH_MISMATCH = ctypes.c_long(0xC0000004).value


def snapshot():
    """{pid: (اسم البرنامج، وقت المعالج المتراكم بوحدة 100ns)}.

    طلب واحد للنظام بيرجّع كل العمليات وأوقاتها (بدل فتح كل عملية لحالها كل ثانيتين)، وبيشمل حتى العمليات
    المحمية (مثل مضاد الفيروسات) اللي ما كنا نقدر نفتحها."""
    global _buf
    if _nt is None:
        return snapshot_toolhelp()
    need = wintypes.ULONG()
    for _ in range(4):
        rc = _nt.NtQuerySystemInformation(5, _buf, len(_buf), ctypes.byref(need))     # 5 = SystemProcessInformation
        if rc != STATUS_INFO_LENGTH_MISMATCH:
            break
        _buf = ctypes.create_string_buffer(need.value + 64 * 1024)
    if rc != 0:
        return snapshot_toolhelp()
    out, base, off = {}, ctypes.addressof(_buf), 0
    while True:
        p = _SYSTEM_PROCESS_INFORMATION.from_address(base + off)
        pid = p.UniqueProcessId or 0
        if pid and p.NameBuffer:                     # pid 0 = "خامل النظام": وقته وقت فراغ مش شغل
            out[pid] = (_name(ctypes.wstring_at(p.NameBuffer, p.NameLength // 2)), p.KernelTime + p.UserTime)
        if not p.NextEntryOffset:
            return out
        off += p.NextEntryOffset


def snapshot_toolhelp():
    """الطريقة القديمة (احتياط): يفتح كل عملية مسموح بقراءتها."""
    out = {}
    h = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not h or h == INVALID_HANDLE:
        return out
    pe = _PROCESSENTRY32()
    pe.dwSize = ctypes.sizeof(_PROCESSENTRY32)
    ok = _k32.Process32FirstW(h, ctypes.byref(pe))
    while ok:
        hp = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pe.th32ProcessID)
        if hp:
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if _k32.GetProcessTimes(hp, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                out[pe.th32ProcessID] = (_name(pe.szExeFile), _ft(kt) + _ft(ut))
            _k32.CloseHandle(hp)
        ok = _k32.Process32NextW(h, ctypes.byref(pe))
    _k32.CloseHandle(h)
    return out


def foreground(snap):
    """اسم البرنامج اللي عليه التركيز الآن (فقط الاسم، بدون عنوان النافذة)."""
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(_u32.GetForegroundWindow(), ctypes.byref(pid))
    item = snap.get(pid.value)
    return item[0] if item else None


class Attributor:
    def __init__(self, store, snapshot_fn=snapshot, foreground_fn=foreground):
        self.store = store
        self.snapshot = snapshot_fn          # قابلة للاستبدال بالاختبارات
        self.foreground = foreground_fn
        self.prev = None
        self.cpu_hist = deque(maxlen=300)
        self.gpu_hist = deque(maxlen=300)

    @staticmethod
    def _base(hist):
        """قاع السحب: الشريحة العاشرة الأدنى من القراءات الأخيرة."""
        if len(hist) < MIN_BASE_SAMPLES:
            return min(hist) if hist else 0.0
        return sorted(hist)[len(hist) // 10]

    def step(self, info):
        """يُستدعى بعد كل فترة قياس. يرجع {'apps': {برنامج: واط ساعة}, 'fg': اسم البرنامج الأمامي}."""
        snap = self.snapshot()
        fg = self.foreground(snap)
        dt = info["dt"]
        self.cpu_hist.append(info["cpu_w"])
        self.gpu_hist.append(info["gpu_w"])
        apps = {}

        prev, self.prev = self.prev, snap
        if prev:
            deltas = {}
            for pid, (name, t) in snap.items():
                p = prev.get(pid)
                if p and p[0] == name and t > p[1]:
                    deltas[name] = deltas.get(name, 0.0) + (t - p[1]) / 1e7
            total = sum(deltas.values())
            dyn_wh = max(0.0, info["cpu_w"] - self._base(self.cpu_hist)) * dt / 3600.0
            if total > 0 and dyn_wh > 0:
                for name, d in deltas.items():
                    apps[name] = dyn_wh * d / total

        if fg and (info["gpu_util"] or 0) >= 5:
            gpu_dyn = max(0.0, info["gpu_w"] - self._base(self.gpu_hist)) * dt / 3600.0
            if gpu_dyn > 0:
                apps[fg] = apps.get(fg, 0.0) + gpu_dyn

        hour = acc.hour_key(datetime.fromtimestamp(info["t1"]))
        for app, wh in apps.items():
            self.store.add_app(hour, app, wh)
        if fg:
            self.store.add_app(hour, fg, 0.0, fg_sec=dt, fg_wh=info["total_wh"])
        top = max(apps, key=apps.get) if apps else None
        with acc.lock:
            acc.live["top_app"] = top
            acc.live["fg_app"] = fg
        return {"apps": apps, "fg": fg}
