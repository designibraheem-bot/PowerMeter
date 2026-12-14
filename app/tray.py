"""
أيقونة بجانب الساعة + نافذة صغيرة فوق كل شي — من داخل عملية العداد نفسها (بدل tray.ps1).

الأيقونة: تعرض الواط الحالي بلون حسب السحب. نقر مزدوج = فتح اللوحة، ويمين = قائمة.
التلميح فوقها: واط الآن، استهلاك اليوم، وتوقّع فاتورة الشهر.
النافذة الصغيرة: رقم الواط وتكلفة اليوم والشهر، دايماً فوق باقي النوافذ. تنسحب بالفأرة وبتتذكّر مكانها.
الإشعارات (تنبيهات الميزانية وغيرها) بتطلع من نفس الأيقونة، بدون تشغيل PowerShell.
"""
import ctypes
import json
import os
import queue
import threading
from ctypes import wintypes

u32 = ctypes.WinDLL("user32", use_last_error=True)
g32 = ctypes.WinDLL("gdi32")
s32 = ctypes.WinDLL("shell32")
k32 = ctypes.WinDLL("kernel32")

LRESULT = wintypes.LPARAM
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_DESTROY, WM_PAINT, WM_CLOSE, WM_ERASEBKGND, WM_TIMER, WM_COMMAND = 0x2, 0xF, 0x10, 0x14, 0x113, 0x111
WM_NCHITTEST, WM_NCLBUTTONDBLCLK, WM_NCRBUTTONUP, WM_EXITSIZEMOVE, WM_DPICHANGED = 0x84, 0xA3, 0xA5, 0x232, 0x2E0
WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_CONTEXTMENU, WM_NULL, WM_APP = 0x203, 0x205, 0x7B, 0x0, 0x8000
WM_TRAY, WM_NOTIFY_MSG = WM_APP + 1, WM_APP + 2
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
NIIF_INFO = 0x1
WS_POPUP, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_LAYERED = 0x80000000, 0x8, 0x80, 0x80000
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HTCAPTION = 2
MF_STRING, MF_SEPARATOR, MF_CHECKED = 0x0, 0x800, 0x8
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x2, 0x80, 0x100
DT_CENTER, DT_RIGHT, DT_VCENTER, DT_SINGLELINE, DT_NOCLIP, DT_RTLREADING = 0x1, 0x2, 0x4, 0x20, 0x100, 0x20000
FW_BOLD, FW_SEMIBOLD, ANTIALIASED_QUALITY, CLEARTYPE_QUALITY = 700, 600, 4, 5
SM_CXSMICON = 49
SPI_GETWORKAREA = 0x30
LWA_ALPHA = 0x2
ID_OPEN, ID_MINI, ID_STOP, ID_IG = 1, 2, 3, 4
IG_URL = "https://www.instagram.com/ibraheem__designer/"


def rgb(r, g, b):
    return r | (g << 8) | (b << 16)


GREEN, AMBER, RED, GRAY = (76, 211, 138), (235, 177, 41), (255, 93, 93), (150, 156, 170)
BG, MUTED, LINE = rgb(23, 15, 43), rgb(157, 146, 184), rgb(63, 37, 108)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", wintypes.HICON)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT), ("fRestore", wintypes.BOOL),
                ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_byte * 32)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                ("hbmMask", wintypes.HBITMAP), ("hbmColor", wintypes.HBITMAP)]


