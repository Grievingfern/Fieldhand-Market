"""Foreground-only Windows adapter. No process access, network, or external packages."""
from __future__ import annotations

import ctypes as C
import sys
import time
from dataclasses import dataclass

from market import Stop as Halt
from vision import Frame

# Fixed sizes are also useful when testing the ABI from a different OS.
DWORD, WORD, LONG = C.c_uint32, C.c_uint16, C.c_int32
HANDLE, BOOL, UINT = C.c_void_p, C.c_int, C.c_uint
PTR = C.c_size_t
WIN = sys.platform == "win32"


class Point(C.Structure):
    _fields_ = [("x", LONG), ("y", LONG)]


class Rect(C.Structure):
    _fields_ = [("left", LONG), ("top", LONG), ("right", LONG), ("bottom", LONG)]


class BitmapInfo(C.Structure):
    _fields_ = [("size", DWORD), ("width", LONG), ("height", LONG), ("planes", WORD),
                ("bits", WORD), ("compression", DWORD), ("image_size", DWORD),
                ("xppm", LONG), ("yppm", LONG), ("used", DWORD), ("important", DWORD),
                ("unused_color", DWORD)]


class KeyInput(C.Structure):
    _fields_ = [("vk", WORD), ("scan", WORD), ("flags", DWORD), ("time", DWORD), ("extra", PTR)]


class MouseInput(C.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("data", DWORD), ("flags", DWORD),
                ("time", DWORD), ("extra", PTR)]


class Payload(C.Union):
    _fields_ = [("keyboard", KeyInput), ("mouse", MouseInput)]


class Input(C.Structure):
    _fields_ = [("kind", DWORD), ("data", Payload)]


if WIN:
    user = C.WinDLL("user32", use_last_error=True)
    gdi = C.WinDLL("gdi32", use_last_error=True)

    def signature(lib, name, result, *args):
        f = getattr(lib, name)
        f.restype = result
        f.argtypes = args
        return f

    foreground = signature(user, "GetForegroundWindow", HANDLE)
    get_title = signature(user, "GetWindowTextW", C.c_int, HANDLE, C.c_wchar_p, C.c_int)
    get_class = signature(user, "GetClassNameW", C.c_int, HANDLE, C.c_wchar_p, C.c_int)
    get_client = signature(user, "GetClientRect", BOOL, HANDLE, C.POINTER(Rect))
    to_screen = signature(user, "ClientToScreen", BOOL, HANDLE, C.POINTER(Point))
    get_cursor = signature(user, "GetCursorPos", BOOL, C.POINTER(Point))
    set_cursor = signature(user, "SetCursorPos", BOOL, C.c_int, C.c_int)
    at_point = signature(user, "WindowFromPoint", HANDLE, Point)
    root_of = signature(user, "GetAncestor", HANDLE, HANDLE, UINT)
    key_state = signature(user, "GetAsyncKeyState", C.c_int16, C.c_int)
    send_input = signature(user, "SendInput", UINT, UINT, C.POINTER(Input), C.c_int)
    get_dc = signature(user, "GetDC", HANDLE, HANDLE)
    release_dc = signature(user, "ReleaseDC", C.c_int, HANDLE, HANDLE)
    memory_dc = signature(gdi, "CreateCompatibleDC", HANDLE, HANDLE)
    make_bitmap = signature(gdi, "CreateDIBSection", HANDLE, HANDLE,
                            C.POINTER(BitmapInfo), UINT, C.POINTER(HANDLE), HANDLE, DWORD)
    select_object = signature(gdi, "SelectObject", HANDLE, HANDLE, HANDLE)
    blit = signature(gdi, "BitBlt", BOOL, HANDLE, C.c_int, C.c_int, C.c_int, C.c_int,
                     HANDLE, C.c_int, C.c_int, DWORD)
    flush = signature(gdi, "GdiFlush", BOOL)
    delete_dc = signature(gdi, "DeleteDC", BOOL, HANDLE)
    delete_object = signature(gdi, "DeleteObject", BOOL, HANDLE)


def dpi_aware():
    if WIN:
        try:
            signature(user, "SetProcessDpiAwarenessContext", BOOL, HANDLE)(HANDLE(-4))
        except AttributeError:
            user.SetProcessDPIAware()


def down(vk):
    return WIN and bool(key_state(vk) & 0x8000)


def stop_key():
    return down(0x78) or down(0x1B)  # F9 or Escape


def game_in_front():
    if not WIN:
        return None
    hwnd = foreground()
    if not hwnd:
        return None
    cls, name = C.create_unicode_buffer(256), C.create_unicode_buffer(512)
    get_class(hwnd, cls, len(cls))
    get_title(hwnd, name, len(name))
    if cls.value.upper() == "FFXIVGAME" or name.value.strip().upper() in ("FINAL FANTASY XIV", "FFXIV"):
        return hwnd
    return None


def geometry(hwnd):
    rect, origin = Rect(), Point()
    if not get_client(hwnd, C.byref(rect)) or not to_screen(hwnd, C.byref(origin)):
        raise Halt("Cannot read the game window position.")
    return (origin.x, origin.y), (rect.right - rect.left, rect.bottom - rect.top)


def cursor():
    p = Point()
    if not get_cursor(C.byref(p)):
        raise Halt("Cannot read the cursor.")
    return p.x, p.y


