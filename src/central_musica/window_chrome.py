"""
Integração de Chrome Nativo Windows 11 (Win32 DWM + WM_SETICON + AppUserModelID).
Harmoniza a barra de título e o ícone da janela WebView2 com o tema ativo do Central Studio.
"""

from __future__ import annotations

import os
from pathlib import Path
import re

from diagnostics import log_event

# Constantes Win32 DWM (Windows 10 20H1+ e Windows 11 Build 22000+)
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

THEME_CHROME_PALETTES: dict[str, dict[str, str | bool]] = {
    "alabaster": {
        "caption": "#0F1F18",
        "text": "#F2FAF6",
        "border": "#1E3A2D",
        "dark_mode": True,
    },
    "crystal": {
        "caption": "#0A1410",
        "text": "#F2FAF6",
        "border": "#1B3529",
        "dark_mode": True,
    },
    "editorial": {
        "caption": "#13261E",
        "text": "#F5FBF8",
        "border": "#244436",
        "dark_mode": True,
    },
}

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
# Mantém referências dos HICONs vivos durante todo o ciclo de vida da janela.
_LOADED_HICONS: list[int] = []


def hex_to_colorref(hex_color: str) -> int:
    """Converte `#RRGGBB` para `COLORREF` do Win32 (`0x00BBGGRR`)."""
    m = _HEX_COLOR_RE.match((hex_color or "").strip())
    if not m:
        raise ValueError(f"Cor hexadecimal inválida para COLORREF Win32: {hex_color!r}")
    rgb = m.group(1)
    r = int(rgb[0:2], 16)
    g = int(rgb[2:4], 16)
    b = int(rgb[4:6], 16)
    return (b << 16) | (g << 8) | r


def set_windows_app_user_model_id(
    app_id: str = "CentralStudio.CentralDeMusica.Desktop.7",
) -> bool:
    """Define AppUserModelID explícito para exibir o ícone próprio na barra de tarefas."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        rc = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return rc == 0
    except Exception:
        return False


def find_process_window_hwnd(title_prefix: str = "Central Studio") -> int | None:
    """Localiza o HWND da janela principal pertencente ao processo atual."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        current_pid = os.getpid()
        matched_hwnd: list[int] = []
        fallback_hwnd: list[int] = []

        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd: int, _lparam: int) -> bool:
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != current_pid:
                return True
            if user32.GetParent(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value.startswith(title_prefix):
                matched_hwnd.append(int(hwnd))
                return False
            if user32.IsWindowVisible(hwnd):
                fallback_hwnd.append(int(hwnd))
            return True

        user32.EnumWindows(enum_proc(_cb), 0)
        if matched_hwnd:
            return matched_hwnd[0]
        if fallback_hwnd:
            return fallback_hwnd[0]
        return None
    except Exception:
        return None


def _set_dwm_int_attr(dwmapi: object, hwnd: int, attr: int, value: int) -> None:
    import ctypes

    c_val = ctypes.c_int(value)
    dwmapi.DwmSetWindowAttribute(  # type: ignore[attr-defined]
        hwnd,
        attr,
        ctypes.byref(c_val),
        ctypes.sizeof(c_val),
    )


def apply_windows_titlebar_and_icon(
    theme_key: str = "alabaster",
    icon_path: Path | None = None,
    hwnd: int | None = None,
    title_prefix: str = "Central Studio",
) -> bool:
    """Aplica cor DWM da barra de título e ícone `.ico` na janela nativa Windows."""
    if os.name != "nt":
        return False

    target_hwnd = hwnd or find_process_window_hwnd(title_prefix=title_prefix)
    if not target_hwnd:
        return False

    import ctypes
    from ctypes import wintypes

    palette = THEME_CHROME_PALETTES.get(theme_key, THEME_CHROME_PALETTES["alabaster"])
    applied_any = False

    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

        for attr, val in (
            (DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if palette["dark_mode"] else 0),
            (DWMWA_CAPTION_COLOR, hex_to_colorref(str(palette["caption"]))),
            (DWMWA_TEXT_COLOR, hex_to_colorref(str(palette["text"]))),
            (DWMWA_BORDER_COLOR, hex_to_colorref(str(palette["border"]))),
        ):
            try:
                _set_dwm_int_attr(dwmapi, target_hwnd, attr, val)
                applied_any = True
            except Exception as exc:
                log_event("DEBUG", f"Atributo DWM {attr} ignorado nesta versão do Windows: {exc}")
                continue
    except Exception as exc:
        log_event("DEBUG", f"API dwmapi indisponível para estilizar barra de título: {exc}")

    if icon_path is not None:
        ico_file = Path(icon_path)
        if ico_file.is_file():
            try:
                user32 = ctypes.windll.user32
                user32.LoadImageW.argtypes = [
                    wintypes.HINSTANCE,
                    wintypes.LPCWSTR,
                    wintypes.UINT,
                    ctypes.c_int,
                    ctypes.c_int,
                    wintypes.UINT,
                ]
                user32.LoadImageW.restype = wintypes.HANDLE
                user32.SendMessageW.argtypes = [
                    wintypes.HWND,
                    wintypes.UINT,
                    wintypes.WPARAM,
                    wintypes.LPARAM,
                ]
                user32.SendMessageW.restype = wintypes.LPARAM

                ico_str = str(ico_file.resolve())
                h_small = user32.LoadImageW(None, ico_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
                h_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
                if h_small:
                    _LOADED_HICONS.append(int(h_small))
                    user32.SendMessageW(target_hwnd, WM_SETICON, ICON_SMALL, int(h_small))
                    applied_any = True
                if h_big:
                    _LOADED_HICONS.append(int(h_big))
                    user32.SendMessageW(target_hwnd, WM_SETICON, ICON_BIG, int(h_big))
                    applied_any = True
            except Exception as exc:
                log_event("DEBUG", f"Falha ao aplicar ícone WM_SETICON na janela: {exc}")

    try:
        ctypes.windll.user32.SetWindowPos(
            target_hwnd,
            0,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
    except Exception as exc:
        log_event("DEBUG", f"SetWindowPos FRAMECHANGED falhou: {exc}")

    return applied_any
