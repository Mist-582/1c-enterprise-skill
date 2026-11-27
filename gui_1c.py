# -*- coding: utf-8 -*-
"""
Модуль визуального контроля и управления окнами 1С:Предприятие 8.3 и Рабочим столом Windows.
Позволяет делать скриншоты экрана или окна 1С, управлять окнами (фокус, разворачивание, закрытие),
нажимать горячие клавиши 1С (F5, F7, Ctrl+F7, Enter и т.д.), кликать мышью и вводить русский текст.
"""

import ctypes
import ctypes.wintypes
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

import psutil
import win32api
import win32clipboard
import win32con
import win32gui
import win32process
import win32ui
from PIL import Image, ImageGrab

# Включаем DPI Awareness, чтобы координаты и скриншоты были 1:1 с реальным разрешением экрана
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# По умолчанию сохраняем скриншоты во временную папку ОС (%TEMP%\1c_screenshots),
# чтобы никогда не засорять эталонную папку скилла (G:\УКГП\ТРиЗБД\1C_Skill) или корень проекта!
DEFAULT_SCREENSHOT_DIR = os.path.join(tempfile.gettempdir(), "1c_screenshots")

ONEC_PROCESS_NAMES = {
    "1cv8t.exe",
    "1cv8.exe",
    "1cv8ct.exe",
    "1cv8c.exe",
    "1cv8st.exe",
    "1cv8s.exe",
    "1cestartt.exe",
    "1cestart.exe",
}


def list_windows(only_1c: bool = True, title_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    """Возвращает список видимых окон (по умолчанию только окна процессов 1С)."""
    results: List[Dict[str, Any]] = []

    def enum_cb(hwnd: int, _: Any) -> bool:
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd)
            if not title:
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            proc_name = ""
            try:
                proc_name = psutil.Process(pid).name().lower()
            except Exception:
                pass

            if (
                only_1c
                and proc_name not in ONEC_PROCESS_NAMES
                and "1с" not in title.lower()
                and "конфигуратор" not in title.lower()
            ):
                return True
            if title_filter and title_filter.lower() not in title.lower():
                return True

            rect = win32gui.GetWindowRect(hwnd)
            left, top, right, bottom = rect
            if right - left <= 0 or bottom - top <= 0:
                return True
            results.append(
                {
                    "hwnd": hwnd,
                    "pid": pid,
                    "process": proc_name,
                    "title": title,
                    "rect": {
                        "left": left,
                        "top": top,
                        "right": right,
                        "bottom": bottom,
                        "width": right - left,
                        "height": bottom - top,
                    },
                }
            )
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(enum_cb, None)
    except Exception:
        pass
    return results


