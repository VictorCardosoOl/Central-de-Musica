"""
Central de Música & Vídeo — Studio Edition 4.0 (Tema Claro Minimalista & Execução 100% Oculta)
Funcionalidades principais:
1. Execução 100% silenciosa sem janelas de terminal (hook global `CREATE_NO_WINDOW` para FFmpeg/subprocesses).
2. Gestão e Automação de Arquivos Externos / CDs Ripados:
   - Monitora automaticamente a pasta da biblioteca (ou via 1 clique) para detectar arquivos copiados por fora
     (ex: faixas copiadas de um CD para a pasta do artista) e aplica a mesma pipeline de metadados (ID3v2.4/MP4/FLAC,
     Capa 1:1, Letra .LRC, LUFS, BPM/Key, padronização de nome e registro no SQLite).
3. 📋 Importador de Listas em Lote (.TXT / .CSV / Lista Colada).
4. 🧬 Detector de Duplicatas Acústicas / ISRC / Hash e Limpeza da Biblioteca (Audio Deduplicator).
5. ⏯️ Controle de Pausa / Retomada e Cancelamento Limpo da Fila (com limpeza de arquivos parciais `.part`).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import os
import re
import subprocess
import sys
import threading
import time
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

# --- PATCH GLOBAL WINDOWS: NUNCA ABRIR JANELA DE TERMINAL EM SUBPROCESSOS (FFMPEG / YT-DLP) ---
if os.name == "nt":
    _ORIG_POPEN = subprocess.Popen
    _NO_WIN_FLAG = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    class _SilentPopen(_ORIG_POPEN):
        def __init__(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | _NO_WIN_FLAG
            super().__init__(*args, **kwargs)

    subprocess.Popen = _SilentPopen  # type: ignore[misc]

import customtkinter as ctk
from PIL import Image
import yt_dlp

from audio_processor import (
    CropAnchor,
    analyze_ebur128_loudness,
    apply_audio_dsp_filters,
    crop_cover_with_anchor,
    detect_audio_bpm_and_key,
    generate_audio_spectrogram,
    organize_and_retag_local_folder,
    scan_library_for_duplicates,
    split_media_by_chapters,
)
from enrichment import (
    fetch_lyrics_lrclib,
    fetch_official_catalog_metadata,
    smart_clean_title,
)
from extractor import (
    DetectedMediaItem,
    DetectionCollection,
    SmartMediaExtractor,
    fetch_thumbnail_bytes,
    format_duration,
)
from library_db import (
    AppSettingsManager,
    M3UTrackEntry,
    MediaHistoryDB,
    export_m3u8_playlist,
    write_media_server_assets,
)
from metadata_engine import (
    MediaMetadata,
    build_metadata_from_yt_info,
    read_metadata_inspector,
    write_metadata,
)
from security import (
    RateLimiter,
    SecurityError,
    analyze_and_validate_url,
    build_safe_media_path,
    classify_extraction_error,
)

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")

COLOR_BG = "#F8FAFC"
COLOR_SURFACE = "#FFFFFF"
COLOR_SURFACE_ALT = "#F1F5F9"
COLOR_BORDER = "#E2E8F0"
COLOR_TEXT_PRIMARY = "#0F172A"
COLOR_TEXT_SECONDARY = "#475569"
COLOR_TEXT_MUTED = "#94A3B8"
COLOR_ACCENT = "#2563EB"
COLOR_ACCENT_HOVER = "#1D4ED8"
COLOR_SUCCESS = "#16A34A"
COLOR_SUCCESS_HOVER = "#15803D"
COLOR_WARNING = "#D97706"
COLOR_DANGER = "#DC2626"


class QueueCancelledError(Exception):
    """Exceção interna usada para interromper imediatamente um download quando o usuário clica em Cancelar."""


def get_ffmpeg_path() -> str | None:
    if getattr(sys, "frozen", False):
        base_dir = Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
        bundled_ffmpeg = base_dir / "ffmpeg.exe"
        if bundled_ffmpeg.exists():
            return str(bundled_ffmpeg)

    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.exists(exe):
                return exe
        except Exception:
            pass
    return None


class CentralDeMusicaApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Central de Música & Vídeo — Studio Edition 4.0")
        self.geometry("1180x860")
        self.minsize(1020, 740)
        self.configure(fg_color=COLOR_BG)

        self.settings_mgr = AppSettingsManager()
        saved_cfg = self.settings_mgr.load()

        default_downloads = saved_cfg.get("download_folder") or str(Path.home() / "Downloads" / "CentralDeMusica")
        self.download_folder = ctk.StringVar(value=default_downloads)
        self.download_mode = ctk.StringVar(value=saved_cfg.get("download_mode", "musica"))
        self.quality_var = ctk.StringVar(value=saved_cfg.get("quality", "MP3 320 kbps (Alta Fidelidade)"))
        self.organize_hierarchy_var = ctk.BooleanVar(value=saved_cfg.get("organize_hierarchy", True))
        self.compilation_var = ctk.BooleanVar(value=False)
        self.explicit_var = ctk.BooleanVar(value=False)
        self.artist_category_filter = ctk.StringVar(value="Todos")

        # Opções de Automação, DSP, Monitor de CDs Externos e Rede
        self.clipboard_watch_var = ctk.BooleanVar(value=saved_cfg.get("clipboard_watch", False))
        self.auto_watch_external_files_var = ctk.BooleanVar(value=saved_cfg.get("auto_watch_external_files", True))
        self.auto_clean_title_var = ctk.BooleanVar(value=saved_cfg.get("auto_clean_title", True))
        self.auto_lyrics_lrclib_var = ctk.BooleanVar(value=saved_cfg.get("auto_lyrics_lrclib", True))
        self.auto_catalog_tags_var = ctk.BooleanVar(value=saved_cfg.get("auto_catalog_tags", True))
        self.sponsorblock_var = ctk.BooleanVar(value=saved_cfg.get("sponsorblock", False))
        self.split_chapters_var = ctk.BooleanVar(value=saved_cfg.get("split_chapters", False))
        self.measure_lufs_var = ctk.BooleanVar(value=saved_cfg.get("measure_lufs", True))
        self.detect_bpm_key_var = ctk.BooleanVar(value=saved_cfg.get("detect_bpm_key", True))
        self.trim_silence_var = ctk.BooleanVar(value=saved_cfg.get("trim_silence", False))
        self.active_loudnorm_var = ctk.BooleanVar(value=saved_cfg.get("active_loudnorm", False))
        self.write_plex_assets_var = ctk.BooleanVar(value=saved_cfg.get("write_plex_assets", True))
        self.skip_history_duplicates_var = ctk.BooleanVar(value=saved_cfg.get("skip_history_duplicates", True))
        self.export_m3u8_var = ctk.BooleanVar(value=saved_cfg.get("export_m3u8", True))
        self.download_subtitles_var = ctk.BooleanVar(value=saved_cfg.get("download_subtitles", False))
        self.cover_crop_anchor_var = ctk.StringVar(value=saved_cfg.get("cover_crop_anchor", "Centro (1:1)"))
        self.parallel_workers_var = ctk.StringVar(value=saved_cfg.get("parallel_workers", "2 Workers"))
        self.cookies_file_var = ctk.StringVar(value=saved_cfg.get("cookies_file", ""))
        self.proxy_url_var = ctk.StringVar(value=saved_cfg.get("proxy_url", ""))

        # Campos Editáveis de Metadados
        self.meta_title_var = ctk.StringVar(value="")
        self.meta_artist_var = ctk.StringVar(value="")
        self.meta_album_artist_var = ctk.StringVar(value="")
        self.meta_album_var = ctk.StringVar(value="Singles")
        self.meta_year_var = ctk.StringVar(value="")
        self.meta_orig_year_var = ctk.StringVar(value="")
        self.meta_genre_var = ctk.StringVar(value="Music")
        self.meta_composer_var = ctk.StringVar(value="")
        self.meta_label_var = ctk.StringVar(value="")
        self.meta_isrc_var = ctk.StringVar(value="")
        self.meta_bpm_var = ctk.StringVar(value="")
        self.meta_key_var = ctk.StringVar(value="")

        self.rate_limiter = RateLimiter(min_interval_sec=0.8, max_retries=3)
        self.extractor = SmartMediaExtractor(rate_limiter=self.rate_limiter)
        self.history_db = MediaHistoryDB()

        self.current_collection: DetectionCollection | None = None
        self.custom_cover_bytes: bytes | None = None
        self.item_checkboxes: dict[str, ctk.BooleanVar] = {}
        self.item_status_labels: dict[str, ctk.CTkLabel] = {}
        self.current_thumb_ctk: ctk.CTkImage | None = None
        self.is_processing = False
        self.last_saved_file: Path | None = None
        self._last_clipboard_url = ""
        self._ui_lock = threading.Lock()
        self._known_library_files: set[str] = set()

        # Eventos de Controle de Pausa / Retomada e Cancelamento Limpo da Fila
        self._pause_event = threading.Event()
        self._pause_event.set()  # Set = rodando normalmente; Clear = pausado
        self._cancel_requested = False

        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close_window)
        self.after(1500, self._poll_clipboard_watcher)
        self.after(4000, self._poll_external_library_files)

    def _save_current_settings(self) -> None:
        self.settings_mgr.save(
            {
                "download_folder": self.download_folder.get(),
                "download_mode": self.download_mode.get(),
                "quality": self.quality_var.get(),
                "organize_hierarchy": self.organize_hierarchy_var.get(),
                "clipboard_watch": self.clipboard_watch_var.get(),
                "auto_watch_external_files": self.auto_watch_external_files_var.get(),
                "auto_clean_title": self.auto_clean_title_var.get(),
                "auto_lyrics_lrclib": self.auto_lyrics_lrclib_var.get(),
                "auto_catalog_tags": self.auto_catalog_tags_var.get(),
                "sponsorblock": self.sponsorblock_var.get(),
                "split_chapters": self.split_chapters_var.get(),
                "measure_lufs": self.measure_lufs_var.get(),
                "detect_bpm_key": self.detect_bpm_key_var.get(),
                "trim_silence": self.trim_silence_var.get(),
                "active_loudnorm": self.active_loudnorm_var.get(),
                "write_plex_assets": self.write_plex_assets_var.get(),
                "skip_history_duplicates": self.skip_history_duplicates_var.get(),
                "export_m3u8": self.export_m3u8_var.get(),
                "download_subtitles": self.download_subtitles_var.get(),
                "cover_crop_anchor": self.cover_crop_anchor_var.get(),
                "parallel_workers": self.parallel_workers_var.get(),
                "cookies_file": self.cookies_file_var.get(),
                "proxy_url": self.proxy_url_var.get(),
            }
        )

    def _on_close_window(self) -> None:
        self._cancel_requested = True
        self._pause_event.set()
        self._save_current_settings()
        self.destroy()

    def _build_layout(self) -> None:
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=22, pady=14)

        # 1. TOP BAR MINIMALISTA
        top_bar = ctk.CTkFrame(root, fg_color="transparent")
        top_bar.pack(fill="x", pady=(0, 8))

        title_col = ctk.CTkFrame(top_bar, fg_color="transparent")
        title_col.pack(side="left")

        ctk.CTkLabel(
            title_col,
            text="Central de Música & Vídeo — Studio 4.0",
            font=ctk.CTkFont(family="Segoe UI", size=21, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_col,
            text="Execução Oculta • Automação de CDs/Arquivos Externos • Importador em Lote • Deduplicador • Pausa/Cancelamento",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLOR_TEXT_SECONDARY,
        ).pack(anchor="w")

        right_top = ctk.CTkFrame(top_bar, fg_color="transparent")
        right_top.pack(side="right")

        ctk.CTkOptionMenu(
            right_top,
            variable=self.parallel_workers_var,
            values=["1 Worker", "2 Workers", "3 Workers"],
            width=105,
            height=28,
            fg_color=COLOR_SURFACE_ALT,
            button_color="#CBD5E1",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        ).pack(side="left", padx=(0, 10))

        ctk.CTkSwitch(
            right_top,
            text="💿 Auto-Tag CDs Externos",
            variable=self.auto_watch_external_files_var,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=COLOR_TEXT_SECONDARY,
            progress_color=COLOR_SUCCESS,
        ).pack(side="left", padx=(0, 12))

        ctk.CTkSwitch(
            right_top,
            text="⚡ Monitorar Ctrl+C",
            variable=self.clipboard_watch_var,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=COLOR_TEXT_SECONDARY,
            progress_color=COLOR_ACCENT,
        ).pack(side="left", padx=(0, 12))

        self.url_badge = ctk.CTkLabel(
            right_top,
            text="PRONTO PARA BUSCA / URL",
            height=28,
            corner_radius=14,
            fg_color=COLOR_SURFACE_ALT,
            text_color=COLOR_TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            padx=14,
        )
        self.url_badge.pack(side="left")

        # 2. BARRA DE ENTRADA DE URL, BUSCA DIRETA OU IMPORTAÇÃO EM LOTE
        url_card = ctk.CTkFrame(
            root,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        url_card.pack(fill="x", pady=(0, 8))

        url_row = ctk.CTkFrame(url_card, fg_color="transparent")
        url_row.pack(fill="x", padx=14, pady=10)

        self.url_entry = ctk.CTkEntry(
            url_row,
            placeholder_text="Cole uma URL do YouTube (Vídeo, Playlist, @Artista) OU digite o nome da música/artista...",
            height=38,
            corner_radius=8,
            fg_color=COLOR_BG,
            border_color="#CBD5E1",
            text_color=COLOR_TEXT_PRIMARY,
            placeholder_text_color=COLOR_TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.url_entry.bind("<Return>", lambda _: self.analyze_url())

        ctk.CTkButton(
            url_row,
            text="Colar",
            width=64,
            height=38,
            corner_radius=8,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.paste_and_analyze,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            url_row,
            text="📋 Importar Lote",
            width=120,
            height=38,
            corner_radius=8,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.open_batch_importer_modal,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            url_row,
            text="⭐ +Watchlist",
            width=94,
            height=38,
            corner_radius=8,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.subscribe_current_url_to_watchlist,
        ).pack(side="left", padx=(0, 6))

        self.analyze_btn = ctk.CTkButton(
            url_row,
            text="🔎 Analisar / Buscar",
            width=142,
            height=38,
            corner_radius=8,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.analyze_url,
        )
        self.analyze_btn.pack(side="left")

        # 3. CORPO PRINCIPAL EM 2 COLUNAS
        body = ctk.CTkFrame(root, fg_color="transparent")
        body.pack(fill="both", expand=True, pady=(0, 8))
        body.grid_columnconfigure(0, weight=6)
        body.grid_columnconfigure(1, weight=5)
        body.grid_rowconfigure(0, weight=1)

        # --- COLUNA ESQUERDA: PREVIEW + CAPA 1:1 + FILA ---
        left_col = ctk.CTkFrame(body, fg_color="transparent")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        preview_card = ctk.CTkFrame(
            left_col,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        preview_card.pack(fill="x", pady=(0, 8))

        preview_row = ctk.CTkFrame(preview_card, fg_color="transparent")
        preview_row.pack(fill="x", padx=14, pady=10)

        cover_col = ctk.CTkFrame(preview_row, fg_color="transparent")
        cover_col.pack(side="left", padx=(0, 12))

        self.thumb_label = ctk.CTkLabel(
            cover_col,
            text="CAPA\n1:1",
            width=86,
            height=86,
            corner_radius=8,
            fg_color=COLOR_SURFACE_ALT,
            text_color=COLOR_TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.thumb_label.pack()

        ctk.CTkButton(
            cover_col,
            text="🖼️ Capa PC",
            width=86,
            height=22,
            corner_radius=5,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            command=self.choose_custom_cover_from_pc,
        ).pack(pady=(4, 0))

        preview_text_col = ctk.CTkFrame(preview_row, fg_color="transparent")
        preview_text_col.pack(side="left", fill="both", expand=True)

        self.preview_title_lbl = ctk.CTkLabel(
            preview_text_col,
            text="Nenhum conteúdo analisado",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
            anchor="w",
            justify="left",
            wraplength=440,
        )
        self.preview_title_lbl.pack(anchor="w", pady=(0, 2))

        self.preview_subtitle_lbl = ctk.CTkLabel(
            preview_text_col,
            text="Cole um link, digite o nome da música ou importe uma lista em lote.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLOR_TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=440,
        )
        self.preview_subtitle_lbl.pack(anchor="w")

        self.path_preview_lbl = ctk.CTkLabel(
            preview_text_col,
            text="Estrutura: Artista do Álbum / (Ano) Álbum / 01 - Faixa.mp3",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=COLOR_ACCENT,
            anchor="w",
        )
        self.path_preview_lbl.pack(anchor="w", pady=(4, 4))

        enrich_bar = ctk.CTkFrame(preview_text_col, fg_color="transparent")
        enrich_bar.pack(anchor="w", fill="x")

        self.auto_tag_btn = ctk.CTkButton(
            enrich_bar,
            text="✨ Auto-Tag Oficial",
            height=25,
            width=130,
            corner_radius=6,
            fg_color="#EEF2FF",
            hover_color="#E0E7FF",
            text_color=COLOR_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.trigger_manual_auto_tag,
        )
        self.auto_tag_btn.pack(side="left", padx=(0, 5))

        self.auto_lyrics_btn = ctk.CTkButton(
            enrich_bar,
            text="🎤 Letra .LRC",
            height=25,
            width=102,
            corner_radius=6,
            fg_color="#EEF2FF",
            hover_color="#E0E7FF",
            text_color=COLOR_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.trigger_manual_lyrics_fetch,
        )
        self.auto_lyrics_btn.pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            enrich_bar,
            text="💿 Atualizar CDs/Externos",
            height=25,
            width=160,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.scan_and_update_untracked_external_files,
        ).pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            enrich_bar,
            text="🧬 Deduplicar",
            height=25,
            width=105,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.run_library_deduplicator_ui,
        ).pack(side="left")

        # Card da Fila de Processamento
        queue_card = ctk.CTkFrame(
            left_col,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        queue_card.pack(fill="both", expand=True)

        queue_header = ctk.CTkFrame(queue_card, fg_color="transparent")
        queue_header.pack(fill="x", padx=14, pady=(10, 6))

        self.queue_title_lbl = ctk.CTkLabel(
            queue_header,
            text="Fila de Processamento (0 itens)",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
        )
        self.queue_title_lbl.pack(side="left")

        ctk.CTkButton(
            queue_header,
            text="Desmarcar",
            width=74,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=lambda: self.toggle_all_items(False),
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            queue_header,
            text="Marcar Novos",
            width=92,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.select_only_new_items,
        ).pack(side="right", padx=(4, 0))

        ctk.CTkButton(
            queue_header,
            text="Todos",
            width=58,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda: self.toggle_all_items(True),
        ).pack(side="right")

        self.category_segment = ctk.CTkSegmentedButton(
            queue_card,
            values=["Todos", "Álbuns", "Singles", "Vídeos"],
            variable=self.artist_category_filter,
            height=28,
            fg_color=COLOR_SURFACE_ALT,
            selected_color=COLOR_ACCENT,
            selected_hover_color=COLOR_ACCENT_HOVER,
            unselected_color=COLOR_SURFACE_ALT,
            unselected_hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=lambda _: self._render_queue_items(),
        )
        self.category_segment.pack(fill="x", padx=14, pady=(0, 6))

        self.queue_scroll = ctk.CTkScrollableFrame(
            queue_card,
            fg_color=COLOR_BG,
            corner_radius=8,
        )
        self.queue_scroll.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self._render_empty_queue_placeholder()

        # --- COLUNA DIREITA: FORMATOS + ABAS DE METADADOS, DSP E WATCHLIST ---
        right_col = ctk.CTkFrame(body, fg_color="transparent")
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        format_card = ctk.CTkFrame(
            right_col,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        format_card.pack(fill="x", pady=(0, 8))

        fmt_inner = ctk.CTkFrame(format_card, fg_color="transparent")
        fmt_inner.pack(fill="x", padx=14, pady=10)

        ctk.CTkLabel(
            fmt_inner,
            text="Formato de Saída & Biblioteca",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(anchor="w", pady=(0, 6))

        radio_row = ctk.CTkFrame(fmt_inner, fg_color="transparent")
        radio_row.pack(fill="x", pady=(0, 6))

        ctk.CTkRadioButton(
            radio_row,
            text="🎵 Música (MP3 / FLAC / M4A / OPUS)",
            variable=self.download_mode,
            value="musica",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
            fg_color=COLOR_ACCENT,
            command=self._on_mode_change,
        ).pack(side="left", padx=(0, 14))

        ctk.CTkRadioButton(
            radio_row,
            text="🎬 Vídeo (MP4)",
            variable=self.download_mode,
            value="video",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
            fg_color=COLOR_ACCENT,
            command=self._on_mode_change,
        ).pack(side="left")

        self.quality_menu = ctk.CTkOptionMenu(
            fmt_inner,
            variable=self.quality_var,
            values=[
                "MP3 320 kbps (Alta Fidelidade)",
                "MP3 192 kbps (Equilibrado)",
                "FLAC Lossless (Qualidade Estúdio)",
                "M4A / AAC 256 kbps (Padrão Apple)",
                "OPUS 160 kbps (Alta Eficiência)",
            ],
            height=30,
            fg_color=COLOR_SURFACE_ALT,
            button_color="#CBD5E1",
            button_hover_color="#94A3B8",
            text_color=COLOR_TEXT_PRIMARY,
            dropdown_fg_color=COLOR_SURFACE,
            dropdown_text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=lambda _: self._update_path_preview(),
        )
        self.quality_menu.pack(fill="x", pady=(0, 6))

        ctk.CTkCheckBox(
            fmt_inner,
            text="Organizar em pastas: Artista do Álbum / (Ano) Álbum / 01 - Faixa",
            variable=self.organize_hierarchy_var,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLOR_TEXT_SECONDARY,
            fg_color=COLOR_ACCENT,
            checkbox_width=17,
            checkbox_height=17,
            command=self._update_path_preview,
        ).pack(anchor="w", pady=(0, 6))

        folder_row = ctk.CTkFrame(fmt_inner, fg_color="transparent")
        folder_row.pack(fill="x")

        ctk.CTkEntry(
            folder_row,
            textvariable=self.download_folder,
            height=29,
            fg_color=COLOR_BG,
            border_color="#CBD5E1",
            text_color=COLOR_TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
        ).pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            folder_row,
            text="Pasta...",
            width=64,
            height=29,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.select_folder,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            folder_row,
            text="Abrir",
            width=52,
            height=29,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self.open_output_folder,
        ).pack(side="left")

        # Card de Abas
        meta_card = ctk.CTkFrame(
            right_col,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        meta_card.pack(fill="both", expand=True)

        self.meta_tabs = ctk.CTkTabview(
            meta_card,
            fg_color=COLOR_SURFACE,
            segmented_button_fg_color=COLOR_SURFACE_ALT,
            segmented_button_selected_color=COLOR_ACCENT,
            segmented_button_selected_hover_color=COLOR_ACCENT_HOVER,
            segmented_button_unselected_color=COLOR_SURFACE_ALT,
            text_color=COLOR_TEXT_PRIMARY,
            height=285,
        )
        self.meta_tabs.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        tab_id = self.meta_tabs.add("Identificação")
        tab_credits = self.meta_tabs.add("Ficha & BPM")
        tab_advanced = self.meta_tabs.add("DSP & Automação")
        tab_watch = self.meta_tabs.add("Watchlist & Rede")
        tab_lyrics = self.meta_tabs.add("Auditoria & .LRC")

        self._build_tab_identification(tab_id)
        self._build_tab_credits(tab_credits)
        self._build_tab_advanced_audio(tab_advanced)
        self._build_tab_watchlist_and_network(tab_watch)
        self._build_tab_lyrics_and_inspector(tab_lyrics)

        # 4. BARRA INFERIOR DE PROGRESSO + CONTROLE DE PAUSA / RETOMADA / CANCELAMENTO
        bottom_card = ctk.CTkFrame(
            root,
            fg_color=COLOR_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER,
        )
        bottom_card.pack(fill="x")

        bottom_inner = ctk.CTkFrame(bottom_card, fg_color="transparent")
        bottom_inner.pack(fill="x", padx=16, pady=10)

        progress_col = ctk.CTkFrame(bottom_inner, fg_color="transparent")
        progress_col.pack(side="left", fill="x", expand=True, padx=(0, 14))

        status_header = ctk.CTkFrame(progress_col, fg_color="transparent")
        status_header.pack(fill="x", pady=(0, 4))

        self.status_label = ctk.CTkLabel(
            status_header,
            text=f"Pronto • Catálogo SQLite: {self.history_db.count_total()} faixa(s) | Auto-Tag de CDs externos ativo.",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLOR_TEXT_SECONDARY,
        )
        self.status_label.pack(side="left")

        self.percent_label = ctk.CTkLabel(
            status_header,
            text="0%",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=COLOR_ACCENT,
        )
        self.percent_label.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(
            progress_col,
            height=10,
            corner_radius=5,
            fg_color=COLOR_SURFACE_ALT,
            progress_color=COLOR_ACCENT,
        )
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0)

        # Botões de Controle da Fila (Pausar/Retomar, Cancelar, Processar & Baixar)
        controls_frame = ctk.CTkFrame(bottom_inner, fg_color="transparent")
        controls_frame.pack(side="right")

        self.pause_btn = ctk.CTkButton(
            controls_frame,
            text="⏸️ Pausar",
            width=98,
            height=42,
            corner_radius=8,
            state="disabled",
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.toggle_pause_resume_queue,
        )
        self.pause_btn.pack(side="left", padx=(0, 6))

        self.cancel_btn = ctk.CTkButton(
            controls_frame,
            text="⏹️ Cancelar",
            width=102,
            height=42,
            corner_radius=8,
            state="disabled",
            fg_color="#FEE2E2",
            hover_color="#FECACA",
            text_color=COLOR_DANGER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.request_cancel_queue,
        )
        self.cancel_btn.pack(side="left", padx=(0, 8))

        self.download_btn = ctk.CTkButton(
            controls_frame,
            text="⬇️  Processar & Baixar",
            width=195,
            height=42,
            corner_radius=8,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self.start_processing_queue,
        )
        self.download_btn.pack(side="left")

    def _build_tab_identification(self, parent: ctk.CTkFrame) -> None:
        parent.grid_columnconfigure(1, weight=1)
        fields = [
            ("Título (TIT2 / ©nam):", self.meta_title_var),
            ("Artista Faixa (TPE1):", self.meta_artist_var),
            ("Artista Álbum (TPE2):", self.meta_album_artist_var),
            ("Álbum (TALB / ©alb):", self.meta_album_var),
        ]
        for row_idx, (lbl_text, var) in enumerate(fields):
            ctk.CTkLabel(
                parent,
                text=lbl_text,
                font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
                text_color=COLOR_TEXT_SECONDARY,
            ).grid(row=row_idx, column=0, sticky="w", padx=(4, 8), pady=3)

            entry = ctk.CTkEntry(
                parent,
                textvariable=var,
                height=26,
                fg_color=COLOR_BG,
                border_color="#CBD5E1",
                text_color=COLOR_TEXT_PRIMARY,
                font=ctk.CTkFont(family="Segoe UI", size=11),
            )
            entry.grid(row=row_idx, column=1, sticky="ew", padx=(0, 4), pady=3)
            entry.bind("<KeyRelease>", lambda _: self._update_path_preview())

        ctk.CTkLabel(
            parent,
            text="Recorte Capa 1:1:",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=COLOR_TEXT_SECONDARY,
        ).grid(row=4, column=0, sticky="w", padx=(4, 8), pady=3)

        ctk.CTkOptionMenu(
            parent,
            variable=self.cover_crop_anchor_var,
            values=["Centro (1:1)", "Esquerda / Topo (1:1)", "Direita / Base (1:1)"],
            height=26,
            fg_color=COLOR_SURFACE_ALT,
            button_color="#CBD5E1",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=lambda _: self._refresh_preview_thumbnail(),
        ).grid(row=4, column=1, sticky="ew", padx=(0, 4), pady=3)

        flags_row = ctk.CTkFrame(parent, fg_color="transparent")
        flags_row.grid(row=5, column=0, columnspan=2, sticky="w", padx=4, pady=(6, 2))

        ctk.CTkCheckBox(
            flags_row,
            text="Coletânea / Vários Artistas (TCMP)",
            variable=self.compilation_var,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLOR_TEXT_PRIMARY,
            fg_color=COLOR_ACCENT,
            checkbox_width=17,
            checkbox_height=17,
            command=self._on_compilation_toggle,
        ).pack(side="left", padx=(0, 12))

        ctk.CTkCheckBox(
            flags_row,
            text="Explicit [E]",
            variable=self.explicit_var,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=COLOR_TEXT_PRIMARY,
            fg_color=COLOR_ACCENT,
            checkbox_width=17,
            checkbox_height=17,
        ).pack(side="left")

    def _build_tab_credits(self, parent: ctk.CTkFrame) -> None:
        parent.grid_columnconfigure(1, weight=1)
        parent.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(
            parent, text="Lançamento (TDRC):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=0, column=0, sticky="w", padx=4, pady=3)
        e_year = ctk.CTkEntry(parent, textvariable=self.meta_year_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11))
        e_year.grid(row=0, column=1, sticky="ew", padx=4, pady=3)
        e_year.bind("<KeyRelease>", lambda _: self._update_path_preview())

        ctk.CTkLabel(
            parent, text="Ano Orig. (TDOR):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=0, column=2, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_orig_year_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=0, column=3, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="Gênero (TCON):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=1, column=0, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_genre_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=1, column=1, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="ISRC (TSRC):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=1, column=2, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_isrc_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=1, column=3, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="BPM (TBPM):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=2, column=0, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_bpm_var, placeholder_text="Auto DSP", height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=2, column=1, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="Tom (TKEY):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=2, column=2, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_key_var, placeholder_text="Ex: Am, C", height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=2, column=3, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="Compositor (TCOM):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=3, column=0, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_composer_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=3, column=1, columnspan=3, sticky="ew", padx=4, pady=3
        )

        ctk.CTkLabel(
            parent, text="Gravadora (TPUB):", font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY
        ).grid(row=4, column=0, sticky="w", padx=4, pady=3)
        ctk.CTkEntry(parent, textvariable=self.meta_label_var, height=26, fg_color=COLOR_BG, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).grid(
            row=4, column=1, columnspan=3, sticky="ew", padx=4, pady=3
        )

    def _build_tab_advanced_audio(self, parent: ctk.CTkFrame) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        options = [
            ("💿 Detectar e atualizar metadados de CDs/arquivos colados na biblioteca", self.auto_watch_external_files_var),
            ("🧹 Limpar títulos poluídos automaticamente (Smart Title Cleaner)", self.auto_clean_title_var),
            ("🎤 Buscar letras sincronizadas (.LRC) automaticamente via LRCLIB", self.auto_lyrics_lrclib_var),
            ("✨ Consultar ficha técnica e capa 1000x1000 oficial (iTunes/MusicBrainz)", self.auto_catalog_tags_var),
            ("📊 Calcular ReplayGain / Volume Real (EBU R128 LUFS via FFmpeg)", self.measure_lufs_var),
            ("🥁 Detectar BPM (TBPM) e Tom Musical (TKEY) via DSP/FFT", self.detect_bpm_key_var),
            ("✂️ Cortar silêncio inicial/final (silenceremove) + Fade-In suave", self.trim_silence_var),
            ("🔊 Aplicar normalização física ativa (-14 LUFS loudnorm no áudio)", self.active_loudnorm_var),
            ("🖼️ Gerar cover.jpg, folder.jpg e album.nfo para Plex / Jellyfin / Kodi", self.write_plex_assets_var),
            ("📑 Dividir vídeos longos com capítulos em faixas separadas", self.split_chapters_var),
            ("⏭️ SponsorBlock: Remover intros, conversas e trechos não-musicais", self.sponsorblock_var),
            ("🛡️ Ignorar faixas já existentes no histórico SQLite (Sincronização)", self.skip_history_duplicates_var),
            ("📜 Gerar arquivo de playlist .M3U8 ao baixar playlists/álbuns", self.export_m3u8_var),
            ("💬 Baixar e embutir legendas (.SRT) no modo Vídeo (MP4)", self.download_subtitles_var),
        ]
        for text, var in options:
            ctk.CTkCheckBox(
                scroll,
                text=text,
                variable=var,
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=COLOR_TEXT_PRIMARY,
                fg_color=COLOR_ACCENT,
                checkbox_width=16,
                checkbox_height=16,
            ).pack(anchor="w", padx=4, pady=2)

    def _build_tab_watchlist_and_network(self, parent: ctk.CTkFrame) -> None:
        top_actions = ctk.CTkFrame(parent, fg_color="transparent")
        top_actions.pack(fill="x", pady=(2, 6))

        ctk.CTkButton(
            top_actions,
            text="🔄 Sincronizar Watchlist",
            height=26,
            width=155,
            corner_radius=6,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.sync_all_watchlist_subscriptions,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top_actions,
            text="📊 Exportar Catálogo",
            height=26,
            width=138,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.export_full_library_catalog,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top_actions,
            text="📂 Organizar Outra Pasta",
            height=26,
            width=152,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.trigger_local_folder_retagger,
        ).pack(side="left")

        net_frame = ctk.CTkFrame(parent, fg_color=COLOR_BG, corner_radius=8)
        net_frame.pack(fill="x", pady=(0, 6), padx=2)

        c_row = ctk.CTkFrame(net_frame, fg_color="transparent")
        c_row.pack(fill="x", padx=8, pady=(6, 3))
        ctk.CTkLabel(c_row, text="Cookies.txt (+18/Auth):", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY, width=130, anchor="w").pack(side="left")
        ctk.CTkEntry(c_row, textvariable=self.cookies_file_var, placeholder_text="Opcional: caminho para cookies.txt...", height=25, fg_color=COLOR_SURFACE, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(c_row, text="...", width=30, height=25, fg_color=COLOR_SURFACE_ALT, text_color=COLOR_TEXT_PRIMARY, command=self.select_cookies_file).pack(side="left")

        p_row = ctk.CTkFrame(net_frame, fg_color="transparent")
        p_row.pack(fill="x", padx=8, pady=(3, 6))
        ctk.CTkLabel(p_row, text="Proxy HTTP/SOCKS5:", font=ctk.CTkFont(size=11, weight="bold"), text_color=COLOR_TEXT_SECONDARY, width=130, anchor="w").pack(side="left")
        ctk.CTkEntry(p_row, textvariable=self.proxy_url_var, placeholder_text="Opcional: ex. http://127.0.0.1:8888", height=25, fg_color=COLOR_SURFACE, border_color="#CBD5E1", font=ctk.CTkFont(size=11)).pack(side="left", fill="x", expand=True)

        self.watchlist_box = ctk.CTkTextbox(
            parent,
            height=90,
            fg_color=COLOR_BG,
            border_width=1,
            border_color="#CBD5E1",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.watchlist_box.pack(fill="both", expand=True)
        self._refresh_watchlist_display()

    def _build_tab_lyrics_and_inspector(self, parent: ctk.CTkFrame) -> None:
        top_row = ctk.CTkFrame(parent, fg_color="transparent")
        top_row.pack(fill="x", pady=(0, 4))

        ctk.CTkButton(
            top_row,
            text="🔍 Auditar Tags",
            width=112,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.inspect_saved_file_tags,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            top_row,
            text="🌊 Espectrograma 20kHz",
            width=148,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_ACCENT,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.generate_and_open_spectrogram,
        ).pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            top_row,
            text="📚 Histórico SQLite",
            width=125,
            height=24,
            corner_radius=6,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            command=self.show_sqlite_history_report,
        ).pack(side="left")

        self.lyrics_textbox = ctk.CTkTextbox(
            parent,
            height=135,
            fg_color=COLOR_BG,
            border_width=1,
            border_color="#CBD5E1",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=11),
        )
        self.lyrics_textbox.pack(fill="both", expand=True)
        self.lyrics_textbox.insert(
            "1.0",
            "[00:00.00] Letras sincronizadas (.LRC) buscadas via LRCLIB aparecerão aqui.\n"
            "[00:04.00] Use os botões acima para auditar tags ou gerar o espectrograma de frequências.",
        )

    # --- 1. GESTÃO AUTOMÁTICA DE ARQUIVOS EXTERNOS / CDS COPIADOS PARA A PASTA DO ARTISTA ---
    def _poll_external_library_files(self) -> None:
        """
        Verifica periodicamente se novos arquivos de áudio (.mp3, .flac, .m4a, .opus) foram
        copiados por fora do programa (ex: faixas copiadas de um CD para a pasta do artista)
        e, caso a chave '💿 Auto-Tag CDs Externos' esteja ligada, atualiza automaticamente
        seus metadados completos sem travar a interface.
        """
        if self.auto_watch_external_files_var.get() and not self.is_processing:
            lib_dir = Path(self.download_folder.get().strip())
            if lib_dir.exists():
                supported = {".mp3", ".flac", ".m4a", ".opus"}
                # Ignora arquivos temporários em download (.part, ._dsp_tmp)
                current_files = [
                    p
                    for p in lib_dir.rglob("*")
                    if p.is_file()
                    and p.suffix.lower() in supported
                    and "._dsp_tmp" not in p.name
                ]
                cataloged_paths = {
                    str(Path(e.file_path).resolve())
                    for e in self.history_db.list_recent(limit=10000)
                }

                untracked = [
                    p
                    for p in current_files
                    if str(p.resolve()) not in cataloged_paths
                    and str(p.resolve()) not in self._known_library_files
                ]

                if untracked:
                    for p in untracked:
                        self._known_library_files.add(str(p.resolve()))
                    threading.Thread(
                        target=self._auto_enrich_external_files_worker,
                        args=(untracked, str(lib_dir)),
                        daemon=True,
                    ).start()

        self.after(6000, self._poll_external_library_files)

    def scan_and_update_untracked_external_files(self) -> None:
        """Acionamento manual com 1 clique pelo botão '💿 Atualizar CDs/Externos'."""
        if self.is_processing:
            return
        lib_dir = Path(self.download_folder.get().strip())
        if not lib_dir.exists():
            messagebox.showinfo("Biblioteca Vazia", "A pasta da biblioteca ainda não possui arquivos.")
            return

        supported = {".mp3", ".flac", ".m4a", ".opus"}
        current_files = [
            p
            for p in lib_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in supported and "._dsp_tmp" not in p.name
        ]
        cataloged_paths = {
            str(Path(e.file_path).resolve())
            for e in self.history_db.list_recent(limit=10000)
        }
        untracked = [p for p in current_files if str(p.resolve()) not in cataloged_paths]

        if not untracked:
            # Se todos já estavam no SQLite, pergunta se o usuário quer re-atualizar uma subpasta específica (ex: CD novo)
            chosen_dir = filedialog.askdirectory(
                initialdir=str(lib_dir),
                title="Todos os arquivos atuais já estão catalogados. Escolha uma pasta de CD/Artista para forçar atualização:",
            )
            if not chosen_dir:
                return
            untracked = [
                p
                for p in Path(chosen_dir).rglob("*")
                if p.is_file() and p.suffix.lower() in supported
            ]
            if not untracked:
                return

        self.status_label.configure(
            text=f"💿 Atualizando metadados de {len(untracked)} arquivo(s) externo(s)/CD...",
            text_color=COLOR_ACCENT,
        )
        threading.Thread(
            target=self._auto_enrich_external_files_worker,
            args=(untracked, str(lib_dir)),
            daemon=True,
        ).start()

    def _auto_enrich_external_files_worker(self, files: list[Path], lib_root_str: str) -> None:
        ffmpeg_path = get_ffmpeg_path()
        dst_root = Path(lib_root_str).resolve()
        updated_count = 0

        for idx, f_path in enumerate(files, start=1):
            if not f_path.exists():
                continue

            # Inferência do nome do Artista e Álbum pela pasta onde o usuário colou o CD
            inferred_artist = f_path.parent.name if f_path.parent != dst_root else "Artista Desconhecido"
            inferred_album = "Singles"
            inferred_year = "2026"

            if f_path.resolve().is_relative_to(dst_root):
                rel_parts = f_path.resolve().relative_to(dst_root).parts
                if len(rel_parts) >= 3:
                    inferred_artist = rel_parts[0]
                    inferred_album = rel_parts[1]
                elif len(rel_parts) == 2:
                    inferred_artist = rel_parts[0]

            year_album_m = re.match(r"^\((\d{4})\)\s*(.+)$", inferred_album)
            if year_album_m:
                inferred_year = year_album_m.group(1)
                inferred_album = year_album_m.group(2).strip()

            track_num_m = re.match(r"^(?:track\s*)?(\d{1,3})\s*[-._\s]\s*(.+)$", f_path.stem, flags=re.IGNORECASE)
            if track_num_m:
                track_num = int(track_num_m.group(1))
                raw_stem = track_num_m.group(2).strip()
            else:
                track_num = idx
                raw_stem = f_path.stem.strip()

            cleaned = smart_clean_title(raw_stem, fallback_artist=inferred_artist)
            title = cleaned.title
            artist = cleaned.artist
            album_artist = re.sub(r"\s+feat\..*$", "", artist, flags=re.IGNORECASE).strip() or artist
            album = inferred_album
            year = inferred_year
            orig_year = inferred_year
            genre = "Music"
            isrc = ""
            mb_id = ""
            explicit = False
            cover_bytes: bytes | None = None

            self.after(
                0,
                lambda i=idx, tot=len(files), t=title: self.status_label.configure(
                    text=f"💿 Automação de CD/Arquivo Externo [{i}/{tot}]: {t}",
                    text_color=COLOR_ACCENT,
                ),
            )

            # Busca ficha oficial e capa 1000x1000 no iTunes / MusicBrainz
            cat = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=True)
            if cat:
                title = cat.title or title
                artist = cat.artist or artist
                album_artist = cat.album_artist or album_artist
                if album == "Singles" and cat.album:
                    album = cat.album
                year = cat.release_date or year
                orig_year = cat.original_year or orig_year
                genre = cat.genre or genre
                isrc = cat.isrc or isrc
                mb_id = cat.musicbrainz_track_id or mb_id
                explicit = cat.explicit
                if cat.track_number > 0 and not track_num_m:
                    track_num = cat.track_number
                if cat.artwork_bytes:
                    try:
                        cover_bytes = crop_cover_with_anchor(cat.artwork_bytes, anchor="center", target_size=800)
                    except Exception:
                        cover_bytes = None

            ext = f_path.suffix.lstrip(".").lower()
            new_path = build_safe_media_path(
                base_dir=dst_root,
                album_artist=album_artist,
                year=year,
                album=album,
                track_number=track_num,
                title=title,
                ext=ext,
                flat_single=not self.organize_hierarchy_var.get(),
            )
            new_path.parent.mkdir(parents=True, exist_ok=True)
            if f_path.resolve() != new_path.resolve():
                try:
                    os.replace(str(f_path), str(new_path))
                except Exception:
                    new_path = f_path

            meta = MediaMetadata(
                title=title,
                artist=artist,
                album_artist=album_artist,
                album=album,
                track_number=track_num,
                track_total=len(files),
                release_date=year,
                original_year=orig_year,
                genre=genre,
                isrc=isrc,
                musicbrainz_track_id=mb_id,
                explicit=explicit,
                cover_bytes=cover_bytes,
            )

            if ffmpeg_path:
                loud = analyze_ebur128_loudness(new_path, ffmpeg_path=ffmpeg_path)
                if loud:
                    meta.replaygain_track_gain = loud.formatted_gain
                    meta.replaygain_track_peak = loud.formatted_peak
                bk = detect_audio_bpm_and_key(new_path, ffmpeg_path=ffmpeg_path)
                if bk:
                    meta.bpm = bk.bpm
                    meta.initial_key = bk.musical_key

            if self.auto_lyrics_lrclib_var.get():
                lrc = fetch_lyrics_lrclib(artist=artist, title=title, album=album)
                if lrc.synced_lrc:
                    meta.synced_lyrics_lrc = lrc.synced_lrc
                elif lrc.plain_lyrics:
                    meta.unsynced_lyrics = lrc.plain_lyrics

            try:
                write_metadata(new_path, meta, write_lrc_sidecar=True)
            except Exception:
                pass

            if self.write_plex_assets_var.get():
                try:
                    write_media_server_assets(
                        album_dir=new_path.parent,
                        album_title=album,
                        album_artist=album_artist,
                        year=year,
                        genre=genre,
                        cover_bytes=cover_bytes,
                    )
                except Exception:
                    pass

            self._known_library_files.add(str(new_path.resolve()))
            self.history_db.record_download(
                video_id=f"local_cd_{hash(str(new_path.resolve())) & 0xFFFFFFFF:08x}",
                title=title,
                artist=artist,
                album=album,
                file_path=new_path,
                media_format=ext,
                isrc=isrc,
            )
            self.last_saved_file = new_path
            updated_count += 1

        if updated_count > 0:
            self.after(
                0,
                lambda c=updated_count: (
                    self.inspect_saved_file_tags(show_popup=False),
                    self.status_label.configure(
                        text=f"💿 Automação concluída: {c} arquivo(s) de CD/externo(s) atualizados com metadados completos!",
                        text_color=COLOR_SUCCESS,
                    ),
                ),
            )

    # --- 2. IMPORTADOR DE LISTAS EM LOTE (.TXT / .CSV / TEXTO COLADO) ---
    def open_batch_importer_modal(self) -> None:
        if self.is_processing:
            return

        modal = ctk.CTkToplevel(self)
        modal.title("📋 Importador de Listas em Lote (.TXT / .CSV / Lista de Músicas)")
        modal.geometry("620x460")
        modal.configure(fg_color=COLOR_BG)
        modal.transient(self)
        modal.grab_set()

        ctk.CTkLabel(
            modal,
            text="📋 Importar Lista de Músicas ou URLs em Lote",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=COLOR_TEXT_PRIMARY,
        ).pack(anchor="w", padx=18, pady=(14, 2))

        ctk.CTkLabel(
            modal,
            text="Cole abaixo uma música por linha (ex: 'Artista - Música' ou links do YouTube) ou carregue um arquivo .TXT / .CSV:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLOR_TEXT_SECONDARY,
        ).pack(anchor="w", padx=18, pady=(0, 8))

        txt_box = ctk.CTkTextbox(
            modal,
            fg_color=COLOR_SURFACE,
            border_width=1,
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        txt_box.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        txt_box.insert(
            "1.0",
            "# Exemplo (uma faixa ou link por linha):\n"
            "Daft Punk - Instant Crush\n"
            "Radiohead - Weird Fishes\n"
            "Legião Urbana - Tempo Perdido\n",
        )

        btn_row = ctk.CTkFrame(modal, fg_color="transparent")
        btn_row.pack(fill="x", padx=18, pady=(0, 14))

        def _load_file() -> None:
            fpath = filedialog.askopenfilename(
                parent=modal,
                title="Selecionar arquivo .TXT ou .CSV com lista de músicas",
                filetypes=[("Listas de Mídia", "*.txt *.csv *.m3u *.m3u8")],
            )
            if fpath:
                content = Path(fpath).read_text(encoding="utf-8", errors="replace")
                txt_box.delete("1.0", "end")
                txt_box.insert("1.0", content)

        def _start_batch() -> None:
            raw_text = txt_box.get("1.0", "end").strip()
            lines = [ln for ln in raw_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
            if not lines:
                messagebox.showwarning("Lista Vazia", "Insira pelo menos uma linha válida.", parent=modal)
                return
            modal.destroy()
            self._run_batch_import(lines)

        ctk.CTkButton(
            btn_row,
            text="📂 Carregar Arquivo (.TXT / .CSV)",
            width=210,
            height=36,
            fg_color=COLOR_SURFACE_ALT,
            hover_color="#E2E8F0",
            text_color=COLOR_TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=_load_file,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="🚀 Resolver Lista e Montar Fila",
            width=220,
            height=36,
            fg_color=COLOR_ACCENT,
            hover_color=COLOR_ACCENT_HOVER,
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=_start_batch,
        ).pack(side="right")

    def _run_batch_import(self, lines: list[str]) -> None:
        self.analyze_btn.configure(state="disabled", text="Importando...")
        self.url_badge.configure(text=f"LOTE ({len(lines)} ITENS)", fg_color="#E0E7FF", text_color=COLOR_ACCENT)

        def _prog(idx: int, total: int, msg: str) -> None:
            frac = idx / max(1, total)
            self.after(
                0,
                lambda: (
                    self.progress_bar.set(frac),
                    self.percent_label.configure(text=f"{int(frac * 100)}%"),
                    self.status_label.configure(text=msg, text_color=COLOR_ACCENT),
                ),
            )

        def _worker() -> None:
            try:
                collection = self.extractor.resolve_batch_list(lines, progress_callback=_prog)
                already_in_db = 0
                for item in collection.items:
                    if self.auto_clean_title_var.get():
                        cleaned = smart_clean_title(item.title, item.uploader)
                        item.title = cleaned.title
                        item.uploader = cleaned.artist
                    if self.skip_history_duplicates_var.get() and self.history_db.is_already_downloaded(item.item_id):
                        item.selected = False
                        already_in_db += 1
                self.after(0, lambda: self._on_analysis_success(collection, already_in_db))
            except Exception as exc:
                self.after(0, lambda: self._on_analysis_error(str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    # --- 3. DETECTOR DE DUPLICATAS ACÚSTICAS / ISRC / HASH E LIMPEZA DA BIBLIOTECA ---
    def run_library_deduplicator_ui(self) -> None:
        if self.is_processing:
            return
        lib_dir = self.download_folder.get().strip()
        if not lib_dir or not Path(lib_dir).exists():
            messagebox.showinfo("Deduplicador", "A pasta da biblioteca selecionada ainda não existe.")
            return

        self.status_label.configure(text="🧬 Varrendo biblioteca em busca de duplicatas (SHA-256 / ISRC / Assinatura)...", text_color=COLOR_ACCENT)

        def _worker() -> None:
            groups, reclaim_bytes = scan_library_for_duplicates(lib_dir, remove_duplicates=False)
            self.after(0, lambda: self._present_deduplication_results(lib_dir, groups, reclaim_bytes))

        threading.Thread(target=_worker, daemon=True).start()

    def _present_deduplication_results(self, lib_dir: str, groups: list[Any], reclaim_bytes: int) -> None:
        reclaim_mb = reclaim_bytes / (1024 * 1024)
        lines = [
            "=== RELATÓRIO DO DETECTOR DE DUPLICATAS DA BIBLIOTECA ===",
            f"Pasta analisada: {lib_dir}",
            f"Grupos de duplicatas encontrados: {len(groups)} | Espaço recuperável: {reclaim_mb:.2f} MB",
            "-" * 68,
        ]
        if not groups:
            lines.append("✅ Nenhuma duplicata encontrada! Sua biblioteca está 100% limpa.")
        else:
            for idx, g in enumerate(groups, start=1):
                lines.append(f"{idx:02d}. [{g.reason}] Chave: {g.key}")
                lines.append(f"    ✓ MANTER (Melhor Qualidade): {g.keep_file.name} ({g.keep_file.parent.name})")
                for dup in g.duplicate_files:
                    lines.append(f"    ✗ DUPLICATA: {dup}")

        self.lyrics_textbox.delete("1.0", "end")
        self.lyrics_textbox.insert("1.0", "\n".join(lines))
        self.meta_tabs.set("Auditoria & .LRC")

        if not groups:
            self.status_label.configure(text="🧬 Biblioteca verificada: 0 duplicatas encontradas.", text_color=COLOR_SUCCESS)
            return

        total_dups = sum(len(g.duplicate_files) for g in groups)
        self.status_label.configure(
            text=f"🧬 {total_dups} arquivo(s) duplicado(s) encontrado(s) ({reclaim_mb:.2f} MB recuperáveis).",
            text_color=COLOR_WARNING,
        )
        if messagebox.askyesno(
            "Limpar Duplicatas da Biblioteca",
            f"Foram encontrados {total_dups} arquivo(s) duplicado(s), ocupando {reclaim_mb:.2f} MB.\n\n"
            f"O sistema manterá sempre a versão de maior qualidade (ex: FLAC > MP3 320k).\n"
            f"Deseja remover os arquivos redundantes agora?",
        ):
            scan_library_for_duplicates(lib_dir, remove_duplicates=True)
            self.status_label.configure(
                text=f"✅ Limpeza concluída: {total_dups} duplicata(s) removida(s) ({reclaim_mb:.2f} MB liberados)!",
                text_color=COLOR_SUCCESS,
            )

    # --- 4. CONTROLE DE PAUSA / RETOMADA E CANCELAMENTO LIMPO DA FILA ---
    def toggle_pause_resume_queue(self) -> None:
        if not self.is_processing:
            return
        if self._pause_event.is_set():
            self._pause_event.clear()
            self.pause_btn.configure(text="▶️ Retomar", fg_color="#DBEAFE", text_color=COLOR_ACCENT)
            self.status_label.configure(text="⏸️ Fila pausada pelo usuário. Clique em '▶️ Retomar' para continuar.", text_color=COLOR_WARNING)
        else:
            self._pause_event.set()
            self.pause_btn.configure(text="⏸️ Pausar", fg_color=COLOR_SURFACE_ALT, text_color=COLOR_TEXT_PRIMARY)
            self.status_label.configure(text="▶️ Processamento da fila retomado...", text_color=COLOR_ACCENT)

    def request_cancel_queue(self) -> None:
        if not self.is_processing:
            return
        self._cancel_requested = True
        self._pause_event.set()  # Desbloqueia threads que estejam aguardando pausa
        self.cancel_btn.configure(state="disabled", text="Cancelando...")
        self.status_label.configure(text="⏹️ Cancelando fila e limpando arquivos temporários (.part)...", text_color=COLOR_DANGER)

    def select_cookies_file(self) -> None:
        path = filedialog.askopenfilename(title="Selecionar arquivo cookies.txt (Netscape format)", filetypes=[("Texto", "*.txt")])
        if path:
            self.cookies_file_var.set(path)
            self._save_current_settings()

    def subscribe_current_url_to_watchlist(self) -> None:
        raw_url = self.url_entry.get().strip()
        res = analyze_and_validate_url(raw_url, allow_search_query=False)
        if not res.is_valid:
            messagebox.showwarning("Watchlist", "Insira uma URL válida do YouTube (Playlist ou Canal) para assinar.")
            return
        title = (
            self.current_collection.header_title
            if self.current_collection
            else (res.channel_handle or res.playlist_id or raw_url)
        )
        self.history_db.add_to_watchlist(res.normalized_url, str(title), kind=res.kind)
        self._refresh_watchlist_display()
        self.meta_tabs.set("Watchlist & Rede")
        self.status_label.configure(text=f"⭐ Adicionado à Watchlist: {title}", text_color=COLOR_SUCCESS)

    def _refresh_watchlist_display(self) -> None:
        subs = self.history_db.list_watchlist()
        lines = [f"=== PLAYLISTS & CANAIS MONITORADOS ({len(subs)}) ==="]
        if not subs:
            lines.append("Nenhuma playlist ou canal assinado. Use o botão '⭐ +Watchlist' no topo.")
        for idx, s in enumerate(subs, start=1):
            lines.append(f"{idx:02d}. [{s.kind.upper()}] {s.title}")
            lines.append(f"    URL: {s.url} | Último Sync: {s.last_synced_at}")
        self.watchlist_box.delete("1.0", "end")
        self.watchlist_box.insert("1.0", "\n".join(lines))

    def sync_all_watchlist_subscriptions(self) -> None:
        if self.is_processing:
            return
        subs = self.history_db.list_watchlist()
        if not subs:
            messagebox.showinfo("Watchlist", "Você ainda não adicionou nenhuma playlist ou canal à Watchlist.")
            return

        self.status_label.configure(text=f"🔄 Sincronizando {len(subs)} assinatura(s) da Watchlist...", text_color=COLOR_ACCENT)

        def _worker() -> None:
            combined_items: list[DetectedMediaItem] = []
            seen_ids: set[str] = set()
            for sub in subs:
                try:
                    col = self.extractor.detect_url(sub.url, allow_search_query=False)
                    self.history_db.add_to_watchlist(sub.url, col.header_title, sub.kind)
                    for it in col.items:
                        if it.item_id in seen_ids:
                            continue
                        seen_ids.add(it.item_id)
                        if self.auto_clean_title_var.get():
                            c = smart_clean_title(it.title, it.uploader)
                            it.title, it.uploader = c.title, c.artist
                        it.selected = not self.history_db.is_already_downloaded(it.item_id)
                        if it.selected:
                            combined_items.append(it)
                except Exception:
                    continue

            if combined_items:
                synthetic = DetectionCollection(
                    url_analysis=analyze_and_validate_url(subs[0].url),
                    header_title=f"Watchlist Sync ({len(subs)} assinaturas)",
                    header_subtitle=f"{len(combined_items)} faixa(s) inédita(s) pronta(s) para baixar",
                    items=combined_items,
                )
                self.after(
                    0,
                    lambda: (
                        self._refresh_watchlist_display(),
                        self._on_analysis_success(synthetic, already_in_db=0),
                    ),
                )
            else:
                self.after(
                    0,
                    lambda: (
                        self._refresh_watchlist_display(),
                        self.status_label.configure(
                            text="✅ Watchlist sincronizada: Todas as faixas já estão na sua biblioteca!",
                            text_color=COLOR_SUCCESS,
                        ),
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def export_full_library_catalog(self) -> None:
        out_dir = self.download_folder.get().strip() or str(Path.home() / "Downloads")
        try:
            paths = self.history_db.export_catalog(out_dir)
            self.status_label.configure(
                text=f"📊 Catálogo exportado (CSV, JSON e HTML) em: {out_dir}",
                text_color=COLOR_SUCCESS,
            )
            if messagebox.askyesno(
                "Catálogo Exportado",
                f"Arquivos gerados com sucesso:\n\n"
                f"• {paths['html'].name}\n"
                f"• {paths['csv'].name}\n"
                f"• {paths['json'].name}\n\n"
                f"Deseja abrir o relatório HTML interativo agora?",
            ):
                os.startfile(str(paths["html"]))
        except Exception as exc:
            messagebox.showerror("Erro ao Exportar Catálogo", str(exc))

    def trigger_local_folder_retagger(self) -> None:
        if self.is_processing:
            return
        src_folder = filedialog.askdirectory(title="Selecione a pasta (ex: CD ripado ou pasta antiga) para organizar e atualizar metadados")
        if not src_folder:
            return

        dst_root = self.download_folder.get().strip() or str(Path.home() / "Downloads" / "CentralDeMusica")
        self.is_processing = True
        self.download_btn.configure(state="disabled", text="⏳ Organizando Pasta...")

        def _prog(idx: int, total: int, msg: str) -> None:
            frac = idx / max(1, total)
            self.after(
                0,
                lambda: (
                    self.progress_bar.set(frac),
                    self.percent_label.configure(text=f"{int(frac * 100)}%"),
                    self.status_label.configure(text=msg, text_color=COLOR_ACCENT),
                ),
            )

        def _worker() -> None:
            organized = organize_and_retag_local_folder(
                source_folder=src_folder,
                target_library_root=dst_root,
                ffmpeg_path=get_ffmpeg_path(),
                use_online_catalog=True,
                fetch_lrc=self.auto_lyrics_lrclib_var.get(),
                write_plex_assets=self.write_plex_assets_var.get(),
                progress_callback=_prog,
            )
            for p in organized:
                self._known_library_files.add(str(p.resolve()))
                self.history_db.record_download(
                    video_id=f"local_cd_{hash(str(p.resolve())) & 0xFFFFFFFF:08x}",
                    title=p.stem,
                    artist=p.parent.parent.name,
                    album=p.parent.name,
                    file_path=p,
                    media_format=p.suffix.lstrip("."),
                )
            self.after(0, lambda: self._on_local_retag_finished(organized, dst_root))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_local_retag_finished(self, organized: list[Path], dst_root: str) -> None:
        self.is_processing = False
        self.download_btn.configure(state="normal", text="⬇️  Processar & Baixar")
        if organized:
            self.last_saved_file = organized[-1]
            self.inspect_saved_file_tags(show_popup=False)
            self.status_label.configure(
                text=f"✅ {len(organized)} arquivo(s) locais/CD atualizados com metadados e organizados!",
                text_color=COLOR_SUCCESS,
            )
            if messagebox.askyesno(
                "Organização Concluída",
                f"{len(organized)} arquivo(s) foram limpos, enriquecidos com metadados/LUFS/BPM e organizados em:\n{dst_root}\n\nDeseja abrir a pasta?",
            ):
                os.startfile(dst_root)
        else:
            self.status_label.configure(
                text="Nenhum arquivo de áudio compatível (.mp3, .flac, .m4a, .opus) encontrado na pasta.",
                text_color=COLOR_WARNING,
            )

    def generate_and_open_spectrogram(self) -> None:
        target = self.last_saved_file
        if not target or not target.exists():
            chosen = filedialog.askopenfilename(
                initialdir=self.download_folder.get(),
                title="Selecionar arquivo de áudio para gerar Espectrograma de Frequências",
                filetypes=[("Áudio", "*.mp3 *.flac *.m4a *.opus *.mp4")],
            )
            if not chosen:
                return
            target = Path(chosen)

        ffmpeg_path = get_ffmpeg_path()
        if not ffmpeg_path:
            messagebox.showwarning("FFmpeg", "FFmpeg não localizado para gerar o espectrograma.")
            return

        self.status_label.configure(text=f"🌊 Gerando espectrograma de frequências para {target.name}...", text_color=COLOR_ACCENT)

        def _worker() -> None:
            png_path = generate_audio_spectrogram(target, ffmpeg_path=ffmpeg_path)
            if png_path and png_path.exists():
                self.after(
                    0,
                    lambda: (
                        self.status_label.configure(
                            text=f"🌊 Espectrograma gerado: {png_path.name}",
                            text_color=COLOR_SUCCESS,
                        ),
                        os.startfile(str(png_path)),
                    ),
                )
            else:
                self.after(
                    0,
                    lambda: self.status_label.configure(
                        text="Não foi possível gerar o espectrograma deste arquivo.",
                        text_color=COLOR_DANGER,
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def _poll_clipboard_watcher(self) -> None:
        if self.clipboard_watch_var.get() and not self.is_processing:
            try:
                clip = self.clipboard_get().strip()
                if clip and clip != self._last_clipboard_url:
                    res = analyze_and_validate_url(clip, allow_search_query=False)
                    if res.is_valid:
                        self._last_clipboard_url = clip
                        self.url_entry.delete(0, "end")
                        self.url_entry.insert(0, clip)
                        self.analyze_url()
            except Exception:
                pass
        self.after(1500, self._poll_clipboard_watcher)

    def _get_crop_anchor_code(self) -> CropAnchor:
        val = self.cover_crop_anchor_var.get()
        if "Esquerda" in val:
            return "top_left"
        if "Direita" in val:
            return "bottom_right"
        return "center"

    def choose_custom_cover_from_pc(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Escolher imagem de capa personalizada",
            filetypes=[("Imagens", "*.jpg *.jpeg *.png *.webp")],
        )
        if not file_path:
            return
        try:
            raw = Path(file_path).read_bytes()
            cropped = crop_cover_with_anchor(raw, anchor=self._get_crop_anchor_code(), target_size=800)
            self.custom_cover_bytes = cropped
            pil_img = Image.open(BytesIO(cropped))
            self.current_thumb_ctk = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(86, 86))
            self.thumb_label.configure(image=self.current_thumb_ctk, text="")
            self.status_label.configure(text="🖼️ Capa personalizada 1:1 carregada com sucesso.", text_color=COLOR_SUCCESS)
        except Exception as exc:
            messagebox.showerror("Imagem Inválida", str(exc))

    def _refresh_preview_thumbnail(self) -> None:
        raw_source = self.custom_cover_bytes or (
            self.current_collection.thumbnail_bytes if self.current_collection else None
        )
        if not raw_source:
            return
        try:
            cropped = crop_cover_with_anchor(raw_source, anchor=self._get_crop_anchor_code(), target_size=172)
            pil_img = Image.open(BytesIO(cropped))
            self.current_thumb_ctk = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(86, 86))
            self.thumb_label.configure(image=self.current_thumb_ctk, text="")
        except Exception:
            pass

    def trigger_manual_auto_tag(self) -> None:
        artist = self.meta_artist_var.get().strip()
        title = self.meta_title_var.get().strip()
        if not title or title.startswith("["):
            if self.current_collection and self.current_collection.items:
                title = self.current_collection.items[0].title
                artist = artist or self.current_collection.items[0].uploader
        if not title:
            messagebox.showwarning("Auto-Tag", "Analise um vídeo primeiro ou digite o título/artista.")
            return

        self.auto_tag_btn.configure(state="disabled", text="Consultando...")
        self.status_label.configure(text="Consultando iTunes Search & MusicBrainz...", text_color=COLOR_ACCENT)

        def _worker() -> None:
            match = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=True)
            self.after(0, lambda: self._apply_catalog_match_ui(match))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_catalog_match_ui(self, match: Any) -> None:
        self.auto_tag_btn.configure(state="normal", text="✨ Auto-Tag Oficial")
        if not match:
            self.status_label.configure(text="Nenhuma correspondência exata encontrada no catálogo oficial.", text_color=COLOR_WARNING)
            return

        if match.title:
            self.meta_title_var.set(match.title)
        if match.artist:
            self.meta_artist_var.set(match.artist)
        if match.album_artist:
            self.meta_album_artist_var.set(match.album_artist)
        if match.album:
            self.meta_album_var.set(match.album)
        if match.release_date:
            self.meta_year_var.set(match.release_date)
        if match.original_year:
            self.meta_orig_year_var.set(match.original_year)
        if match.genre:
            self.meta_genre_var.set(match.genre)
        if match.isrc:
            self.meta_isrc_var.set(match.isrc)
        self.explicit_var.set(match.explicit)

        if match.artwork_bytes:
            self.custom_cover_bytes = match.artwork_bytes
            self._refresh_preview_thumbnail()

        self._update_path_preview()
        self.status_label.configure(
            text=f"✨ Ficha técnica e capa 1000x1000 atualizadas via {match.source}!",
            text_color=COLOR_SUCCESS,
        )

    def trigger_manual_lyrics_fetch(self) -> None:
        artist = self.meta_artist_var.get().strip()
        title = self.meta_title_var.get().strip()
        dur = 0
        if self.current_collection and self.current_collection.items:
            first = self.current_collection.items[0]
            if not title or title.startswith("["):
                title = first.title
            artist = artist or first.uploader
            dur = first.duration_seconds

        if not title:
            messagebox.showwarning("Letras LRCLIB", "Informe um título/artista ou analise uma URL primeiro.")
            return

        self.auto_lyrics_btn.configure(state="disabled", text="Buscando...")

        def _worker() -> None:
            res = fetch_lyrics_lrclib(artist=artist, title=title, duration_sec=dur)
            self.after(0, lambda: self._apply_lyrics_ui(res))

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_lyrics_ui(self, res: Any) -> None:
        self.auto_lyrics_btn.configure(state="normal", text="🎤 Letra .LRC")
        text = res.synced_lrc or res.plain_lyrics
        if text:
            self.lyrics_textbox.delete("1.0", "end")
            self.lyrics_textbox.insert("1.0", text)
            self.meta_tabs.set("Auditoria & .LRC")
            kind = "sincronizada (.LRC)" if res.synced_lrc else "estática"
            self.status_label.configure(text=f"🎤 Letra {kind} carregada via LRCLIB!", text_color=COLOR_SUCCESS)
        else:
            self.status_label.configure(text="Letra não encontrada no LRCLIB para esta faixa.", text_color=COLOR_WARNING)

    def _render_empty_queue_placeholder(self) -> None:
        for child in self.queue_scroll.winfo_children():
            child.destroy()
        ctk.CTkLabel(
            self.queue_scroll,
            text="A fila está vazia.\nCole uma URL do YouTube, digite o nome de uma música ou clique em '📋 Importar Lote'.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=COLOR_TEXT_MUTED,
            justify="center",
        ).pack(pady=45)

    def _get_selected_output_extension(self) -> str:
        if self.download_mode.get() == "video":
            return "mp4"
        q = self.quality_var.get().upper()
        if "FLAC" in q:
            return "flac"
        if "M4A" in q:
            return "m4a"
        if "OPUS" in q:
            return "opus"
        return "mp3"

    def _on_mode_change(self) -> None:
        if self.download_mode.get() == "musica":
            self.quality_menu.configure(
                values=[
                    "MP3 320 kbps (Alta Fidelidade)",
                    "MP3 192 kbps (Equilibrado)",
                    "FLAC Lossless (Qualidade Estúdio)",
                    "M4A / AAC 256 kbps (Padrão Apple)",
                    "OPUS 160 kbps (Alta Eficiência)",
                ]
            )
            self.quality_var.set("MP3 320 kbps (Alta Fidelidade)")
        else:
            self.quality_menu.configure(
                values=[
                    "MP4 Melhor Resolução (4K / 1080p)",
                    "MP4 Full HD (1080p)",
                    "MP4 HD (720p)",
                    "MP4 Compacto (480p)",
                ]
            )
            self.quality_var.set("MP4 Melhor Resolução (4K / 1080p)")
        self._update_path_preview()

    def _on_compilation_toggle(self) -> None:
        if self.compilation_var.get():
            self.meta_album_artist_var.set("Various Artists")
        elif self.meta_artist_var.get():
            self.meta_album_artist_var.set(self.meta_artist_var.get())
        self._update_path_preview()

    def _update_path_preview(self) -> None:
        ext = self._get_selected_output_extension()
        try:
            base = self.download_folder.get() or str(Path.home() / "Downloads")
            sample_path = build_safe_media_path(
                base_dir=base,
                album_artist=self.meta_album_artist_var.get() or "Artista",
                year=self.meta_year_var.get() or "2026",
                album=self.meta_album_var.get() or "Singles",
                track_number=1,
                title=self.meta_title_var.get() or "Faixa",
                ext=ext,
                flat_single=not self.organize_hierarchy_var.get(),
            )
            rel = sample_path.relative_to(Path(base).resolve())
            self.path_preview_lbl.configure(text=f"Destino: {rel}")
        except Exception:
            self.path_preview_lbl.configure(text=f"Destino: Artista / (Ano) Álbum / 01 - Faixa.{ext}")

    def paste_and_analyze(self) -> None:
        try:
            clip = self.clipboard_get().strip()
            if clip:
                # Se o texto colado tiver múltiplas linhas, abre direto a importação em lote
                lines = [ln.strip() for ln in clip.splitlines() if ln.strip()]
                if len(lines) > 1:
                    self._run_batch_import(lines)
                    return
                self._last_clipboard_url = clip
                self.url_entry.delete(0, "end")
                self.url_entry.insert(0, clip)
                self.analyze_url()
        except Exception:
            messagebox.showwarning("Área de Transferência", "Nenhum texto copiado na área de transferência.")

    def select_folder(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.download_folder.get(), title="Selecionar pasta raiz da biblioteca")
        if folder:
            self.download_folder.set(folder)
            self._update_path_preview()
            self._save_current_settings()

    def open_output_folder(self) -> None:
        folder = self.download_folder.get().strip()
        os.makedirs(folder, exist_ok=True)
        if os.path.isdir(folder):
            os.startfile(folder)

    def analyze_url(self) -> None:
        if self.is_processing:
            return

        raw_input = self.url_entry.get().strip()
        analysis = analyze_and_validate_url(raw_input, allow_search_query=True)

        if not analysis.is_valid:
            self.url_badge.configure(text="ENTRADA BLOQUEADA / INVÁLIDA", fg_color="#FEE2E2", text_color=COLOR_DANGER)
            self.status_label.configure(text=f"🛡️ Segurança: {analysis.reason}", text_color=COLOR_DANGER)
            messagebox.showerror("Validação Estrita", analysis.reason)
            return

        self.custom_cover_bytes = None
        badge_map = {
            "video": ("VÍDEO ÚNICO DETECTADO", "#DBEAFE", COLOR_ACCENT),
            "playlist": ("PLAYLIST / ÁLBUM DETECTADO", "#DCFCE7", COLOR_SUCCESS),
            "artist": ("PÁGINA DE ARTISTA / CANAL", "#FEF3C7", COLOR_WARNING),
            "search": ("BUSCA DIRETA NO YOUTUBE", "#E0E7FF", COLOR_ACCENT),
        }
        b_text, b_bg, b_fg = badge_map.get(analysis.kind, ("ENTRADA VÁLIDA", COLOR_SURFACE_ALT, COLOR_TEXT_PRIMARY))
        self.url_badge.configure(text=b_text, fg_color=b_bg, text_color=b_fg)

        self.analyze_btn.configure(state="disabled", text="Buscando...")
        self.status_label.configure(text=analysis.reason, text_color=COLOR_ACCENT)
        self.progress_bar.set(0.15)

        threading.Thread(target=self._analyze_worker, args=(raw_input,), daemon=True).start()

    def _analyze_worker(self, raw_input: str) -> None:
        try:
            collection = self.extractor.detect_url(raw_input, allow_search_query=True)
            already_in_db = 0
            for item in collection.items:
                if self.auto_clean_title_var.get():
                    cleaned = smart_clean_title(item.title, item.uploader)
                    item.title = cleaned.title
                    item.uploader = cleaned.artist
                if self.skip_history_duplicates_var.get() and self.history_db.is_already_downloaded(item.item_id):
                    item.selected = False
                    already_in_db += 1

            self.after(0, lambda: self._on_analysis_success(collection, already_in_db))
        except Exception as exc:
            friendly = classify_extraction_error(str(exc))
            self.after(0, lambda: self._on_analysis_error(friendly))

    def _on_analysis_error(self, friendly_msg: str) -> None:
        self.analyze_btn.configure(state="normal", text="🔎 Analisar / Buscar")
        self.progress_bar.set(0)
        self.status_label.configure(text=friendly_msg, text_color=COLOR_DANGER)

    def _on_analysis_success(self, collection: DetectionCollection, already_in_db: int = 0) -> None:
        self.analyze_btn.configure(state="normal", text="🔎 Analisar / Buscar")
        self.progress_bar.set(0)
        self.current_collection = collection

        self.preview_title_lbl.configure(text=collection.header_title)
        sub = collection.header_subtitle
        if already_in_db > 0:
            sub += f" • {already_in_db} já no histórico (desmarcadas)"
        self.preview_subtitle_lbl.configure(text=sub)

        self._refresh_preview_thumbnail()

        if collection.items:
            first = collection.items[0]
            self.meta_title_var.set(first.title if len(collection.items) == 1 else f"[{len(collection.items)} faixas na fila]")
            self.meta_artist_var.set(first.uploader)
            self.compilation_var.set(collection.is_compilation)
            self.meta_album_artist_var.set("Various Artists" if collection.is_compilation else first.uploader)
            self.meta_album_var.set(first.album_name or collection.header_title)
            self.meta_year_var.set(first.release_year or "2026")
            self.meta_orig_year_var.set(first.release_year or "2026")
            self.meta_composer_var.set(first.uploader)
            self.meta_label_var.set(first.uploader)

            if len(collection.items) == 1:
                if self.auto_lyrics_lrclib_var.get():
                    self.trigger_manual_lyrics_fetch()
                if self.auto_catalog_tags_var.get():
                    self.trigger_manual_auto_tag()

        self.artist_category_filter.set("Todos")
        self._render_queue_items()
        self._update_path_preview()
        self.status_label.configure(
            text=f"Análise concluída: {len(collection.items)} item(ns) listado(s).",
            text_color=COLOR_SUCCESS,
        )

    def _render_queue_items(self) -> None:
        for child in self.queue_scroll.winfo_children():
            child.destroy()

        self.item_checkboxes.clear()
        self.item_status_labels.clear()

        if not self.current_collection or not self.current_collection.items:
            self._render_empty_queue_placeholder()
            self.queue_title_lbl.configure(text="Fila de Processamento (0 itens)")
            return

        cat_filter = self.artist_category_filter.get()
        visible_items = [
            it
            for it in self.current_collection.items
            if cat_filter == "Todos" or it.category == cat_filter
        ]

        self.queue_title_lbl.configure(
            text=f"Fila de Processamento ({len(visible_items)} de {len(self.current_collection.items)} itens)"
        )

        for idx, item in enumerate(visible_items, start=1):
            in_history = self.history_db.is_already_downloaded(item.item_id)
            row = ctk.CTkFrame(
                self.queue_scroll,
                fg_color=COLOR_SURFACE,
                corner_radius=6,
                border_width=1,
                border_color=COLOR_BORDER,
            )
            row.pack(fill="x", pady=3, padx=2)

            var = ctk.BooleanVar(value=item.selected)
            self.item_checkboxes[item.item_id] = var

            def _make_toggle(it: DetectedMediaItem, v: ctk.BooleanVar):
                return lambda: setattr(it, "selected", v.get())

            cb = ctk.CTkCheckBox(
                row,
                text="",
                variable=var,
                width=24,
                checkbox_width=18,
                checkbox_height=18,
                fg_color=COLOR_ACCENT,
                command=_make_toggle(item, var),
            )
            cb.pack(side="left", padx=(10, 4), pady=7)

            badge_text = "No Histórico" if in_history else item.category
            badge_bg = "#DCFCE7" if in_history else COLOR_SURFACE_ALT
            badge_fg = COLOR_SUCCESS if in_history else COLOR_TEXT_SECONDARY

            ctk.CTkLabel(
                row,
                text=badge_text,
                font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
                fg_color=badge_bg,
                text_color=badge_fg,
                corner_radius=4,
                padx=6,
                height=20,
            ).pack(side="left", padx=(0, 8))

            title_text = f"{idx:02d}. {item.uploader} — {item.title}"
            if len(title_text) > 54:
                title_text = title_text[:51] + "..."

            ctk.CTkButton(
                row,
                text=title_text,
                fg_color="transparent",
                hover_color=COLOR_SURFACE_ALT,
                text_color=COLOR_TEXT_PRIMARY,
                anchor="w",
                height=24,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                command=lambda it=item: self._load_item_into_editor(it),
            ).pack(side="left", fill="x", expand=True)

            status_lbl = ctk.CTkLabel(
                row,
                text=format_duration(item.duration_seconds),
                font=ctk.CTkFont(family="Consolas", size=11),
                text_color=COLOR_TEXT_SECONDARY,
            )
            status_lbl.pack(side="right", padx=10)
            self.item_status_labels[item.item_id] = status_lbl

    def _load_item_into_editor(self, item: DetectedMediaItem) -> None:
        self.meta_title_var.set(item.title)
        self.meta_artist_var.set(item.uploader)
        if not self.compilation_var.get():
            self.meta_album_artist_var.set(item.uploader)
        self._update_path_preview()
        self.status_label.configure(text=f"Editando item: {item.title}", text_color=COLOR_ACCENT)

    def toggle_all_items(self, state: bool) -> None:
        if not self.current_collection:
            return
        for item in self.current_collection.items:
            item.selected = state
            if item.item_id in self.item_checkboxes:
                self.item_checkboxes[item.item_id].set(state)

    def select_only_new_items(self) -> None:
        if not self.current_collection:
            return
        new_count = 0
        for item in self.current_collection.items:
            is_new = not self.history_db.is_already_downloaded(item.item_id)
            item.selected = is_new
            if is_new:
                new_count += 1
            if item.item_id in self.item_checkboxes:
                self.item_checkboxes[item.item_id].set(is_new)
        self.status_label.configure(
            text=f"Sincronização incremental: {new_count} faixa(s) nova(s) marcada(s).",
            text_color=COLOR_ACCENT,
        )

    def start_processing_queue(self) -> None:
        if self.is_processing:
            return

        if not self.current_collection:
            raw_url = self.url_entry.get().strip()
            analysis = analyze_and_validate_url(raw_url, allow_search_query=True)
            if not analysis.is_valid:
                messagebox.showerror("Entrada Inválida", analysis.reason)
                return
            self.analyze_url()
            return

        selected_items = [it for it in self.current_collection.items if it.selected]
        if not selected_items:
            messagebox.showwarning("Fila", "Marque pelo menos um item na fila para processar.")
            return

        output_root = self.download_folder.get().strip()
        if not output_root:
            messagebox.showwarning("Pasta obrigatória", "Escolha uma pasta de destino.")
            return

        os.makedirs(output_root, exist_ok=True)
        self._save_current_settings()

        self.is_processing = True
        self._cancel_requested = False
        self._pause_event.set()

        self.download_btn.configure(state="disabled", text="⏳ Processando...")
        self.pause_btn.configure(state="normal", text="⏸️ Pausar", fg_color=COLOR_SURFACE_ALT, text_color=COLOR_TEXT_PRIMARY)
        self.cancel_btn.configure(state="normal", text="⏹️ Cancelar")
        self.analyze_btn.configure(state="disabled")
        self.progress_bar.set(0)
        self.percent_label.configure(text="0%")

        threading.Thread(
            target=self._process_queue_worker,
            args=(selected_items, output_root),
            daemon=True,
        ).start()

    def _process_queue_worker(self, items: list[DetectedMediaItem], output_root: str) -> None:
        ffmpeg_path = get_ffmpeg_path()
        mode = self.download_mode.get()
        quality = self.quality_var.get()
        flat_single = not self.organize_hierarchy_var.get()
        total_items = len(items)
        completed_count = 0
        failed_count = 0
        done_tasks = 0
        m3u_entries: list[M3UTrackEntry] = []

        w_str = self.parallel_workers_var.get()
        max_workers = 3 if "3" in w_str else (2 if "2" in w_str else 1)
        if total_items == 1:
            max_workers = 1

        def _task_runner(idx_and_item: tuple[int, DetectedMediaItem]):
            idx, item = idx_and_item
            # Respeita pausa antes de iniciar cada faixa
            self._pause_event.wait()
            if self._cancel_requested:
                return idx, item, (False, [], None, "Cancelado pelo usuário")

            with self._ui_lock:
                self.rate_limiter.wait_next_slot()

            if self._cancel_requested:
                return idx, item, (False, [], None, "Cancelado pelo usuário")

            self.after(
                0,
                lambda i=item, n=idx: self._set_item_ui_state(
                    i.item_id, "Baixando...", COLOR_ACCENT, f"[{n}/{total_items}] Processando: {i.title}"
                ),
            )
            return idx, item, self._download_and_tag_single_item(
                item=item,
                track_index=idx,
                track_total=total_items,
                output_root=output_root,
                mode=mode,
                quality=quality,
                ffmpeg_path=ffmpeg_path,
                flat_single=flat_single,
            )

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_task_runner, (idx, it)) for idx, it in enumerate(items, start=1)]
            for fut in as_completed(futures):
                idx, item, (success, saved_paths, final_meta, err_msg) = fut.result()
                done_tasks += 1

                if success and saved_paths:
                    completed_count += len(saved_paths)
                    self.last_saved_file = saved_paths[-1]

                    if final_meta:
                        with self._ui_lock:
                            for sp in saved_paths:
                                self._known_library_files.add(str(sp.resolve()))
                            self.history_db.record_download(
                                video_id=item.item_id,
                                title=final_meta.title,
                                artist=final_meta.artist,
                                album=final_meta.album,
                                file_path=saved_paths[0],
                                media_format=saved_paths[0].suffix.lstrip("."),
                                isrc=final_meta.isrc,
                            )
                            for sp in saved_paths:
                                m3u_entries.append(
                                    M3UTrackEntry(
                                        file_path=sp,
                                        title=sp.stem,
                                        artist=final_meta.artist,
                                        duration_seconds=item.duration_seconds,
                                    )
                                )

                    badge_done = f"✓ {len(saved_paths)} faixas" if len(saved_paths) > 1 else "✓ Concluído"
                    self.after(
                        0,
                        lambda i=item, b=badge_done: self._set_item_ui_state(
                            i.item_id, b, COLOR_SUCCESS, f"Concluído: {i.title}"
                        ),
                    )
                else:
                    failed_count += 1
                    badge_err = "⏹️ Cancelado" if "Cancelado" in err_msg else "✗ Ignorado"
                    self.after(
                        0,
                        lambda i=item, b=badge_err, e=err_msg: self._set_item_ui_state(
                            i.item_id, b, COLOR_DANGER, e
                        ),
                    )

                overall_fraction = done_tasks / total_items
                self.after(
                    0,
                    lambda f=overall_fraction: (
                        self.progress_bar.set(f),
                        self.percent_label.configure(text=f"{int(f * 100)}%"),
                    ),
                )

        m3u_created: Path | None = None
        if not self._cancel_requested and self.export_m3u8_var.get() and len(m3u_entries) > 1 and self.current_collection:
            try:
                m3u_created = export_m3u8_playlist(
                    playlist_dir=output_root,
                    playlist_name=self.meta_album_var.get().strip() or self.current_collection.header_title,
                    tracks=m3u_entries,
                )
            except Exception:
                m3u_created = None

        self.after(
            0,
            lambda: self._on_queue_finished(completed_count, failed_count, output_root, m3u_created),
        )

    def _set_item_ui_state(self, item_id: str, badge_text: str, color: str, main_status: str) -> None:
        if item_id in self.item_status_labels:
            self.item_status_labels[item_id].configure(text=badge_text, text_color=color)
        self.status_label.configure(text=main_status, text_color=color)

    def _download_and_tag_single_item(
        self,
        item: DetectedMediaItem,
        track_index: int,
        track_total: int,
        output_root: str,
        mode: str,
        quality: str,
        ffmpeg_path: str | None,
        flat_single: bool,
    ) -> tuple[bool, list[Path], MediaMetadata | None, str]:
        target_ext = self._get_selected_output_extension()

        if self.auto_clean_title_var.get():
            cleaned = smart_clean_title(item.title, item.uploader)
            base_item_title = cleaned.title
            base_item_artist = cleaned.artist
        else:
            base_item_title = item.title
            base_item_artist = item.uploader

        ui_artist = (
            self.meta_artist_var.get().strip()
            if track_total == 1
            else base_item_artist
        ) or base_item_artist
        ui_album_artist = self.meta_album_artist_var.get().strip() or ui_artist
        ui_album = self.meta_album_var.get().strip() or item.album_name or "Singles"
        ui_year = self.meta_year_var.get().strip() or item.release_year or "2026"
        ui_title = (
            self.meta_title_var.get().strip()
            if (track_total == 1 and not self.meta_title_var.get().startswith("["))
            else base_item_title
        ) or base_item_title

        catalog_match = None
        if self.auto_catalog_tags_var.get():
            catalog_match = fetch_official_catalog_metadata(ui_artist, ui_title, fetch_high_res_cover=True)
            if catalog_match:
                ui_title = catalog_match.title or ui_title
                ui_artist = catalog_match.artist or ui_artist
                if not self.compilation_var.get():
                    ui_album_artist = catalog_match.album_artist or ui_artist
                if ui_album == "Singles" and catalog_match.album:
                    ui_album = catalog_match.album
                if catalog_match.release_date:
                    ui_year = catalog_match.release_date

        try:
            final_path = build_safe_media_path(
                base_dir=output_root,
                album_artist=ui_album_artist,
                year=ui_year,
                album=ui_album,
                track_number=track_index,
                title=ui_title,
                ext=target_ext,
                flat_single=flat_single,
            )
        except SecurityError as sec_err:
            return False, [], None, str(sec_err)

        final_path.parent.mkdir(parents=True, exist_ok=True)
        outtmpl_stem = str(final_path.with_suffix("")) + ".%(ext)s"

        def _hook(d: dict[str, Any]) -> None:
            # Permite Pausar ou Cancelar instantaneamente no meio dos chunks de download
            self._pause_event.wait()
            if self._cancel_requested:
                raise QueueCancelledError("Download cancelado pelo usuário.")

            if track_total == 1 and d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes", 0)
                if total > 0:
                    frac = min(max(downloaded / total, 0.0), 1.0)
                    pct = f"{int(frac * 100)}%"
                    self.after(
                        0,
                        lambda: (
                            self.progress_bar.set(frac),
                            self.percent_label.configure(text=pct),
                        ),
                    )

        ydl_opts: dict[str, Any] = {
            "outtmpl": outtmpl_stem,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [_hook],
            "retries": 3,
        }

        if ffmpeg_path:
            ydl_opts["ffmpeg_location"] = ffmpeg_path

        cookies_path = self.cookies_file_var.get().strip()
        if cookies_path and Path(cookies_path).is_file():
            ydl_opts["cookiefile"] = cookies_path
        proxy_url = self.proxy_url_var.get().strip()
        if proxy_url and proxy_url.startswith(("http://", "https://", "socks5://")):
            ydl_opts["proxy"] = proxy_url

        postprocessors: list[dict[str, Any]] = []

        if self.sponsorblock_var.get() and ffmpeg_path:
            ydl_opts["sponsorblock_remove"] = ["music_offtopic", "sponsor", "intro", "outro"]
            postprocessors.append(
                {
                    "key": "SponsorBlock",
                    "categories": ["music_offtopic", "sponsor", "intro", "outro"],
                    "when": "after_filter",
                }
            )
            postprocessors.append(
                {
                    "key": "ModifyChapters",
                    "remove_sponsor_segments": ["music_offtopic", "sponsor", "intro", "outro"],
                }
            )

        if mode == "musica":
            ydl_opts["format"] = "bestaudio/best"
            if ffmpeg_path:
                if target_ext == "flac":
                    postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "flac"})
                elif target_ext == "m4a":
                    postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "256"})
                elif target_ext == "opus":
                    postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "opus", "preferredquality": "160"})
                else:
                    bitrate = "320" if "320" in quality else "192"
                    postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": bitrate})
        else:
            h_filter = ""
            if "1080p" in quality and "4K" not in quality:
                h_filter = "[height<=1080]"
            elif "720p" in quality:
                h_filter = "[height<=720]"
            elif "480p" in quality:
                h_filter = "[height<=480]"

            if ffmpeg_path:
                ydl_opts["format"] = (
                    f"bestvideo{h_filter}[ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo{h_filter}+bestaudio/best{h_filter}[ext=mp4]/best"
                )
                ydl_opts["merge_output_format"] = "mp4"
            else:
                ydl_opts["format"] = f"best{h_filter}[ext=mp4]/best"

            if self.download_subtitles_var.get():
                ydl_opts["writesubtitles"] = True
                ydl_opts["writeautomaticsub"] = True
                ydl_opts["subtitleslangs"] = ["pt.*", "en.*"]
                ydl_opts["subtitlesformat"] = "srt/best"

        if postprocessors:
            ydl_opts["postprocessors"] = postprocessors

        info: dict[str, Any] | None = None
        last_err = ""
        for attempt in range(1, self.rate_limiter.max_retries + 1):
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(item.url, download=True)
                break
            except QueueCancelledError:
                self._cleanup_partial_files(final_path)
                return False, [], None, "⏹️ Cancelado pelo usuário"
            except Exception as exc:
                last_err = str(exc)
                if self._cancel_requested or "Cancelado pelo usuário" in last_err:
                    self._cleanup_partial_files(final_path)
                    return False, [], None, "⏹️ Cancelado pelo usuário"
                if "429" in last_err or "rate" in last_err.lower():
                    time.sleep(self.rate_limiter.compute_backoff(attempt))
                else:
                    break

        if not info:
            return False, [], None, classify_extraction_error(last_err)

        actual_path = final_path
        if not actual_path.exists():
            candidates = list(final_path.parent.glob(final_path.stem + ".*"))
            media_candidates = [
                c for c in candidates if c.suffix.lower() in (".mp3", ".flac", ".m4a", ".opus", ".mp4", ".webm")
            ]
            if media_candidates:
                actual_path = media_candidates[0]
            else:
                return False, [], None, "Arquivo final não encontrado após download."

        if mode == "musica" and ffmpeg_path and (self.trim_silence_var.get() or self.active_loudnorm_var.get()):
            apply_audio_dsp_filters(
                actual_path,
                ffmpeg_path=ffmpeg_path,
                trim_silence=self.trim_silence_var.get(),
                apply_active_loudnorm=self.active_loudnorm_var.get(),
            )

        raw_cover = (
            self.custom_cover_bytes
            or (catalog_match.artwork_bytes if catalog_match and catalog_match.artwork_bytes else None)
            or (
                self.current_collection.thumbnail_bytes
                if (self.current_collection and self.current_collection.thumbnail_bytes)
                else fetch_thumbnail_bytes(str(info.get("thumbnail") or item.thumbnail_url))
            )
        )
        cropped_cover: bytes | None = None
        if raw_cover:
            try:
                cropped_cover = crop_cover_with_anchor(raw_cover, anchor=self._get_crop_anchor_code(), target_size=800)
            except Exception:
                cropped_cover = None

        meta = build_metadata_from_yt_info(
            info=info,
            track_index=track_index,
            track_total=track_total,
            album_override=ui_album,
            album_artist_override=ui_album_artist,
            is_compilation=self.compilation_var.get(),
            raw_cover_bytes=None,
        )
        meta.cover_bytes = cropped_cover
        meta.title = ui_title
        meta.artist = ui_artist
        meta.release_date = ui_year
        meta.original_year = (
            (catalog_match.original_year if catalog_match and catalog_match.original_year else "")
            or self.meta_orig_year_var.get().strip()
            or ui_year[:4]
        )
        meta.genre = (
            (catalog_match.genre if catalog_match and catalog_match.genre else "")
            or self.meta_genre_var.get().strip()
            or meta.genre
        )
        meta.composer = self.meta_composer_var.get().strip() or meta.composer
        meta.record_label = self.meta_label_var.get().strip() or meta.record_label
        meta.isrc = (
            (catalog_match.isrc if catalog_match and catalog_match.isrc else "")
            or self.meta_isrc_var.get().strip()
            or meta.isrc
        )
        meta.musicbrainz_track_id = (
            (catalog_match.musicbrainz_track_id if catalog_match and catalog_match.musicbrainz_track_id else "")
            or meta.musicbrainz_track_id
        )
        meta.explicit = catalog_match.explicit if catalog_match else self.explicit_var.get()

        if self.measure_lufs_var.get() and ffmpeg_path:
            loudness = analyze_ebur128_loudness(actual_path, ffmpeg_path=ffmpeg_path)
            if loudness:
                meta.replaygain_track_gain = loudness.formatted_gain
                meta.replaygain_track_peak = loudness.formatted_peak

        manual_bpm = self.meta_bpm_var.get().strip()
        manual_key = self.meta_key_var.get().strip()
        if manual_bpm.isdigit():
            meta.bpm = int(manual_bpm)
        if manual_key:
            meta.initial_key = manual_key
        if self.detect_bpm_key_var.get() and ffmpeg_path and (meta.bpm == 0 or not meta.initial_key):
            bk = detect_audio_bpm_and_key(actual_path, ffmpeg_path=ffmpeg_path)
            if bk:
                if meta.bpm == 0:
                    meta.bpm = bk.bpm
                if not meta.initial_key:
                    meta.initial_key = bk.musical_key

        lrc_box_text = self.lyrics_textbox.get("1.0", "end").strip()
        if track_total == 1 and "[00:" in lrc_box_text and "aparecerão aqui" not in lrc_box_text:
            meta.synced_lyrics_lrc = lrc_box_text
        elif self.auto_lyrics_lrclib_var.get() and mode == "musica":
            lrclib_res = fetch_lyrics_lrclib(
                artist=meta.artist,
                title=meta.title,
                album=meta.album,
                duration_sec=int(info.get("duration") or item.duration_seconds or 0),
            )
            if lrclib_res.synced_lrc:
                meta.synced_lyrics_lrc = lrclib_res.synced_lrc
            elif lrclib_res.plain_lyrics:
                meta.unsynced_lyrics = lrclib_res.plain_lyrics

        if self.write_plex_assets_var.get() and not flat_single:
            try:
                write_media_server_assets(
                    album_dir=actual_path.parent,
                    album_title=meta.album,
                    album_artist=meta.album_artist,
                    year=meta.release_date,
                    genre=meta.genre,
                    record_label=meta.record_label,
                    musicbrainz_release_id=meta.musicbrainz_track_id,
                    cover_bytes=meta.cover_bytes,
                    is_compilation=meta.is_compilation,
                )
            except Exception:
                pass

        if self.split_chapters_var.get() and len(meta.chapters) > 1 and ffmpeg_path:
            split_files = split_media_by_chapters(
                source_file=actual_path,
                base_dir=output_root,
                base_meta=meta,
                chapters=meta.chapters,
                ffmpeg_path=ffmpeg_path,
                flat_single=flat_single,
                remove_original_after_split=True,
            )
            if split_files:
                return True, split_files, meta, ""

        try:
            write_metadata(actual_path, meta, write_lrc_sidecar=True)
        except Exception as tag_err:
            return True, [actual_path], meta, f"Salvo (aviso de tag: {tag_err})"

        return True, [actual_path], meta, ""

    def _cleanup_partial_files(self, base_target: Path) -> None:
        """Remove arquivos incompletos (.part, .ytdl) deixados após um cancelamento limpo."""
        if not base_target.parent.exists():
            return
        for p in base_target.parent.glob(base_target.stem + "*"):
            if p.suffix.lower() in (".part", ".ytdl", ".temp") or ".part" in p.name:
                try:
                    p.unlink()
                except Exception:
                    pass

    def _on_queue_finished(
        self,
        completed: int,
        failed: int,
        output_root: str,
        m3u_created: Path | None,
    ) -> None:
        was_cancelled = self._cancel_requested
        self.is_processing = False
        self._cancel_requested = False
        self._pause_event.set()

        self.download_btn.configure(state="normal", text="⬇️  Processar & Baixar")
        self.pause_btn.configure(state="disabled", text="⏸️ Pausar", fg_color=COLOR_SURFACE_ALT, text_color=COLOR_TEXT_PRIMARY)
        self.cancel_btn.configure(state="disabled", text="⏹️ Cancelar")
        self.analyze_btn.configure(state="normal")
        self._render_queue_items()

        if was_cancelled:
            self.status_label.configure(
                text=f"⏹️ Fila cancelada pelo usuário ({completed} concluída(s) antes do cancelamento).",
                text_color=COLOR_WARNING,
            )
            return

        summary = f"✅ Concluído: {completed} faixa(s) processada(s) com metadados"
        if m3u_created:
            summary += f" + Playlist '{m3u_created.name}'"
        if failed:
            summary += f" ({failed} ignorada(s))."
        self.status_label.configure(text=summary, text_color=COLOR_SUCCESS if completed > 0 else COLOR_DANGER)

        if completed > 0:
            if self.last_saved_file and self.last_saved_file.exists():
                self.inspect_saved_file_tags(show_popup=False)
            if messagebox.askyesno(
                "Processamento Concluído",
                f"{summary}\n\nDeseja abrir a pasta da biblioteca organizada?",
            ):
                os.startfile(output_root)

    def inspect_saved_file_tags(self, show_popup: bool = True) -> None:
        target = self.last_saved_file
        if not target or not target.exists():
            chosen = filedialog.askopenfilename(
                initialdir=self.download_folder.get(),
                title="Selecionar arquivo para auditar metadados",
                filetypes=[("Arquivos de Mídia", "*.mp3 *.flac *.m4a *.opus *.mp4")],
            )
            if not chosen:
                return
            target = Path(chosen)

        try:
            report = read_metadata_inspector(target)
            lines = [
                f"=== AUDITORIA DE METADADOS EMBUTIDOS ({report.get('standard', '')}) ===",
                f"Arquivo: {report.get('file_name')}",
                "-" * 64,
            ]
            for k, v in report.get("tags", {}).items():
                lines.append(f"{k:<30}: {v}")

            self.lyrics_textbox.delete("1.0", "end")
            self.lyrics_textbox.insert("1.0", "\n".join(lines))
            self.meta_tabs.set("Auditoria & .LRC")
        except Exception as exc:
            if show_popup:
                messagebox.showerror("Erro ao ler metadados", str(exc))

    def show_sqlite_history_report(self) -> None:
        entries = self.history_db.list_recent(limit=50)
        lines = [
            f"=== HISTÓRICO SQLITE DE DOWNLOADS ({self.history_db.count_total()} itens registrados) ===",
            "-" * 68,
        ]
        if not entries:
            lines.append("Nenhuma faixa registrada no histórico ainda.")
        for e in entries:
            isrc_tag = f" [ISRC: {e.isrc}]" if e.isrc else ""
            lines.append(f"• [{e.media_format.upper()}] {e.artist} — {e.title} ({e.album}){isrc_tag}")
            lines.append(f"  ID: {e.video_id} | Data: {e.downloaded_at}")

        self.lyrics_textbox.delete("1.0", "end")
        self.lyrics_textbox.insert("1.0", "\n".join(lines))
        self.meta_tabs.set("Auditoria & .LRC")


if __name__ == "__main__":
    app = CentralDeMusicaApp()
    app.mainloop()
