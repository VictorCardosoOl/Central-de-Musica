import os
import shutil
import subprocess
import sys
from pathlib import Path
import imageio_ffmpeg
import customtkinter


def build():
    project_dir = Path(__file__).parent.resolve()
    ffmpeg_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    ffmpeg_local = project_dir / "ffmpeg.exe"

    print(f"Copiando FFmpeg de {ffmpeg_src} para {ffmpeg_local}...")
    shutil.copy2(ffmpeg_src, ffmpeg_local)

    ctk_dir = Path(customtkinter.__file__).parent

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
        f"{ctk_dir};customtkinter/",
        "--add-binary",
        f"{ffmpeg_local};.",
        str(project_dir / "app.py"),
    ]

    print("Executando PyInstaller...")
    subprocess.run(cmd, check=True, cwd=str(project_dir))

    # Remove a cópia temporária da raiz (já está dentro de dist/CentralDeMusica)
    if ffmpeg_local.exists():
        ffmpeg_local.unlink()

    exe_path = project_dir / "dist" / "CentralDeMusica" / "CentralDeMusica.exe"
    print(f"\nBuild concluído com sucesso! Executável gerado em:\n{exe_path}")


if __name__ == "__main__":
    build()