def dismiss_educational_dialog(timeout_sec: float = 5.0) -> Dict[str, Any]:
    """
    Автоматически обнаруживает и закрывает модальное стартовое окно учебной версии
    «1С:Предприятие (учебная версия)» (кнопка ОК / клавиша Enter), которое блокирует
    запуск и перекрывает скриншоты главного окна.
    """
    deadline = time.time() + max(0.0, timeout_sec)
    dismissed: List[Dict[str, Any]] = []

    while True:
        found_dialog = None
        for w in list_windows(only_1c=True):
            title_low = w["title"].lower()
            if "учебная версия" in title_low or (
                w["rect"]["width"] < 600 and w["rect"]["height"] < 320 and "1с:предприятие" in title_low
            ):
                found_dialog = w
                break

        if found_dialog:
            hwnd = found_dialog["hwnd"]
            try:
                # Пытаемся найти дочернюю кнопку ОК и нажать BM_CLICK, а также отправить Enter
                def _click_ok_btn(child_hwnd: int, _: Any) -> bool:
                    try:
                        cls_name = win32gui.GetClassName(child_hwnd)
                        txt = win32gui.GetWindowText(child_hwnd).strip().upper()
                        if "BUTTON" in cls_name.upper() and txt in ("ОК", "OK", "ДА", ""):
                            win32gui.PostMessage(child_hwnd, win32con.BM_CLICK, 0, 0)
                    except Exception:
                        pass
                    return True

                try:
                    win32gui.EnumChildWindows(hwnd, _click_ok_btn, None)
                except Exception:
                    pass

                win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
                time.sleep(0.05)
                win32gui.PostMessage(hwnd, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
                dismissed.append(found_dialog)
                time.sleep(0.35)
            except Exception:
                pass

        if time.time() >= deadline:
            break
        if dismissed and not found_dialog:
            break
        time.sleep(0.25)

    return {"ok": True, "dismissed_count": len(dismissed), "dialogs": dismissed}


def wait_for_1c_ready(
    timeout_sec: float = 25.0,
    target_title: Optional[str] = None,
    pid: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Ожидает завершения стартовой заставки «Загрузка конфигурационной информации...» и появления
    полноценного рабочего окна 1С:Предприятие (параллельно закрывая модальное окно учебной версии).
    Если передан pid и процесс завершился сам (например, после ЗавершитьРаботуСистемы в test-bsl),
    немедленно возвращает управление без лишнего ожидания.
    """
    start_ts = time.time()
    deadline = start_ts + max(1.0, timeout_sec)
    ready_window = None
    saw_loading_splash = False

    while time.time() < deadline:
        if pid is not None and not psutil.pid_exists(pid):
            return {
                "ok": True,
                "process_exited": True,
                "elapsed_sec": round(time.time() - start_ts, 2),
                "saw_loading_splash": saw_loading_splash,
            }

        dismiss_educational_dialog(timeout_sec=0.25)
        wins = list_windows(only_1c=True)

        loading_active = False
        candidates = []
        for w in wins:
            t_low = w["title"].lower()
            if (
                "загрузка конфигурационной информации" in t_low
                or "выполняется обновление" in t_low
                or "учебная версия" in t_low
            ):
                if "загрузка конфигурационной информации" in t_low or "выполняется обновление" in t_low:
                    loading_active = True
                    saw_loading_splash = True
                continue
            if target_title and target_title.lower() not in t_low:
                continue
            if w["rect"]["width"] >= 420 and w["rect"]["height"] >= 260:
                candidates.append(w)

        if candidates and not loading_active:
            ready_window = candidates[0]
            time.sleep(0.6)
            break

        time.sleep(0.4)

    return {
        "ok": ready_window is not None,
        "process_exited": False,
        "elapsed_sec": round(time.time() - start_ts, 2),
        "saw_loading_splash": saw_loading_splash,
        "window": ready_window,
    }


def focus_window(
    hwnd: Optional[int] = None,
    title_filter: Optional[str] = None,
    maximize: bool = False,
) -> Dict[str, Any]:
    """Выводит окно 1С (или указанное окно) на передний план, предварительно закрывая окно учебной версии."""
    if not title_filter or "учебная версия" not in title_filter.lower():
        dismiss_educational_dialog(timeout_sec=0.4)
        # Если в этот момент висит окно "Загрузка конфигурационной информации...", подождем его завершения
        curr_1c = list_windows(only_1c=True)
        if any("загрузка конфигурационной информации" in w["title"].lower() for w in curr_1c):
            wait_for_1c_ready(timeout_sec=20.0, target_title=title_filter)

    target = None
    if hwnd:
        for w in list_windows(only_1c=False):
            if w["hwnd"] == hwnd:
                target = w
                break
    else:
        wins = list_windows(only_1c=True, title_filter=title_filter)
        if not wins and title_filter:
            wins = list_windows(only_1c=False, title_filter=title_filter)
        if wins:
            # Предпочитаем главное окно 1С маленьким модальным диалогам
            main_wins = [
                w for w in wins
                if "учебная версия" not in w["title"].lower() and w["rect"]["width"] >= 500
            ]
            target = main_wins[0] if main_wins else wins[0]

    if not target:
        return {"ok": False, "error": "Целевое окно не найдено."}

    h = target["hwnd"]
    try:
        if win32gui.IsIconic(h):
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
        elif maximize:
            win32gui.ShowWindow(h, win32con.SW_MAXIMIZE)
        else:
            win32gui.ShowWindow(h, win32con.SW_SHOW)
    except Exception:
        pass

    try:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32gui.SetForegroundWindow(h)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.2)
    except Exception:
        pass

    try:
        rect = win32gui.GetWindowRect(h)
        target["rect"] = {
            "left": rect[0],
            "top": rect[1],
            "right": rect[2],
            "bottom": rect[3],
            "width": rect[2] - rect[0],
            "height": rect[3] - rect[1],
        }
    except Exception:
        pass
    return {"ok": True, "window": target}


def capture_hwnd_image(hwnd: int) -> Optional[Image.Image]:
    """Захватывает изображение конкретного окна по его HWND через Win32 PrintWindow."""
    try:
        rect = win32gui.GetWindowRect(hwnd)
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        if w <= 0 or h <= 0:
            return None
        hwndDC = win32gui.GetWindowDC(hwnd)
        mfcDC = win32ui.CreateDCFromHandle(hwndDC)
        saveDC = mfcDC.CreateCompatibleDC()
        saveBitMap = win32ui.CreateBitmap()
        saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
        saveDC.SelectObject(saveBitMap)
        res = ctypes.windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 2)
        if not res:
            ctypes.windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 0)
        bmpinfo = saveBitMap.GetInfo()
        bmpstr = saveBitMap.GetBitmapBits(True)
        im = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr,
            "raw",
            "BGRX",
            0,
            1,
        ).copy()
        win32gui.DeleteObject(saveBitMap.GetHandle())
        saveDC.DeleteDC()
        mfcDC.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwndDC)
        return im
    except Exception:
        return None


def take_screenshot(
    output_path: Optional[str] = None,
    window_only: bool = False,
    title_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Делает скриншот всего Рабочего стола или конкретного окна 1С и сохраняет его в PNG.
    Работает даже в фоновых сессиях за счет использования Win32 PrintWindow.
    """
    os.makedirs(DEFAULT_SCREENSHOT_DIR, exist_ok=True)
    if not output_path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = os.path.join(DEFAULT_SCREENSHOT_DIR, f"screen_{ts}.png")
    else:
        output_path = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    win_info = None
    img = None

    if not title_filter or "учебная версия" not in title_filter.lower():
        dismiss_educational_dialog(timeout_sec=0.4)
        # Если в этот момент висит окно "Загрузка конфигурационной информации...", подождем его завершения
        curr_1c = list_windows(only_1c=True)
        if any("загрузка конфигурационной информации" in w["title"].lower() for w in curr_1c):
            wait_for_1c_ready(timeout_sec=20.0, target_title=title_filter)

    if window_only:
        res = focus_window(title_filter=title_filter)
        if res.get("ok"):
            win_info = res["window"]
            img = capture_hwnd_image(win_info["hwnd"])

    if img is None:
        try:
            bbox = None
            if window_only and win_info:
                r = win_info["rect"]
                bbox = (max(0, r["left"]), max(0, r["top"]), r["right"], r["bottom"])
            img = ImageGrab.grab(bbox=bbox, all_screens=True)
        except Exception:
            # Fallback: композитный снимок всех видимых окон Рабочего стола в Z-порядке
            sw = ctypes.windll.user32.GetSystemMetrics(0) or 1920
            sh = ctypes.windll.user32.GetSystemMetrics(1) or 1080
            canvas = Image.new("RGB", (sw, sh), (30, 30, 30))
            all_wins = list_windows(only_1c=False)
            for w in reversed(all_wins):
                if win32gui.IsIconic(w["hwnd"]):
                    continue
                w_img = capture_hwnd_image(w["hwnd"])
                if w_img:
                    canvas.paste(w_img, (w["rect"]["left"], w["rect"]["top"]))
            img = canvas

    img.save(output_path, "PNG")
    return {
        "ok": True,
        "path": output_path,
        "width": img.width,
        "height": img.height,
        "window_only": window_only,
        "window": win_info,
    }


def close_1c_processes(force: bool = True) -> Dict[str, Any]:
    """
    Закрывает все запущенные процессы 1С (необходимо перед пакетной выгрузкой/загрузкой XML,
    чтобы снять блокировку с 1Cv8.1CD).
    """
    closed = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if pname in ONEC_PROCESS_NAMES:
                pid = proc.info["pid"]
                if force:
                    proc.kill()
                else:
                    proc.terminate()
                closed.append({"pid": pid, "name": pname})
        except Exception:
            pass
    if closed:
        time.sleep(0.5)
    return {"ok": True, "closed_processes": closed}


def _find_child_at_screen_pt(parent_hwnd: int, sx: int, sy: int) -> int:
    """Рекурсивно находит дочернее окно в экранных координатах (sx, sy)."""
    curr = parent_hwnd
    flags = win32con.CWP_SKIPINVISIBLE | win32con.CWP_SKIPDISABLED
    while True:
        try:
            cx, cy = win32gui.ScreenToClient(curr, (int(sx), int(sy)))
            pt = ctypes.wintypes.POINT(int(cx), int(cy))
            child = ctypes.windll.user32.ChildWindowFromPointEx(curr, pt, flags)
            if not child or child == curr:
                break
            curr = child
        except Exception:
            break
    return curr


def click_at(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    move_delay: float = 0.1,
) -> Dict[str, Any]:
    """
    Выполняет клик мышью по координатам (x, y).
    Автоматически использует аппаратный клик (если доступен) и оконные сообщения WM_LBUTTONDOWN/UP,
    поэтому работает как на обычном Рабочем столе, так и в фоновом десктопе.
    """
    used_method = "postmessage"
    try:
        win32api.SetCursorPos((int(x), int(y)))
        time.sleep(move_delay)
        if button == "right":
            down_flag, up_flag = win32con.MOUSEEVENTF_RIGHTDOWN, win32con.MOUSEEVENTF_RIGHTUP
        else:
            down_flag, up_flag = win32con.MOUSEEVENTF_LEFTDOWN, win32con.MOUSEEVENTF_LEFTUP
        clicks = 2 if double else 1
        for _ in range(clicks):
            win32api.mouse_event(down_flag, int(x), int(y), 0, 0)
            time.sleep(0.05)
            win32api.mouse_event(up_flag, int(x), int(y), 0, 0)
            if double:
                time.sleep(0.08)
        used_method = "mouse_event"
    except Exception:
        pass

    wins = list_windows(only_1c=True)
    if not wins:
        wins = list_windows(only_1c=False)
    target_hwnd = None
    if wins:
        root_hwnd = wins[0]["hwnd"]
        target_hwnd = _find_child_at_screen_pt(root_hwnd, int(x), int(y))
        try:
            cx, cy = win32gui.ScreenToClient(target_hwnd, (int(x), int(y)))
            lparam = win32api.MAKELONG(cx, cy)
            win32gui.PostMessage(target_hwnd, win32con.WM_MOUSEMOVE, 0, lparam)
            if button == "right":
                down_msg = win32con.WM_RBUTTONDOWN
                up_msg = win32con.WM_RBUTTONUP
                dbl_msg = win32con.WM_RBUTTONDBLCLK
                wparam = win32con.MK_RBUTTON
            else:
                down_msg = win32con.WM_LBUTTONDOWN
                up_msg = win32con.WM_LBUTTONUP
                dbl_msg = win32con.WM_LBUTTONDBLCLK
                wparam = win32con.MK_LBUTTON

            win32gui.PostMessage(target_hwnd, down_msg, wparam, lparam)
            time.sleep(0.05)
            win32gui.PostMessage(target_hwnd, up_msg, 0, lparam)
            if double:
                time.sleep(0.05)
                win32gui.PostMessage(target_hwnd, dbl_msg, wparam, lparam)
                time.sleep(0.05)
                win32gui.PostMessage(target_hwnd, up_msg, 0, lparam)
        except Exception:
            pass

    return {
        "ok": True,
        "x": x,
        "y": y,
        "button": button,
        "double": double,
        "method": used_method,
        "target_hwnd": target_hwnd,
    }


def paste_text(text: str, press_enter: bool = False) -> Dict[str, Any]:
    """
    Вводит любой текст (включая кириллицу) через буфер обмена Windows (Ctrl+V),
    что гарантирует 100% корректный ввод русских букв независимо от раскладки клавиатуры.
    """
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()

    time.sleep(0.05)
    # Нажимаем Ctrl+V
    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    win32api.keybd_event(ord("V"), 0, 0, 0)
    time.sleep(0.05)
    win32api.keybd_event(ord("V"), 0, win32con.KEYEVENTF_KEYUP, 0)
    win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.1)

    if press_enter:
        send_hotkey("ENTER")

    return {"ok": True, "typed_text": text, "press_enter": press_enter}


VK_MAP = {
    "ENTER": win32con.VK_RETURN,
    "RETURN": win32con.VK_RETURN,
    "ESC": win32con.VK_ESCAPE,
    "ESCAPE": win32con.VK_ESCAPE,
    "TAB": win32con.VK_TAB,
    "SPACE": win32con.VK_SPACE,
    "BACKSPACE": win32con.VK_BACK,
    "DELETE": win32con.VK_DELETE,
    "DEL": win32con.VK_DELETE,
    "INSERT": win32con.VK_INSERT,
    "INS": win32con.VK_INSERT,
    "UP": win32con.VK_UP,
    "DOWN": win32con.VK_DOWN,
    "LEFT": win32con.VK_LEFT,
    "RIGHT": win32con.VK_RIGHT,
    "HOME": win32con.VK_HOME,
    "END": win32con.VK_END,
    "PGUP": win32con.VK_PRIOR,
    "PGDN": win32con.VK_NEXT,
    "F1": win32con.VK_F1,
    "F2": win32con.VK_F2,
    "F3": win32con.VK_F3,
    "F4": win32con.VK_F4,
    "F5": win32con.VK_F5,
    "F6": win32con.VK_F6,
    "F7": win32con.VK_F7,
    "F8": win32con.VK_F8,
    "F9": win32con.VK_F9,
    "F10": win32con.VK_F10,
    "F11": win32con.VK_F11,
    "F12": win32con.VK_F12,
    "CTRL": win32con.VK_CONTROL,
    "CONTROL": win32con.VK_CONTROL,
    "ALT": win32con.VK_MENU,
    "SHIFT": win32con.VK_SHIFT,
}


def send_hotkey(hotkey: str, focus_title: Optional[str] = None) -> Dict[str, Any]:
    """
    Отправляет комбинацию клавиш (например: 'F5', 'F7', 'CTRL+S', 'ALT+F4', 'CTRL+SHIFT+S', 'ENTER').
    Если указан focus_title, сначала активирует соответствующее окно.
    """
    if focus_title:
        focus_window(title_filter=focus_title)

    parts = [p.strip().upper() for p in hotkey.split("+") if p.strip()]
    codes = []
    for p in parts:
        if p in VK_MAP:
            codes.append(VK_MAP[p])
        elif len(p) == 1:
            codes.append(ord(p))
        else:
            return {"ok": False, "error": f"Неизвестная клавиша: {p}"}

    for code in codes:
        win32api.keybd_event(code, 0, 0, 0)
        time.sleep(0.03)
    for code in reversed(codes):
        win32api.keybd_event(code, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.03)

    return {"ok": True, "hotkey": hotkey}
