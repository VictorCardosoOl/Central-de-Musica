"""
Script de Empacotamento Desktop Nativo (PyInstaller + WebView2 + FFmpeg Embutido):
Gera o executável standalone `dist/CentralDeMusica/CentralDeMusica.exe` sem janela de console (`--windowed`).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg


def build() -> None:
    project_dir = Path(__file__).parent.resolve()
    ffmpeg_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    ffmpeg_local = project_dir / "ffmpeg.exe"
    ui_dir = project_dir / "ui"

    if not ui_dir.is_dir():
        raise FileNotFoundError(f"Diretório de interface WebView2 não encontrado: {ui_dir}")

    print(f"[1/3] Copiando FFmpeg de {ffmpeg_src} para {ffmpeg_local}...")
    shutil.copy2(ffmpeg_src, ffmpeg_local)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name",
        "CentralDeMusica",
        "--add-data",
        f"{ui_dir};ui/",
        "--add-binary",
        f"{ffmpeg_local};.",
        "--hidden-import",
        "webview",
        "--hidden-import",
        "clr_loader",
        "--hidden-import",
        "pythonnet",
        str(project_dir / "app.py"),
    ]

    try:
        print("[2/3] Executando PyInstaller (Central Studio Pro 7.0 WebView2 + FFmpeg)...")
        subprocess.run(cmd, check=True, cwd=str(project_dir))
    finally:
        if ffmpeg_local.exists():
            ffmpeg_local.unlink()

    exe_path = project_dir / "dist" / "CentralDeMusica" / "CentralDeMusica.exe"
    print(f"\n[3/3] Build concluído com sucesso! Executável gerado em:\n{exe_path}")


if __name__ == "__main__":
    build()
