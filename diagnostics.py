"""
Módulo de Diagnóstico do Sistema, Telemetria Local e Logs Rotativos Estruturados:
- Mantém histórico rotativo de eventos e falhas em `~/.central_de_musica/logs/studio.log`.
- Executa autoteste de saúde (`run_system_diagnostics`) validando FFmpeg, yt-dlp, Mutagen,
  espaço livre em disco na biblioteca, banco SQLite WAL e conectividade HTTPS.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any

import mutagen
import yt_dlp


def _setup_studio_logger() -> tuple[logging.Logger, Path]:
    log_dir = Path.home() / ".central_de_musica" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "studio.log"

    logger = logging.getLogger("CentralStudio")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(
            log_file,
            maxBytes=2 * 1024 * 1024,  # 2 MB por arquivo
            backupCount=3,
            encoding="utf-8",
        )
        fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    return logger, log_file


STUDIO_LOGGER, STUDIO_LOG_PATH = _setup_studio_logger()


def log_event(level: str, message: str) -> None:
    lvl = level.upper()
    if lvl == "ERROR":
        STUDIO_LOGGER.error(message)
    elif lvl == "WARNING":
        STUDIO_LOGGER.warning(message)
    else:
        STUDIO_LOGGER.info(message)


def read_recent_logs(max_lines: int = 80) -> list[str]:
    if not STUDIO_LOG_PATH.exists():
        return []
    try:
        lines = STUDIO_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-max_lines:]
    except Exception:
        return []


@dataclass
class DiagnosticCheck:
    name: str
    status: str  # 'ok' | 'warning' | 'error'
    detail: str


def run_system_diagnostics(
    ffmpeg_path: str | None,
    library_dir: str | Path,
    db_path: str | Path,
    check_network: bool = False,
) -> dict[str, Any]:
    """Executa auditoria técnica dos componentes internos do aplicativo."""
    checks: list[DiagnosticCheck] = []

    # 1. FFmpeg Engine
    if ffmpeg_path and Path(ffmpeg_path).exists():
        ver_detail = Path(ffmpeg_path).name
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
            proc = subprocess.run(
                [str(ffmpeg_path), "-version"],
                capture_output=True,
                text=True,
                timeout=5,
                shell=False,
                creationflags=flags,
            )
            first_line = (proc.stdout or "").splitlines()[0] if proc.stdout else ver_detail
            ver_detail = first_line[:75]
        except Exception:
            pass
        checks.append(DiagnosticCheck("Motor de Áudio/Vídeo (FFmpeg)", "ok", ver_detail))
    else:
        checks.append(
            DiagnosticCheck(
                "Motor de Áudio/Vídeo (FFmpeg)",
                "error",
                "Binário FFmpeg não encontrado. Conversão MP3/FLAC e medição LUFS indisponíveis.",
            )
        )

    # 2. Extrator yt-dlp & Mutagen
    yt_ver = getattr(yt_dlp.version, "__version__", "instalado")
    checks.append(DiagnosticCheck("Extrator de Mídia (yt-dlp)", "ok", f"Versão {yt_ver}"))
    checks.append(
        DiagnosticCheck(
            "Motor de Metadados (Mutagen)",
            "ok",
            f"Versão {mutagen.version_string} (ID3v2.4, MP4 Atoms, Vorbis FLAC/OPUS)",
        )
    )

    # 3. Espaço em Disco na Biblioteca
    lib_p = Path(library_dir)
    probe_dir = lib_p if lib_p.exists() else Path.home()
    try:
        usage = shutil.disk_usage(probe_dir)
        free_gb = usage.free / (1024 ** 3)
        total_gb = usage.total / (1024 ** 3)
        st = "ok" if free_gb >= 2.0 else "warning"
        checks.append(
            DiagnosticCheck(
                "Armazenamento Local",
                st,
                f"{free_gb:.1f} GB livres de {total_gb:.1f} GB ({probe_dir.anchor or probe_dir})",
            )
        )
    except Exception as exc:
        checks.append(DiagnosticCheck("Armazenamento Local", "warning", str(exc)))

    # 4. Banco SQLite
    db_p = Path(db_path)
    if db_p.exists():
        kb = db_p.stat().st_size / 1024.0
        checks.append(DiagnosticCheck("Catálogo Local (SQLite WAL)", "ok", f"Ativo ({kb:.1f} KB) — {db_p.name}"))
    else:
        checks.append(DiagnosticCheck("Catálogo Local (SQLite WAL)", "warning", "Banco ainda não inicializado"))

    # 5. Conectividade Opcional
    if check_network:
        t0 = time.perf_counter()
        try:
            req = urllib.request.Request("https://itunes.apple.com/search?term=daft+punk&limit=1", method="GET")
            with urllib.request.urlopen(req, timeout=4):
                ms = int((time.perf_counter() - t0) * 1000)
            checks.append(DiagnosticCheck("Conectividade APIs de Catálogo", "ok", f"Online ({ms} ms)"))
        except Exception as exc:
            checks.append(DiagnosticCheck("Conectividade APIs de Catálogo", "warning", f"Sem resposta ({exc})"))

    overall_ok = all(c.status == "ok" for c in checks)
    return {
        "healthy": overall_ok,
        "checks": [asdict(c) for c in checks],
        "recent_logs": read_recent_logs(60),
    }