def _sig(lib, name, res, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = res, list(args)


H, HW, U, W, L, I, P = wintypes.HANDLE, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, ctypes.c_int, ctypes.c_void_p
_sig(u32, "DefWindowProcW", LRESULT, HW, U, W, L)
_sig(u32, "RegisterClassExW", wintypes.ATOM, ctypes.POINTER(WNDCLASSEXW))
_sig(u32, "CreateWindowExW", HW, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, I, I, I, I, HW, H, H, P)
_sig(u32, "DestroyWindow", wintypes.BOOL, HW)
_sig(u32, "ShowWindow", wintypes.BOOL, HW, I)
_sig(u32, "GetMessageW", wintypes.BOOL, ctypes.POINTER(wintypes.MSG), HW, U, U)
_sig(u32, "TranslateMessage", wintypes.BOOL, ctypes.POINTER(wintypes.MSG))
_sig(u32, "DispatchMessageW", LRESULT, ctypes.POINTER(wintypes.MSG))
_sig(u32, "PostMessageW", wintypes.BOOL, HW, U, W, L)
_sig(u32, "PostQuitMessage", None, I)
_sig(u32, "SetTimer", ctypes.c_size_t, HW, ctypes.c_size_t, U, P)
_sig(u32, "RegisterWindowMessageW", U, wintypes.LPCWSTR)
_sig(u32, "CreatePopupMenu", H)
_sig(u32, "AppendMenuW", wintypes.BOOL, H, U, ctypes.c_size_t, wintypes.LPCWSTR)
_sig(u32, "TrackPopupMenu", I, H, U, I, I, I, HW, P)
_sig(u32, "DestroyMenu", wintypes.BOOL, H)
_sig(u32, "SetForegroundWindow", wintypes.BOOL, HW)
_sig(u32, "GetCursorPos", wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
_sig(u32, "DestroyIcon", wintypes.BOOL, H)
_sig(u32, "CreateIconIndirect", H, ctypes.POINTER(ICONINFO))
_sig(u32, "GetDC", wintypes.HDC, HW)
_sig(u32, "ReleaseDC", I, HW, wintypes.HDC)
_sig(u32, "BeginPaint", wintypes.HDC, HW, ctypes.POINTER(PAINTSTRUCT))
_sig(u32, "EndPaint", wintypes.BOOL, HW, ctypes.POINTER(PAINTSTRUCT))
_sig(u32, "GetClientRect", wintypes.BOOL, HW, ctypes.POINTER(wintypes.RECT))
_sig(u32, "GetWindowRect", wintypes.BOOL, HW, ctypes.POINTER(wintypes.RECT))
_sig(u32, "InvalidateRect", wintypes.BOOL, HW, P, wintypes.BOOL)
_sig(u32, "FillRect", I, wintypes.HDC, ctypes.POINTER(wintypes.RECT), H)
_sig(u32, "DrawTextW", I, wintypes.HDC, wintypes.LPCWSTR, I, ctypes.POINTER(wintypes.RECT), U)
_sig(u32, "SetWindowPos", wintypes.BOOL, HW, HW, I, I, I, I, U)
_sig(u32, "SetWindowRgn", I, HW, H, wintypes.BOOL)
_sig(u32, "SetLayeredWindowAttributes", wintypes.BOOL, HW, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD)
_sig(u32, "SystemParametersInfoW", wintypes.BOOL, U, U, P, U)
_sig(u32, "GetSystemMetrics", I, I)
_sig(u32, "LoadCursorW", H, H, P)
_sig(g32, "CreateCompatibleDC", wintypes.HDC, wintypes.HDC)
_sig(g32, "CreateCompatibleBitmap", wintypes.HBITMAP, wintypes.HDC, I, I)
_sig(g32, "CreateDIBSection", wintypes.HBITMAP, wintypes.HDC, P, U, ctypes.POINTER(P), H, wintypes.DWORD)
_sig(g32, "CreateBitmap", wintypes.HBITMAP, I, I, U, U, P)
_sig(g32, "SelectObject", H, wintypes.HDC, H)
_sig(g32, "DeleteObject", wintypes.BOOL, H)
_sig(g32, "DeleteDC", wintypes.BOOL, wintypes.HDC)
_sig(g32, "SetBkMode", I, wintypes.HDC, I)
_sig(g32, "SetTextColor", wintypes.DWORD, wintypes.HDC, wintypes.DWORD)
_sig(g32, "CreateFontW", H, I, I, I, I, I, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
     wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR)
_sig(g32, "GetTextExtentPoint32W", wintypes.BOOL, wintypes.HDC, wintypes.LPCWSTR, I, ctypes.POINTER(wintypes.SIZE))
_sig(g32, "CreateSolidBrush", H, wintypes.DWORD)
_sig(g32, "CreateRoundRectRgn", H, I, I, I, I, I, I)
_sig(g32, "BitBlt", wintypes.BOOL, wintypes.HDC, I, I, I, I, wintypes.HDC, I, I, wintypes.DWORD)
_sig(s32, "Shell_NotifyIconW", wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_sig(k32, "GetModuleHandleW", H, wintypes.LPCWSTR)


def _dpi_aware():
    """أرقام حادّة على الشاشات عالية الدقة بدل تكبير ضبابي."""
    try:
        u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))      # PER_MONITOR_AWARE_V2
    except (AttributeError, OSError):
        try:
            u32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def _dpi(hwnd):
    try:
        return u32.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
    except (AttributeError, OSError):
        return 96


def _font(height, weight=FW_BOLD, face="Segoe UI", quality=CLEARTYPE_QUALITY):
    return g32.CreateFontW(-int(height), 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, quality, 0, face)


def make_icon(text, color, size):
    """أيقونة شفافة فيها رقم بلون معيّن، بحجم أيقونات الساعة الحقيقي (أوضح من تصغير صورة أكبر)."""
    screen = u32.GetDC(None)
    dc = g32.CreateCompatibleDC(screen)
    bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=size, biHeight=-size, biPlanes=1, biBitCount=32)
    bits = ctypes.c_void_p()
    color_bmp = g32.CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old = g32.SelectObject(dc, color_bmp)
    ctypes.memset(bits, 0, size * size * 4)
    g32.SetBkMode(dc, 1)
    g32.SetTextColor(dc, rgb(255, 255, 255))
    font, ext = None, wintypes.SIZE()
    for h in range(int(size * 1.05), 5, -1):                 # أكبر خط بيساع الرقم كامل
        font = _font(h, FW_BOLD, "Segoe UI", ANTIALIASED_QUALITY)
        g32.SelectObject(dc, font)
        g32.GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(ext))
        if ext.cx <= size + 1:
            break
        g32.DeleteObject(font)
    rc = wintypes.RECT(-2, 0, size + 2, size)
    u32.DrawTextW(dc, text, -1, ctypes.byref(rc), DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOCLIP)
    px = (ctypes.c_ubyte * (size * size * 4)).from_address(bits.value)
    data = bytearray(px)
    r, g, b = color
    for i in range(0, len(data), 4):                          # الأبيض على الأسود = نسبة التغطية → شفافية
        a = (data[i] + data[i + 1] + data[i + 2]) // 3
        data[i:i + 4] = bytes((b, g, r, a)) if a else b"\0\0\0\0"
    ctypes.memmove(bits, bytes(data), len(data))
    g32.SelectObject(dc, old)
    mask = g32.CreateBitmap(size, size, 1, 1, None)
    icon = u32.CreateIconIndirect(ctypes.byref(ICONINFO(True, 0, 0, mask, color_bmp)))
    for obj in (font, color_bmp, mask):
        g32.DeleteObject(obj)
    g32.DeleteDC(dc)
    u32.ReleaseDC(None, screen)
    return icon


