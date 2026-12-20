"""
Script de Empacotamento Desktop Nativo (PyInstaller + WebView2 + FFmpeg Embutido):
Gera o executável standalone `dist/CentralDeMusica/CentralDeMusica.exe` sem janela de console (`--windowed`),
com `--onedir`, `--noupx`, exclusão de módulos pesados desnecessários e metadados de versão Windows.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

_DESKTOP_DIR = Path(__file__).resolve().parent
_CORE_DIR = _DESKTOP_DIR / "central_musica"
for _p in (str(_DESKTOP_DIR), str(_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from diagnostics import APP_VERSION

EXCLUDED_MODULES = (
    "tkinter",
    "_tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "pytest",
    "test",
)


def _parse_version_tuple(version: str) -> tuple[int, int, int, int]:
    parts: list[int] = []
    for seg in (version or "1.0.0").split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def render_windows_version_info(version: str = APP_VERSION) -> str:
    """Gera manifesto `VSVersionInfo` para reduzir alertas do Defender/SmartScreen."""
    v = _parse_version_tuple(version)
    v_str = ".".join(str(x) for x in v)
    return f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v},
    prodvers={v},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '041604B0',
        [
          StringStruct('CompanyName', 'Central Studio'),
          StringStruct('FileDescription', 'Central Studio Pro — Música, Vídeo & Curadoria'),
          StringStruct('FileVersion', '{v_str}'),
          StringStruct('InternalName', 'CentralDeMusica'),
          StringStruct('OriginalFilename', 'CentralDeMusica.exe'),
          StringStruct('ProductName', 'Central Studio Pro'),
          StringStruct('ProductVersion', '{v_str}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
"""


def build_pyinstaller_cmd(
    project_dir: Path,
    ui_dir: Path,
    ffmpeg_local: Path,
    version_file: Path,
    python_exe: str | None = None,
    icon_path: Path | None = None,
    assets_dir: Path | None = None,
) -> list[str]:
    """Monta os argumentos endurecidos do PyInstaller (`--onedir --windowed --noupx`)."""
    resolved_icon = icon_path if icon_path is not None else (project_dir / "assets" / "central_studio.ico")
    resolved_assets = assets_dir if assets_dir is not None else (project_dir / "assets")
    cmd = [
        python_exe or sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--noupx",
        "--name",
        "CentralDeMusica",
        "--paths",
        str(project_dir / "apps" / "desktop"),
        "--paths",
        str(project_dir / "apps" / "desktop" / "central_musica"),
        "--version-file",
        str(version_file),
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
    ]
    if resolved_icon.is_file():
        cmd.extend(["--icon", str(resolved_icon)])
    if resolved_assets.is_dir():
        cmd.extend(["--add-data", f"{resolved_assets};assets/"])
    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(project_dir / "apps" / "desktop" / "app.py"))
    return cmd


def build() -> None:
    project_dir = Path(__file__).resolve().parents[2]
    ffmpeg_src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    ffmpeg_local = project_dir / "ffmpeg.exe"
    version_file = project_dir / "_version_info.tmp.txt"
    ui_dir = project_dir / "packages" / "studio-ui"
    assets_dir = project_dir / "assets"
    icon_path = assets_dir / "central_studio.ico"

    if sys.prefix == sys.base_prefix:
        print(
            "[AVISO] Executando PyInstaller fora de uma .venv isolada. "
            "Para reduzir o tamanho do pacote, prefira construir dentro de uma virtualenv limpa."
        )

    if not ui_dir.is_dir():
        raise FileNotFoundError(f"Diretório de interface WebView2 não encontrado: {ui_dir}")

    print(f"[1/3] Copiando FFmpeg de {ffmpeg_src} para {ffmpeg_local}...")
    shutil.copy2(ffmpeg_src, ffmpeg_local)
    version_file.write_text(render_windows_version_info(APP_VERSION), encoding="utf-8")

    cmd = build_pyinstaller_cmd(
        project_dir=project_dir,
        ui_dir=ui_dir,
        ffmpeg_local=ffmpeg_local,
        version_file=version_file,
        icon_path=icon_path,
        assets_dir=assets_dir,
    )

    try:
        print(f"[2/3] Executando PyInstaller (Central Studio Pro {APP_VERSION} WebView2 + FFmpeg, --noupx)...")
        subprocess.run(cmd, check=True, cwd=str(project_dir))
    finally:
        if ffmpeg_local.exists():
            ffmpeg_local.unlink()
        if version_file.exists():
            version_file.unlink()

    exe_path = project_dir / "dist" / "CentralDeMusica" / "CentralDeMusica.exe"
    print(f"\n[3/3] Build concluído com sucesso! Executável gerado em:\n{exe_path}")


if __name__ == "__main__":
    build()
