"""Utilitários de runtime desktop, resolução de recursos PyInstaller, FFmpeg e Explorer."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

_LOGGER = logging.getLogger("central_studio.runtime")


class QueueCancelledError(Exception):
    """Interrompe imediatamente um download ativo."""


def get_resource_base_dir() -> Path:
    """Resolve a raiz de recursos tanto em execução empacotada (`sys._MEIPASS`) quanto em dev."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))).resolve()
    return Path(__file__).resolve().parents[3]


def get_ui_dir() -> Path:
    """Resolve o diretório da interface compartilhada (empacotada em `ui/` ou em `packages/studio-ui/`)."""
    base_dir = get_resource_base_dir()
    bundled_ui = base_dir / "ui"
    if bundled_ui.is_dir():
        return bundled_ui
    return base_dir / "packages" / "studio-ui"


def get_ffmpeg_path() -> str | None:
    """Localiza o binário FFmpeg embutido no pacote ou no sistema."""
    if getattr(sys, "frozen", False):
        bundled = get_resource_base_dir() / "ffmpeg.exe"
        if bundled.exists():
            return str(bundled)

    local_ff = get_resource_base_dir() / "ffmpeg.exe"
    if local_ff.exists():
        return str(local_ff)

    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.exists(exe):
                return exe
        except Exception as exc:
            _LOGGER.debug("Falha ao localizar ffmpeg via imageio_ffmpeg: %s", exc)

    sys_ff = shutil.which("ffmpeg")
    if sys_ff and os.path.exists(sys_ff):
        return sys_ff
    return None


def open_in_windows_explorer(path: Path) -> None:
    """Abre arquivo ou pasta no Windows Explorer escapando caracteres como vírgula e espaços."""
    if os.name != "nt":
        return
    resolved = path.resolve()
    if resolved.is_file():
        subprocess.Popen(["explorer.exe", f'/select,"{resolved}"'])
    elif resolved.exists():
        os.startfile(str(resolved))