def level_color(w, mode):
    if mode == "battery":
        return GRAY
    return RED if w >= 100 else AMBER if w >= 60 else GREEN


class Tray:
    """كل شي بيصير على خيط واحد (خيط الرسائل)؛ باقي الخيوط بتتواصل معه بـ PostMessage بس."""
    UPDATE_MS = 3000
    MINI_W, MINI_H = 210, 66

    def __init__(self, get_state, on_stop, url, ui_path):
        self.get_state, self.on_stop, self.url, self.ui_path = get_state, on_stop, url, ui_path
        self.hwnd = self.mini = None
        self.icon = None
        self.state = {}
        self.notes = queue.Queue()
        self.ready = threading.Event()
        self.ui = self._load_ui()
        self._proc = WNDPROC(self._wndproc)                   # لازم يضل محفوظ وإلا بايثون بيمسحه
        self._mini_proc = WNDPROC(self._mini_wndproc)
        self.bg_brush = g32.CreateSolidBrush(BG)
        self.line_brush = g32.CreateSolidBrush(LINE)

    # ── إعدادات الواجهة (مكان النافذة الصغيرة) ──
    def _load_ui(self):
        try:
            with open(self.ui_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"mini": False}

    def _save_ui(self):
        try:
            tmp = self.ui_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.ui, f)
            os.replace(tmp, self.ui_path)
        except OSError:
            pass

    # ── التشغيل ──
    def start(self):
        threading.Thread(target=self._run, name="tray", daemon=True).start()
        self.ready.wait(5)
        return self

    def _run(self):
        try:
            _dpi_aware()
            inst = k32.GetModuleHandleW(None)
            for name, proc in (("PowerMeterTray", self._proc), ("PowerMeterMini", self._mini_proc)):
                wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=proc, hInstance=inst, lpszClassName=name,
                                 hCursor=u32.LoadCursorW(None, ctypes.c_void_p(32512)), style=0x8)     # CS_DBLCLKS
                u32.RegisterClassExW(ctypes.byref(wc))
            self.taskbar_created = u32.RegisterWindowMessageW("TaskbarCreated")
            self.hwnd = u32.CreateWindowExW(0, "PowerMeterTray", "Power Meter", 0, 0, 0, 0, 0, None, None, inst, None)
            self._refresh()
            self._icon(NIM_ADD)
            u32.SetTimer(self.hwnd, 1, self.UPDATE_MS, None)
            if self.ui.get("mini"):
                self._show_mini(True)
        except Exception as e:
            print("tray error:", type(e).__name__, e)
            self.hwnd = None
            self.ready.set()
            return
        self.ready.set()
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

    @property
    def running(self):
        return bool(self.hwnd)

    # ── من خيوط ثانية ──
    def notify(self, title, text):
        """إشعار من الأيقونة (بيظهر حتى لو المتصفح مسكّر)."""
        if not self.hwnd:
            return False
        self.notes.put((title, text))
        return bool(u32.PostMessageW(self.hwnd, WM_NOTIFY_MSG, 0, 0))

    def remove(self):
        """يشيل الأيقونة فوراً (قبل إغلاق البرنامج) عشان ما تضل أيقونة ميتة جنب الساعة."""
        if self.hwnd:
            nid = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1)
            s32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))

    # ── الأيقونة ──
    def _refresh(self):
        try:
            self.state = self.get_state() or {}
        except Exception as e:
            print("tray state error:", type(e).__name__, e)
            self.state = {}

    def _tip(self):
        s = self.state
        if not s or s.get("mode") == "start":
            return "Power Meter: starting..."
        today = f"today {s['today_wh'] / 1000:.3f} kWh"
        if s.get("month_cost") is not None:
            month = f" | month ~{s['month_cost']:.2f} {s['currency']} (forecast)"
        elif s.get("month_so_far") is not None:
            month = f" | month {s['month_so_far']:.2f} {s['currency']} so far"
        else:
            month = ""
        if s["mode"] == "battery":
            return f"Power Meter: on battery (paused) | {today}{month}"[:127]
        return f"Power Meter: {round(s['w'])} W | {today}{month}"[:127]

    def _icon(self, action):
        s = self.state
        text = str(round(s["w"])) if s and s.get("mode") != "start" else "?"
        new = make_icon(text, level_color(s.get("w", 0), s.get("mode")) if s else GRAY, u32.GetSystemMetrics(SM_CXSMICON) or 16)
        nid = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1,
                              uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP, uCallbackMessage=WM_TRAY, hIcon=new, szTip=self._tip())
        s32.Shell_NotifyIconW(action, ctypes.byref(nid))
        if self.icon:
            u32.DestroyIcon(self.icon)                       # ما نسرّب مقابض
        self.icon = new

    def _show_note(self):
        while not self.notes.empty():
            title, text = self.notes.get_nowait()
            nid = NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1, uFlags=NIF_INFO,
                                  szInfoTitle=title[:63], szInfo=text[:255], dwInfoFlags=NIIF_INFO)
            s32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _menu(self):
        m = u32.CreatePopupMenu()
        u32.AppendMenuW(m, MF_STRING, ID_OPEN, "فتح اللوحة")
        u32.AppendMenuW(m, MF_STRING | (MF_CHECKED if self.mini else 0), ID_MINI, "نافذة صغيرة فوق كل شي")
        u32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        u32.AppendMenuW(m, MF_STRING, ID_STOP, "إيقاف العداد")
        u32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        u32.AppendMenuW(m, MF_STRING, ID_IG, "Instagram: @ibraheem__designer")
        pt = wintypes.POINT()
        u32.GetCursorPos(ctypes.byref(pt))
        u32.SetForegroundWindow(self.hwnd)
        cmd = u32.TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
        u32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        u32.DestroyMenu(m)
        if cmd == ID_OPEN:
            self._open(self.url)
        elif cmd == ID_MINI:
            self._show_mini(not self.mini)
        elif cmd == ID_STOP:
            self.remove()
            self.on_stop()
        elif cmd == ID_IG:
            self._open(IG_URL)

    @staticmethod
    def _open(url):
        try:
            os.startfile(url)
        except OSError as e:
            print("open error:", e)

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_TIMER:
                self._refresh()
                self._icon(NIM_MODIFY)
                if self.mini:
                    u32.InvalidateRect(self.mini, None, False)
                return 0
            if msg == WM_TRAY:
                if lp & 0xFFFF == WM_LBUTTONDBLCLK:
                    self._open(self.url)
                elif lp & 0xFFFF in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._menu()
                return 0
            if msg == WM_NOTIFY_MSG:
                self._show_note()
                return 0
            if msg == self.taskbar_created:                  # إكسبلورر رجع اشتغل: نرجّع الأيقونة
                self._icon(NIM_ADD)
                return 0
        except Exception as e:
            print("tray error:", type(e).__name__, e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)

    # ── النافذة الصغيرة ──
    def _scale(self):
        return _dpi(self.mini) / 96.0 if self.mini else 1.0

    def _show_mini(self, on):
        if on and not self.mini:
            work = wintypes.RECT()
            u32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
            k = _dpi(self.hwnd) / 96.0
            w, h = int(self.MINI_W * k), int(self.MINI_H * k)
            x, y = self.ui.get("x"), self.ui.get("y")
            vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)          # الشاشة الافتراضية (كل الشاشات)
            vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
            if x is None or y is None or not (vx <= x <= vx + vw - 40 and vy <= y <= vy + vh - 30):
                x, y = work.right - w - int(16 * k), work.bottom - h - int(16 * k)
            self.mini = u32.CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED, "PowerMeterMini", "Power Meter",
                                            WS_POPUP, x, y, w, h, None, None, k32.GetModuleHandleW(None), None)
            self._shape()
            u32.SetLayeredWindowAttributes(self.mini, 0, 240, LWA_ALPHA)
            u32.ShowWindow(self.mini, SW_SHOWNOACTIVATE)
        elif not on and self.mini:
            u32.DestroyWindow(self.mini)
            self.mini = None
        self.ui["mini"] = bool(on)
        self._save_ui()

    def _shape(self):
        rc = wintypes.RECT()
        u32.GetWindowRect(self.mini, ctypes.byref(rc))
        r = int(14 * self._scale())
        u32.SetWindowRgn(self.mini, g32.CreateRoundRectRgn(0, 0, rc.right - rc.left + 1, rc.bottom - rc.top + 1, r, r), True)

    def _paint_mini(self, hwnd):
        ps = PAINTSTRUCT()
        hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
        try:                                                  # EndPaint لازم ينادى دايماً، وإلا ويندوز بيضل يطلب رسم
            rc = wintypes.RECT()
            u32.GetClientRect(hwnd, ctypes.byref(rc))
            dc = g32.CreateCompatibleDC(hdc)                  # رسم بالذاكرة أول = بدون رمش
            bmp = g32.CreateCompatibleBitmap(hdc, rc.right, rc.bottom)
            old = g32.SelectObject(dc, bmp)
            fonts = []
            try:
                self._draw(dc, rc, fonts)
                g32.BitBlt(hdc, 0, 0, rc.right, rc.bottom, dc, 0, 0, 0x00CC0020)  # SRCCOPY
            finally:
                g32.SelectObject(dc, old)
                for obj in [bmp] + fonts:
                    g32.DeleteObject(obj)
                g32.DeleteDC(dc)
        finally:
            u32.EndPaint(hwnd, ctypes.byref(ps))

    def _draw(self, dc, rc, fonts):
        w, h = rc.right, rc.bottom
        u32.FillRect(dc, ctypes.byref(rc), self.bg_brush)
        k, s = self._scale(), self.state
        g32.SetBkMode(dc, 1)
        pad = int(14 * k)
        bar = wintypes.RECT(0, 0, int(4 * k), h)
        u32.FillRect(dc, ctypes.byref(bar), self.line_brush)
        started = s and s.get("mode") != "start"
        big = _font(30 * k, FW_SEMIBOLD, "Segoe UI Semibold")
        fonts.append(big)
        g32.SelectObject(dc, big)
        g32.SetTextColor(dc, rgb(*level_color(s.get("w", 0), s.get("mode"))) if started else rgb(*GRAY))
        num = (f"{s['w']:.0f}" if s["w"] >= 100 else f"{s['w']:.1f}") if started else "–"
        r1 = wintypes.RECT(pad, int(4 * k), w - pad, int(42 * k))
        u32.DrawTextW(dc, num + " W", -1, ctypes.byref(r1), DT_SINGLELINE | DT_VCENTER)
        small = _font(12 * k, 400, "Tahoma")                 # فيه العربي ورموز العملات (₪ وغيره)
        fonts.append(small)
        g32.SelectObject(dc, small)
        g32.SetTextColor(dc, MUTED)
        if not started:
            line = "يبدأ القياس…"
        elif s["mode"] == "battery":
            line = "على البطارية — ما بينحسب"
        else:
            line = f"اليوم {s['today_cost']:.2f} {s['currency']}"
            if s.get("month_cost") is not None:
                line += f" · الشهر ≈ {s['month_cost']:.2f}"
            elif s.get("month_so_far") is not None:
                line += f" · الشهر {s['month_so_far']:.2f}"
        r2 = wintypes.RECT(pad, int(40 * k), w - pad, h - int(6 * k))
        u32.DrawTextW(dc, line, -1, ctypes.byref(r2), DT_SINGLELINE | DT_RIGHT | DT_RTLREADING)
        bolt = _font(22 * k, 400, "Segoe UI Symbol")
        fonts.append(bolt)
        g32.SelectObject(dc, bolt)
        g32.SetTextColor(dc, rgb(*AMBER))
        r3 = wintypes.RECT(pad, int(4 * k), w - pad, int(42 * k))
        u32.DrawTextW(dc, "⚡", -1, ctypes.byref(r3), DT_SINGLELINE | DT_VCENTER | DT_RIGHT)

    def _mini_wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_PAINT:
                self._paint_mini(hwnd)
                return 0
            if msg == WM_ERASEBKGND:
                return 1
            if msg == WM_NCHITTEST:                          # أي مكان بالنافذة بيسحبها
                return HTCAPTION
            if msg == WM_NCLBUTTONDBLCLK:
                self._open(self.url)
                return 0
            if msg == WM_NCRBUTTONUP:
                self._menu()
                return 0
            if msg == WM_EXITSIZEMOVE:
                rc = wintypes.RECT()
                u32.GetWindowRect(hwnd, ctypes.byref(rc))
                self.ui.update(x=rc.left, y=rc.top)
                self._save_ui()
                return 0
            if msg == WM_DPICHANGED:                         # انتقلت لشاشة بدقة مختلفة
                r = wintypes.RECT.from_address(lp)
                u32.SetWindowPos(hwnd, None, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x14)   # NOZORDER|NOACTIVATE
                self._shape()
                return 0
        except Exception as e:
            print("mini error:", type(e).__name__, e)
        return u32.DefWindowProcW(hwnd, msg, wp, lp)


def start(get_state, on_stop, url, ui_path):
    t = Tray(get_state, on_stop, url, ui_path).start()
    return t if t.running else None