def capture(x, y, width, height):
    """Read a rectangle of visible pixels into a local grayscale frame."""
    dc = get_dc(None)
    if not dc:
        raise Halt("Screen unavailable. Use borderless or windowed mode.")
    mem = bmp = old = None
    try:
        mem = memory_dc(dc)
        header = BitmapInfo(40, width, -height, 1, 32, 0)
        bits = HANDLE()
        bmp = make_bitmap(dc, C.byref(header), 0, C.byref(bits), None, 0)
        if not mem or not bmp or not bits.value:
            raise Halt("Could not allocate a screen sample.")
        old = select_object(mem, bmp)
        if not old or not blit(mem, 0, 0, width, height, dc,
                               x, y, 0x00CC0020) or not flush():
            raise Halt("Screen capture failed. Try borderless mode.")
        raw = C.string_at(bits, width*height*4)
        return Frame(width,height,raw[1::4])  # Green channel preserves light text contrast.
    finally:
        if old:
            select_object(mem, old)
        if bmp:
            delete_object(bmp)
        if mem:
            delete_dc(mem)
        release_dc(None, dc)


@dataclass(frozen=True)
class Window:
    hwnd: int
    origin: tuple
    size: tuple

    @classmethod
    def bind(cls):
        if not WIN:
            raise Halt("Live control needs Windows. Try the practice run.")
        hwnd = game_in_front()
        if not hwnd:
            raise Halt("Focus the FFXIV game window first.")
        return cls(hwnd, *geometry(hwnd))

    def guard(self):
        if stop_key():
            raise Halt("Stopped by F9 or Esc.")
        if game_in_front() != self.hwnd:
            raise Halt("Game lost focus. Run stopped.")
        if geometry(self.hwnd) != (self.origin, self.size):
            raise Halt("Game window moved or resized. Start again.")

SCANS = {**{str(i): i+1 for i in range(1,10)}, "0":11, "ctrl":29, "a":30, "back":14}


def key_event(key, up=False):
    v = Input()
    v.kind = 1
    v.data.keyboard = KeyInput(0, SCANS[key], 0x0008 | (0x0002 if up else 0), 0, 0)
    return v


def mouse_event(up=False, right=False):
    v = Input()
    v.kind = 0
    v.data.mouse = MouseInput(0, 0, 0, (16 if up else 8) if right else (4 if up else 2), 0, 0)
    return v


def send(event):
    if send_input(1, C.byref(event), C.sizeof(Input)) != 1:
        raise Halt("Windows did not accept input. Check the game and app privilege levels.")


class Desktop:
    """Only bind explicitly started sessions to the foreground game window."""
    def __init__(self,cancel,expected=None):
        self.cancel=cancel
        self.target=Window.bind()
        self.size=self.target.size
        if expected and tuple(expected)!=self.size:
            raise Halt('Client size changed. Restore your original resolution.')
        self.held=[]
        self.guard()

    def guard(self):
        if self.cancel.is_set():
            raise Halt('Stopped by user.')
        self.target.guard()

    def sleep(self,delay):
        end=time.monotonic()+delay
        while True:
            self.guard()
            left=end-time.monotonic()
            if left<=0:
                return
            self.cancel.wait(min(.025,left))

    def point(self,xy):
        self.guard()
        x,y=xy
        w,h=self.size
        if not (0<=x<w and 0<=y<h):
            raise Halt('Point is outside the client area.')
        sx,sy=self.target.origin[0]+x,self.target.origin[1]+y
        if root_of(at_point(Point(sx,sy)),2)!=self.target.hwnd:
            raise Halt('An overlay covers the selected control.')
        return sx,sy

    def frame(self):
        self.guard()
        out=capture(*self.target.origin,*self.size)
        self.guard()
        return out

    def safe(self):
        self.guard()
        if any(down(v) for v in (1,2,0x10,0x11,0x12,0x5B,0x5C)):
            raise Halt('Release the mouse buttons and modifier keys before starting.')

    def click(self,xy,action='Left'):
        self.safe()
        loc=self.point(xy)
        if not set_cursor(*loc):
            raise Halt('Cursor unavailable.')
        self.sleep(.09)
        for i in range(2 if action=='Double' else 1):
            if i:
                self.sleep(.08)
            self.safe()
            if cursor()!=self.point(xy):
                raise Halt('Cursor moved. Click canceled.')
            right=action=='Right'
            send(mouse_event(False,right))
            try:
                self.sleep(.065)
            finally:
                send(mouse_event(True,right))
        self.guard()
        # Clear hover effects and tooltips.
        quiet=(self.size[0]//2, max(3,self.size[1]-8))
        set_cursor(*self.point(quiet))

    def press(self,key):
        self.guard()
        send(key_event(key))
        self.held.append(key)

    def up(self,key):
        send(key_event(key,True))
        self.held.remove(key)

    def type_price(self,unit):
        if type(unit) is not int or not 1<=unit<=999999999:
            raise Halt('Invalid asking price.')
        self.safe()
        try:
            self.press('ctrl')
            self.sleep(.055)
            self.press('a')
            self.sleep(.055)
            self.up('a')
            self.up('ctrl')
            for key in ['back',*str(unit)]:
                self.sleep(.04)
                self.press(key)
                self.sleep(.055)
                self.up(key)
        finally:
            errors=[]
            for key in self.held[::-1]:
                try:
                    self.up(key)
                except Halt:
                    errors.append(key)
            if errors:
                raise Halt('Release these keys manually: '+', '.join(errors))
