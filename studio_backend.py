"""
Controlador Central de Backend & Servidor Local Seguro de Streaming (Studio Pro 6.0):
- Separa 100% da lógica de negócios, fila paralela, persistência SQLite, enriquecimento e DSP da camada visual.
- Inclui um servidor HTTP efêmero restrito a loopback (`127.0.0.1:0`) protegido por token de sessão
  criptográfico (`secrets.token_urlsafe`) com suporte a `HTTP 206 Partial Content` (Byte-Range Requests)
  para que o motor WebAudio (HTML5 `<audio>` + Equalizador de 5 Bandas + Analisador de Espectro 60fps)
  faça seek instantâneo em arquivos locais `.mp3`, `.flac`, `.m4a`, `.opus` e `.mp4`.
- Expõe `StudioDesktopAPI` para `pywebview` com diálogos nativos do Windows 11.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

import yt_dlp

from audio_processor import (
    CropAnchor,
    DSP_MASTERING_PRESETS,
    analyze_ebur128_loudness,
    analyze_library_duplicates_and_versions,
    apply_audio_dsp_filters,
    camelot_from_musical_key,
    crop_cover_with_anchor,
    detect_audio_bpm_and_key,
    generate_audio_spectrogram,
    generate_cue_sheet,
    organize_and_retag_local_folder,
    parse_timecode_to_seconds,
    scan_library_for_duplicates,
    split_media_by_chapters,
)
from diagnostics import log_event, run_system_diagnostics
from enrichment import (
    detect_instrumental_track,
    fetch_lyrics_lrclib,
    fetch_official_catalog_metadata,
    format_bilingual_lyrics,
    format_instrumental_title,
    normalize_artist_folder_name,
    resolve_composer_for_artist,
    resolve_primary_composer,
    smart_clean_title,
)
from extractor import (
    DetectedMediaItem,
    DetectionCollection,
    SmartMediaExtractor,
    build_yt_runtime_opts,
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
from library_organizer import (
    FOLDER_TEMPLATES,
    INBOX_FOLDER_NAME,
    _resolve_non_colliding_path,
    apply_staging_proposal,
    audit_library_curation_issues,
    build_custom_unified_album,
    build_staging_proposal_for_file,
    cleanup_empty_parent_dirs,
    cleanup_shared_folder_art,
    detect_origin,
    ensure_inbox_folder,
    extract_existing_file_metadata,
    normalize_primary_genre,
    reorganize_entire_library,
    scan_unorganized_files,
)
from media_server import LocalStudioMediaServer
from metadata_engine import (
    MediaMetadata,
    build_metadata_from_yt_info,
    read_metadata_inspector,
    write_metadata,
)
from mini_player import load_lyrics_for_media
from security import (
    RateLimiter,
    SecurityError,
    analyze_and_validate_url,
    build_safe_media_path,
    classify_extraction_error,
    get_default_music_library_dir,
    validate_proxy_url,
)

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None


class QueueCancelledError(Exception):
    """Interrompe imediatamente um download ativo."""


def get_resource_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))).resolve()
    return Path(__file__).parent.resolve()


def get_ffmpeg_path() -> str | None:
    if getattr(sys, "frozen", False):
        bundled = get_resource_base_dir() / "ffmpeg.exe"
        if bundled.exists():
            return str(bundled)

    local_ff = Path(__file__).parent.resolve() / "ffmpeg.exe"
    if local_ff.exists():
        return str(local_ff)

    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.exists(exe):
                return exe
        except Exception:
            pass

    sys_ff = shutil.which("ffmpeg")
    if sys_ff and os.path.exists(sys_ff):
        return sys_ff
    return None


def _open_in_windows_explorer(path: Path) -> None:
    """Abre arquivo ou pasta no Windows Explorer escapando caracteres como vírgula e espaços."""
    if os.name != "nt":
        return
    resolved = path.resolve()
    if resolved.is_file():
        subprocess.Popen(["explorer.exe", f'/select,"{resolved}"'])
    elif resolved.exists():
        os.startfile(str(resolved))


class StudioCoreController:
    """Núcleo de estado e orquestração da aplicação Central Studio Pro."""

    def __init__(self, media_server: LocalStudioMediaServer | None = None):
        self.media_server = media_server
        self.settings_mgr = AppSettingsManager()
        self.history_db = MediaHistoryDB()
        self.rate_limiter = RateLimiter(min_interval_sec=0.8, max_retries=3)
        self.extractor = SmartMediaExtractor(rate_limiter=self.rate_limiter)

        saved = self.settings_mgr.load()
        default_dir_path = get_default_music_library_dir()
        default_dir = str(default_dir_path)
        legacy_default_dir = str((Path.home() / "Downloads" / "CentralDeMusica").resolve())

        user_explicit_folder = bool(saved.get("user_explicit_download_folder", False))
        raw_saved_folder = str(saved.get("download_folder") or "").strip()
        if not raw_saved_folder:
            resolved_folder = default_dir
        elif not user_explicit_folder:
            try:
                if str(Path(raw_saved_folder).resolve()).lower() == legacy_default_dir.lower():
                    resolved_folder = default_dir
                else:
                    resolved_folder = raw_saved_folder
            except Exception:
                resolved_folder = default_dir
        else:
            resolved_folder = raw_saved_folder

        try:
            Path(resolved_folder).mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

        raw_theme = str(saved.get("theme_palette", "alabaster"))
        if raw_theme not in ("alabaster", "editorial", "crystal"):
            raw_theme = "alabaster"

        raw_anchor = str(saved.get("cover_crop_anchor", "center"))
        if raw_anchor not in ("center", "top_left", "bottom_right"):
            raw_anchor = "center"

        pw_match = re.search(r"\d+", str(saved.get("parallel_workers", 2)))
        parsed_workers = max(1, min(3, int(pw_match.group(0)))) if pw_match else 2

        # Migra automaticamente para o padrão agrupado por artista ('nacional_artista')
        # caso o usuário ainda não tenha escolhido explicitamente outro template de pasta
        user_explicit_tmpl = bool(saved.get("user_explicit_folder_template", False))
        saved_tmpl = str(saved.get("folder_template") or "nacional_artista")
        if not user_explicit_tmpl and saved_tmpl in ("nacional_artista_album", "nacional_genero_artista_album"):
            saved_tmpl = "nacional_artista"

        user_explicit_auto_mode = bool(saved.get("user_explicit_auto_organize_mode", False))
        saved_auto_mode = str(saved.get("auto_organize_mode") or "review")
        if not user_explicit_auto_mode:
            saved_auto_mode = "review"

        self.settings: dict[str, Any] = {
            "theme_palette": raw_theme,
            "ui_complexity": saved.get("ui_complexity", "Simples"),
            "download_folder": resolved_folder,
            "user_explicit_download_folder": user_explicit_folder,
            "folder_template": saved_tmpl,
            "user_explicit_folder_template": user_explicit_tmpl,
            "custom_folder_template": saved.get(
                "custom_folder_template",
                "{origin}/{album_artist}/{album}/{track} - {title}",
            ),
            "normalize_genres": bool(saved.get("normalize_genres", True)),
            "auto_organize_mode": saved_auto_mode,  # 'review' | 'autopilot'
            "user_explicit_auto_organize_mode": user_explicit_auto_mode,
            "download_mode": saved.get("download_mode", "musica"),
            "quality": saved.get("quality", "MP3 320 kbps (Alta Fidelidade)"),
            "organize_hierarchy": bool(saved.get("organize_hierarchy", True)),
            "clipboard_watch": bool(saved.get("clipboard_watch", False)),
            "auto_watch_external_files": bool(saved.get("auto_watch_external_files", True)),
            "auto_clean_title": bool(saved.get("auto_clean_title", True)),
            "auto_lyrics_lrclib": bool(saved.get("auto_lyrics_lrclib", True)),
            "auto_catalog_tags": bool(saved.get("auto_catalog_tags", True)),
            "sponsorblock": bool(saved.get("sponsorblock", False)),
            "split_chapters": bool(saved.get("split_chapters", False)),
            "generate_cue": bool(saved.get("generate_cue", True)),
            "measure_lufs": bool(saved.get("measure_lufs", True)),
            "detect_bpm_key": bool(saved.get("detect_bpm_key", True)),
            "trim_silence": bool(saved.get("trim_silence", False)),
            "active_loudnorm": bool(saved.get("active_loudnorm", False)),
            "dsp_preset": saved.get("dsp_preset", "Original (Transparente)"),
            "write_plex_assets": bool(saved.get("write_plex_assets", False)),
            "skip_history_duplicates": bool(saved.get("skip_history_duplicates", True)),
            "export_m3u8": bool(saved.get("export_m3u8", True)),
            "download_subtitles": bool(saved.get("download_subtitles", False)),
            "cover_crop_anchor": raw_anchor,
            "parallel_workers": parsed_workers,
            "cookies_file": saved.get("cookies_file", ""),
            "proxy_url": saved.get("proxy_url", ""),
        }
        if raw_saved_folder != resolved_folder:
            try:
                self.settings_mgr.save(self.settings)
            except Exception:
                pass

        # Metadados atuais do Editor
        self.editor_meta: dict[str, Any] = {
            "title": "",
            "artist": "",
            "album_artist": "",
            "album": "Singles",
            "year": "2026",
            "orig_year": "2026",
            "origin": "",  # '' = Automático (Nacional / Internacional)
            "genre": "Music",
            "composer": "",
            "label": "",
            "isrc": "",
            "bpm": "",
            "key": "",
            "compilation": False,
            "explicit": False,
            "is_instrumental": False,
            "synced_lyrics": "",
            "clip_start": "",
            "clip_end": "",
        }

        self.current_collection: DetectionCollection | None = None
        self.custom_cover_bytes: bytes | None = None
        self.user_picked_cover_bytes: bytes | None = None
        self.album_builder_cover_bytes: bytes | None = None
        self.staging_cache: dict[str, bytes] = {}
        self.track_editor_cover_cache: dict[str, bytes] = {}
        self.preview_cover_b64: str = ""
        self.queue_runtime: dict[str, dict[str, Any]] = {}
        self.session_completed: list[dict[str, Any]] = []
        self.last_batch_summary: dict[str, Any] | None = None

        self.is_analyzing = False
        self.is_processing = False
        self.is_paused = False
        self._cancel_requested = False
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._lock = threading.Lock()
        self._known_external_files: set[str] = set()
        self._last_snapshot_prune_ts: float = 0.0
        self._legacy_info_cache: dict[str, Any] | None = None
        self._legacy_info_cache_ts: float = 0.0

        self.global_status = {
            "text": "Pronto para analisar links, pesquisar músicas ou organizar sua coleção.",
            "kind": "info",
            "progress": 0.0,
            "badge": "PRONTO",
        }
        self._toasts: list[dict[str, Any]] = []
        self.last_saved_file: Path | None = None

        try:
            self.history_db.sync_filesystem_with_db(self.settings["download_folder"])
        except Exception:
            self.history_db.prune_missing_entries()

        self._restore_crash_safe_queue()
        log_event("INFO", "Central Studio Pro inicializado com sucesso.")

    def push_toast(self, message: str, kind: str = "info") -> None:
        with self._lock:
            self._toasts.append({"id": secrets.token_hex(4), "message": message, "kind": kind})
            if len(self._toasts) > 12:
                self._toasts = self._toasts[-12:]

    def pop_toasts(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._toasts)
            self._toasts.clear()
            return items

    def _restore_crash_safe_queue(self) -> None:
        pending = self.history_db.load_pending_queue()
        if not pending:
            return
        restored_items: list[DetectedMediaItem] = []
        for row in pending:
            vid = str(row.get("item_id") or "")
            if vid and self.history_db.is_already_downloaded(vid, verify_file_exists=True):
                continue
            it = DetectedMediaItem(
                item_id=vid,
                title=row["title"],
                url=row["url"],
                uploader=row["uploader"],
                duration_seconds=int(row.get("duration_seconds") or 0),
                category=row.get("category") or "Vídeo",
                album_name=row.get("album_name") or "Singles",
                release_year=row.get("release_year") or "2026",
                thumbnail_url=row.get("thumbnail_url") or "",
                selected=True,
            )
            restored_items.append(it)
            self.queue_runtime[it.item_id] = {"progress": 0.0, "status_text": format_duration(it.duration_seconds), "state": "idle"}

        if not restored_items:
            self.history_db.clear_persistent_queue()
            return

        dummy = analyze_and_validate_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.current_collection = DetectionCollection(
            url_analysis=dummy,
            header_title=f"Fila Recuperada ({len(restored_items)} itens)",
            header_subtitle="Sessão anterior restaurada automaticamente do banco SQLite",
            items=restored_items,
        )

    def _encode_cover_preview(self, raw_bytes: bytes | None) -> str:
        if not raw_bytes:
            return ""
        try:
            anchor: CropAnchor = self.settings.get("cover_crop_anchor", "center")
            if anchor not in ("center", "top_left", "bottom_right"):
                anchor = "center"
            cropped = crop_cover_with_anchor(raw_bytes, anchor=anchor, target_size=320)
            return "data:image/jpeg;base64," + base64.b64encode(cropped).decode("ascii")
        except Exception:
            return ""

    def get_output_ext(self) -> str:
        if self.settings["download_mode"] == "video":
            return "mp4"
        q = str(self.settings["quality"]).upper()
        if "FLAC" in q:
            return "flac"
        if "M4A" in q:
            return "m4a"
        if "OPUS" in q:
            return "opus"
        return "mp3"

    def compute_sample_rel_path(self) -> str:
        ext = self.get_output_ext()
        base = self.settings["download_folder"] or str(get_default_music_library_dir())
        tmpl = str(self.settings.get("folder_template") or "nacional_artista")
        art = self.editor_meta["album_artist"] or self.editor_meta["artist"] or "Artista"
        ttl = self.editor_meta["title"] or "Faixa"
        alb = self.editor_meta["album"] or "Singles"
        raw_genre = self.editor_meta["genre"] or "Indie Rock"
        comp = self.editor_meta.get("composer", "")
        is_inst = bool(self.editor_meta.get("is_instrumental")) or detect_instrumental_track(
            title=ttl,
            artist=art,
            album=alb,
            genre=raw_genre,
            composer=comp,
        )
        primary_comp = (
            resolve_primary_composer(composer=comp, artist=self.editor_meta.get("artist", ""), album_artist=art, title=ttl)
            if is_inst
            else ""
        )
        folder_art = normalize_artist_folder_name(art) if tmpl in ("nacional_artista", "artista") else art
        norm_genre = normalize_primary_genre(
            raw_genre,
            enabled=bool(self.settings.get("normalize_genres", True)),
            artist_hint=art,
        )
        orig = detect_origin(
            artist=art,
            title=ttl,
            album=alb,
            genre=raw_genre,
            isrc=self.editor_meta.get("isrc", ""),
            explicit_origin=self.editor_meta.get("origin", ""),
        )
        try:
            p = build_safe_media_path(
                base_dir=base,
                album_artist=folder_art,
                year=self.editor_meta["year"] or "2026",
                album=alb,
                track_number=1,
                title=ttl,
                ext=ext,
                flat_single=not self.settings["organize_hierarchy"],
                origin=orig,
                genre=norm_genre,
                folder_template=tmpl,
                custom_template=str(self.settings.get("custom_folder_template") or ""),
                is_instrumental=is_inst,
                composer=primary_comp,
            )
            return str(p.relative_to(Path(base).resolve()))
        except Exception:
            if tmpl == "nacional_artista":
                return f"{orig} / {folder_art} / {ttl}.{ext}"
            return f"{orig} / {folder_art} / (2026) {alb} / 01 - {ttl}.{ext}"

    def get_snapshot(self) -> dict[str, Any]:
        col_data = None
        with self._lock:
            runtime_snap = {k: dict(v) for k, v in self.queue_runtime.items()}
            status_snap = dict(self.global_status)
            completed_snap = list(self.session_completed)
            summary_snap = dict(self.last_batch_summary) if self.last_batch_summary else None
            collection = self.current_collection

        if collection:
            item_ids = [it.item_id for it in collection.items]
            existing_ids = self.history_db.get_existing_video_ids(item_ids)
            items_out = []
            for idx, it in enumerate(collection.items, start=1):
                rt = runtime_snap.get(
                    it.item_id,
                    {"progress": 0.0, "status_text": format_duration(it.duration_seconds), "state": "idle"},
                )
                in_db = it.item_id in existing_ids
                items_out.append(
                    {
                        "index": idx,
                        "item_id": it.item_id,
                        "title": it.title,
                        "uploader": it.uploader,
                        "url": it.url,
                        "duration": format_duration(it.duration_seconds),
                        "duration_seconds": it.duration_seconds,
                        "category": it.category,
                        "selected": it.selected,
                        "in_history": in_db,
                        "progress": rt.get("progress", 0.0),
                        "status_text": "Já na Biblioteca (Rebaixável)" if (in_db and rt.get("state") == "idle") else rt.get("status_text", ""),
                        "state": rt.get("state", "idle"),
                        "saved_path": rt.get("saved_path", ""),
                        "rel_path": rt.get("rel_path", ""),
                        "folder_path": rt.get("folder_path", ""),
                        "error_detail": rt.get("error_detail", ""),
                        "is_instrumental": bool(rt.get("is_instrumental", False)),
                        "composer": rt.get("composer", ""),
                        "format": rt.get("format", ""),
                    }
                )
            col_data = {
                "header_title": collection.header_title,
                "header_subtitle": collection.header_subtitle,
                "cover_b64": self.preview_cover_b64,
                "sample_path": self.compute_sample_rel_path(),
                "items": items_out,
            }

        now_mono = time.monotonic()
        if (now_mono - self._last_snapshot_prune_ts) >= 15.0 and not self.is_processing:
            self._last_snapshot_prune_ts = now_mono
            lib_count = self.history_db.count_total(existing_only=True)
            pending_review_count = self.history_db.count_needs_review()
        else:
            lib_count, pending_review_count = self.history_db.get_snapshot_counts()

        return {
            "is_analyzing": self.is_analyzing,
            "is_processing": self.is_processing,
            "is_paused": self.is_paused,
            "status": status_snap,
            "settings": self.settings,
            "editor": self.editor_meta,
            "collection": col_data,
            "session_completed": completed_snap,
            "last_batch_summary": summary_snap,
            "toasts": self.pop_toasts(),
            "library_count": lib_count,
            "pending_review_count": pending_review_count,
            "legacy_downloads": self.get_legacy_downloads_info(),
            "dsp_presets": list(DSP_MASTERING_PRESETS.keys()),
            "folder_templates": FOLDER_TEMPLATES,
        }

    def update_settings(self, partial: dict[str, Any]) -> dict[str, Any]:
        prev_folder = str(self.settings.get("download_folder") or "")
        for k, v in partial.items():
            if k in self.settings:
                self.settings[k] = v
        if "download_folder" in partial and str(partial["download_folder"] or "") != prev_folder:
            self.settings["user_explicit_download_folder"] = True
            self._legacy_info_cache = None
            try:
                Path(self.settings["download_folder"]).mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                log_event("DEBUG", f"Falha ao criar pasta configurada '{self.settings.get('download_folder')}': {exc}")
        if "folder_template" in partial:
            self.settings["user_explicit_folder_template"] = True
        if "auto_organize_mode" in partial:
            self.settings["user_explicit_auto_organize_mode"] = True
        if "cover_crop_anchor" in partial:
            raw = self.user_picked_cover_bytes or self.custom_cover_bytes or (
                self.current_collection.thumbnail_bytes if self.current_collection else None
            )
            self.preview_cover_b64 = self._encode_cover_preview(raw)
        self.settings_mgr.save(self.settings)
        return self.get_snapshot()

    def update_editor_meta(self, partial: dict[str, Any]) -> dict[str, Any]:
        for k, v in partial.items():
            if k in self.editor_meta:
                self.editor_meta[k] = v
        if partial.get("compilation") is True:
            self.editor_meta["album_artist"] = "Various Artists"
        return {"sample_path": self.compute_sample_rel_path(), "editor": self.editor_meta}

    # --- ANÁLISE DE URL / MÚLTIPLAS URLS / BUSCA DIRETA / LOTE ---
    def start_analyze(self, raw_input: str | list[str]) -> dict[str, Any]:
        if self.is_processing or self.is_analyzing:
            return {"ok": False, "error": "Aguarde a operação atual terminar."}

        if isinstance(raw_input, list):
            lines = [str(u).strip() for u in raw_input if str(u).strip() and not str(u).strip().startswith("#")]
        else:
            cleaned_in = (raw_input or "").strip()
            lines = [ln.strip() for ln in cleaned_in.splitlines() if ln.strip() and not ln.strip().startswith("#")]

        if not lines:
            return {"ok": False, "error": "Digite o nome de uma música ou cole uma URL do YouTube."}

        # IMPORTANTE: Sempre limpa a fila anterior ao iniciar uma nova análise,
        # evitando que uma playlist de 30 músicas + outra de 40 somem 70 indevidamente!
        self.current_collection = None
        self.queue_runtime.clear()
        self.custom_cover_bytes = None
        self.user_picked_cover_bytes = None
        self.preview_cover_b64 = ""
        self.history_db.clear_persistent_queue()

        if len(lines) > 1:
            return self.start_multi_url_analyze(lines)

        single_in = lines[0]
        analysis = analyze_and_validate_url(single_in, allow_search_query=True)
        if not analysis.is_valid:
            self.global_status = {"text": f"Segurança: {analysis.reason}", "kind": "error", "progress": 0.0, "badge": "BLOQUEADO"}
            self.push_toast(analysis.reason, "error")
            return {"ok": False, "error": analysis.reason}

        badge_labels = {
            "video": "VÍDEO ÚNICO",
            "playlist": "PLAYLIST / ÁLBUM",
            "artist": "PÁGINA DE ARTISTA",
            "search": "BUSCA DIRETA",
        }
        self.is_analyzing = True
        self.global_status = {
            "text": analysis.reason,
            "kind": "info",
            "progress": 0.2,
            "badge": badge_labels.get(analysis.kind, "ANALISANDO"),
        }

        threading.Thread(target=self._analyze_worker, args=(single_in,), daemon=True).start()
        return {"ok": True}

    def start_multi_url_analyze(self, url_list: list[str]) -> dict[str, Any]:
        """
        Analisa múltiplas URLs (vídeos ou playlists) quando o usuário intencionalmente
        preencheu 2, 3, 4 ou 5 campos juntos na barra expansível de URLs.
        """
        clean = [u.strip() for u in url_list if u and u.strip()]
        if not clean:
            return {"ok": False, "error": "Nenhuma URL informada."}

        self.is_analyzing = True
        self.global_status = {
            "text": f"Analisando {len(clean)} links simultaneamente...",
            "kind": "info",
            "progress": 0.1,
            "badge": f"MULTI-LINK ({len(clean)})",
        }

        def _prog(idx: int, tot: int, msg: str) -> None:
            self.global_status = {
                "text": msg,
                "kind": "info",
                "progress": idx / max(1, tot),
                "badge": f"LINK {idx}/{tot}",
            }

        def _worker() -> None:
            try:
                col = self.extractor.detect_multiple_urls(clean, progress_callback=_prog)
                self._finalize_collection_load(col)
            except Exception as exc:
                friendly = classify_extraction_error(str(exc))
                self.is_analyzing = False
                self.global_status = {"text": friendly, "kind": "error", "progress": 0.0, "badge": "ERRO"}
                self.push_toast(friendly, "error")

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def _analyze_worker(self, raw_input: str) -> None:
        try:
            col = self.extractor.detect_url(raw_input, allow_search_query=True)
            self._finalize_collection_load(col)
        except Exception as exc:
            friendly = classify_extraction_error(str(exc))
            log_event("WARNING", f"Falha ao analisar '{raw_input}': {exc}")
            self.is_analyzing = False
            self.global_status = {"text": friendly, "kind": "error", "progress": 0.0, "badge": "ERRO"}
            self.push_toast(friendly, "error")

    def start_batch_import(self, lines: list[str]) -> dict[str, Any]:
        if self.is_processing or self.is_analyzing:
            return {"ok": False, "error": "Operação em andamento."}
        clean = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]
        if not clean:
            return {"ok": False, "error": "Lista vazia."}

        self.is_analyzing = True
        self.global_status = {
            "text": f"Importando lista com {len(clean)} itens...",
            "kind": "info",
            "progress": 0.1,
            "badge": f"LOTE ({len(clean)})",
        }

        def _prog(idx: int, tot: int, msg: str) -> None:
            self.global_status = {"text": msg, "kind": "info", "progress": idx / max(1, tot), "badge": f"LOTE {idx}/{tot}"}

        def _worker() -> None:
            try:
                col = self.extractor.resolve_batch_list(clean, progress_callback=_prog)
                self._finalize_collection_load(col)
            except Exception as exc:
                self.is_analyzing = False
                self.global_status = {"text": str(exc), "kind": "error", "progress": 0.0, "badge": "ERRO"}
                self.push_toast(str(exc), "error")

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def _finalize_collection_load(self, col: DetectionCollection) -> None:
        already = 0
        self.queue_runtime.clear()
        persist_rows = []

        for it in col.items:
            if self.settings["auto_clean_title"]:
                c = smart_clean_title(it.title, it.uploader)
                it.title, it.uploader = c.title, c.artist
            in_lib = self.history_db.is_already_downloaded(it.item_id, verify_file_exists=True)
            if in_lib:
                already += 1
                # Para playlists/lotes com várias músicas, desmarca as que já existem no disco se skip_history_duplicates estiver ativo.
                # Para vídeo único (len == 1), mantém marcado por padrão para permitir baixar/rebaixar imediatamente!
                if self.settings["skip_history_duplicates"] and len(col.items) > 1:
                    it.selected = False

            self.queue_runtime[it.item_id] = {
                "progress": 0.0,
                "status_text": format_duration(it.duration_seconds),
                "state": "idle",
            }
            persist_rows.append(
                {
                    "item_id": it.item_id,
                    "title": it.title,
                    "uploader": it.uploader,
                    "url": it.url,
                    "duration_seconds": it.duration_seconds,
                    "category": it.category,
                    "album_name": it.album_name,
                    "release_year": it.release_year,
                    "thumbnail_url": it.thumbnail_url,
                    "selected": it.selected,
                    "status": "pending",
                }
            )

        if already > 0:
            col.header_subtitle += f" • {already} já na biblioteca"

        self.current_collection = col
        self.preview_cover_b64 = self._encode_cover_preview(col.thumbnail_bytes)
        self.history_db.save_persistent_queue(persist_rows)

        if col.items:
            first = col.items[0]
            first_folder_art = normalize_artist_folder_name(first.uploader)
            resolved_comp = resolve_composer_for_artist(first.uploader, first.uploader)
            resolved_gen = (
                normalize_primary_genre(
                    "",
                    enabled=bool(self.settings.get("normalize_genres", True)),
                    artist_hint=first.uploader,
                )
                if len(col.items) == 1
                else ""
            )
            self.editor_meta.update(
                {
                    "title": first.title if len(col.items) == 1 else f"[{len(col.items)} itens na fila]",
                    "artist": first.uploader,
                    "album_artist": first_folder_art,
                    "album": first.album_name or col.header_title,
                    "year": first.release_year or "2026",
                    "orig_year": first.release_year or "2026",
                    "genre": resolved_gen,
                    "composer": resolved_comp,
                    "label": first.uploader,
                    "compilation": False,
                    "is_instrumental": False,
                    "clip_start": "",
                    "clip_end": "",
                }
            )
            if len(col.items) == 1:
                # Busca imediatamente a capa oficial do álbum de estúdio (1000x1000) e metadados do catálogo
                # para que a pré-visualização nunca exiba a miniatura do vídeo do YouTube quando o álbum oficial existir!
                try:
                    m = fetch_official_catalog_metadata(first.uploader, first.title, fetch_high_res_cover=True)
                    if m:
                        if m.title:
                            self.editor_meta["title"] = m.title
                            first.title = m.title
                        if m.artist:
                            self.editor_meta["artist"] = m.artist
                            first.uploader = m.artist
                        if m.album_artist:
                            self.editor_meta["album_artist"] = normalize_artist_folder_name(m.album_artist)
                        if m.album:
                            self.editor_meta["album"] = m.album
                            first.album_name = m.album
                        if m.release_date:
                            self.editor_meta["year"] = m.release_date
                            first.release_year = m.release_date[:4]
                        if m.original_year:
                            self.editor_meta["orig_year"] = m.original_year
                        if m.genre:
                            self.editor_meta["genre"] = normalize_primary_genre(
                                m.genre,
                                enabled=bool(self.settings.get("normalize_genres", True)),
                                artist_hint=m.artist or first.uploader,
                            )
                        if m.composer:
                            self.editor_meta["composer"] = m.composer
                        if m.record_label:
                            self.editor_meta["label"] = m.record_label
                        if m.isrc:
                            self.editor_meta["isrc"] = m.isrc
                        if m.bpm > 0:
                            self.editor_meta["bpm"] = str(m.bpm)
                        self.editor_meta["explicit"] = m.explicit
                        if m.artwork_bytes:
                            self.custom_cover_bytes = m.artwork_bytes
                            col.thumbnail_bytes = m.artwork_bytes
                            self.preview_cover_b64 = self._encode_cover_preview(m.artwork_bytes)
                        col.header_title = f"{self.editor_meta['artist']} — {self.editor_meta['title']}"
                        col.header_subtitle = (
                            f"Álbum Oficial: {self.editor_meta['album']} ({self.editor_meta['orig_year']}) • "
                            f"Gênero: {self.editor_meta['genre']} • Compositor: {self.editor_meta['composer']}"
                        )
                except Exception:
                    pass

                is_inst = detect_instrumental_track(
                    title=self.editor_meta["title"],
                    artist=self.editor_meta["artist"],
                    album=self.editor_meta["album"],
                    genre=self.editor_meta["genre"],
                    composer=self.editor_meta["composer"],
                )
                self.editor_meta["is_instrumental"] = is_inst
                if is_inst:
                    prim_comp = resolve_primary_composer(
                        composer=self.editor_meta["composer"],
                        artist=self.editor_meta["artist"],
                        album_artist=self.editor_meta["album_artist"],
                        title=self.editor_meta["title"],
                    )
                    self.editor_meta["composer"] = prim_comp
                    self.editor_meta["title"] = format_instrumental_title(prim_comp, self.editor_meta["title"])
                else:
                    self.fetch_lyrics_async()

        self.is_analyzing = False
        msg = f"{len(col.items)} item(ns) prontos na fila."
        self.global_status = {"text": msg, "kind": "success", "progress": 0.0, "badge": self.global_status["badge"]}
        self.push_toast(msg, "success")

    def toggle_queue_selection(self, mode: str, item_id: str = "", checked: bool = True) -> dict[str, Any]:
        if not self.current_collection:
            return self.get_snapshot()
        if mode == "single":
            for it in self.current_collection.items:
                if it.item_id == item_id:
                    it.selected = checked
                    break
        elif mode == "all":
            for it in self.current_collection.items:
                it.selected = checked
        elif mode == "only_new":
            for it in self.current_collection.items:
                it.selected = not self.history_db.is_already_downloaded(it.item_id, verify_file_exists=True)
        elif mode == "clear":
            if not self.is_processing:
                self.current_collection = None
                self.preview_cover_b64 = ""
                self.history_db.clear_persistent_queue()
                self.global_status["badge"] = "PRONTO"
        return self.get_snapshot()

    def _apply_editor_meta_to_last_saved_file(self) -> bool:
        """
        Regrava metadados, capa 1:1 e letra embutida diretamente no último arquivo salvo
        no disco quando o usuário clica em Auto-Completar Ficha ou Buscar Letra .LRC após baixar.
        """
        target = self.last_saved_file
        if not target or not Path(target).is_file():
            return False
        try:
            existing = extract_existing_file_metadata(target)
            em = self.editor_meta
            title = str(em.get("title") or "").strip()
            if not title or title.startswith("["):
                title = existing.title or Path(target).stem
            artist = str(em.get("artist") or "").strip() or existing.artist or "Desconhecido"
            album_artist = str(em.get("album_artist") or "").strip() or existing.album_artist or artist
            album = str(em.get("album") or "").strip() or existing.album or "Singles"
            year = str(em.get("year") or "").strip() or existing.year or "2026"
            orig_year = str(em.get("orig_year") or "").strip() or existing.orig_year or year[:4]
            genre = str(em.get("genre") or "").strip() or existing.genre or "Music"
            composer = str(em.get("composer") or "").strip() or existing.composer
            label = str(em.get("label") or "").strip() or existing.record_label
            isrc = str(em.get("isrc") or "").strip() or existing.isrc
            origin = detect_origin(
                artist=album_artist or artist,
                title=title,
                album=album,
                genre=genre,
                isrc=isrc,
                explicit_origin=str(em.get("origin") or ""),
            )

            cov_bytes = existing.cover_bytes
            raw_cov = self.custom_cover_bytes
            if raw_cov:
                anchor: CropAnchor = self.settings.get("cover_crop_anchor", "center")
                if anchor not in ("center", "top_left", "bottom_right"):
                    anchor = "center"
                try:
                    cov_bytes = crop_cover_with_anchor(raw_cov, anchor=anchor, target_size=800)
                except Exception:
                    cov_bytes = raw_cov

            unsynced_lyr = existing.unsynced_lyrics
            synced_lyr = existing.synced_lyrics_lrc
            lrc_manual = str(em.get("synced_lyrics") or "").strip()
            if lrc_manual:
                bi_plain, bi_lrc = format_bilingual_lyrics(
                    plain_lyrics="" if "[00:" in lrc_manual else lrc_manual,
                    synced_lrc=lrc_manual if "[00:" in lrc_manual else "",
                    is_international=(origin == "Internacional"),
                )
                if bi_lrc:
                    synced_lyr = bi_lrc
                if bi_plain:
                    unsynced_lyr = bi_plain

            bpm_val = existing.bpm
            m_bpm = str(em.get("bpm") or "").strip()
            if m_bpm.isdigit():
                bpm_val = int(m_bpm)

            meta = MediaMetadata(
                title=title,
                artist=artist,
                album_artist=album_artist,
                album=album,
                track_number=existing.track_number or 1,
                track_total=existing.track_total or 1,
                is_compilation=bool(em.get("compilation", False)),
                composer=composer,
                record_label=label,
                release_date=year,
                original_year=orig_year,
                genre=genre,
                origin=origin,
                isrc=isrc,
                bpm=bpm_val,
                initial_key=str(em.get("key") or "").strip() or existing.initial_key,
                explicit=bool(em.get("explicit", False)),
                cover_bytes=cov_bytes,
                unsynced_lyrics=unsynced_lyr,
                synced_lyrics_lrc=synced_lyr,
            )
            write_metadata(target, meta, write_lrc_sidecar=False)
            return True
        except Exception as exc:
            log_event("WARNING", f"Falha ao atualizar tags do arquivo '{target}': {exc}")
            return False

    def fetch_catalog_tags_async(self) -> None:
        artist = self.editor_meta["artist"]
        title = self.editor_meta["title"]
        if (not title or title.startswith("[")) and self.current_collection and self.current_collection.items:
            title = self.current_collection.items[0].title
            artist = artist or self.current_collection.items[0].uploader
        if not title:
            return

        def _w() -> None:
            m = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=True)
            if not m:
                self.push_toast("Nenhuma ficha exata encontrada no catálogo oficial.", "warning")
                return
            if m.title:
                self.editor_meta["title"] = m.title
            if m.artist:
                self.editor_meta["artist"] = m.artist
            if m.album_artist:
                self.editor_meta["album_artist"] = m.album_artist
            if m.album:
                self.editor_meta["album"] = m.album
            if m.release_date:
                self.editor_meta["year"] = m.release_date
            if m.original_year:
                self.editor_meta["orig_year"] = m.original_year
            if m.genre:
                self.editor_meta["genre"] = normalize_primary_genre(
                    m.genre,
                    enabled=bool(self.settings.get("normalize_genres", True)),
                    artist_hint=m.artist or artist,
                )
            if m.composer:
                self.editor_meta["composer"] = m.composer
            if m.record_label:
                self.editor_meta["label"] = m.record_label
            if m.isrc:
                self.editor_meta["isrc"] = m.isrc
            if m.bpm > 0:
                self.editor_meta["bpm"] = str(m.bpm)
            self.editor_meta["explicit"] = m.explicit
            if m.artwork_bytes:
                self.custom_cover_bytes = m.artwork_bytes
                self.preview_cover_b64 = self._encode_cover_preview(m.artwork_bytes)
                if self.current_collection:
                    self.current_collection.thumbnail_bytes = m.artwork_bytes
            if self.current_collection and len(self.current_collection.items) == 1:
                first = self.current_collection.items[0]
                if m.title:
                    first.title = m.title
                if m.artist:
                    first.uploader = m.artist
                if m.album:
                    first.album_name = m.album
                self.current_collection.header_title = f"{self.editor_meta['artist']} — {self.editor_meta['title']}"

            updated_disk = self._apply_editor_meta_to_last_saved_file()
            suffix = " (e gravada no arquivo MP3!)" if updated_disk else "!"
            self.push_toast(f"Ficha oficial e capa do álbum '{m.album}' aplicadas via {m.source}{suffix}", "success")

        threading.Thread(target=_w, daemon=True).start()

    def fetch_lyrics_async(self) -> None:
        artist = self.editor_meta["artist"]
        title = self.editor_meta["title"]
        dur = 0
        if self.current_collection and self.current_collection.items:
            f = self.current_collection.items[0]
            if not title or title.startswith("["):
                title = f.title
            artist = artist or f.uploader
            dur = f.duration_seconds
        if not title:
            return

        def _w() -> None:
            res = fetch_lyrics_lrclib(artist=artist, title=title, duration_sec=dur)
            txt = res.synced_lrc or res.plain_lyrics
            if txt:
                self.editor_meta["synced_lyrics"] = txt
                updated_disk = self._apply_editor_meta_to_last_saved_file()
                suffix = " e gravada no MP3!" if updated_disk else "!"
                self.push_toast(f"Letra sincronizada (.LRC) carregada via LRCLIB{suffix}", "success")
            else:
                self.push_toast("Nenhuma letra encontrada no LRCLIB para esta faixa.", "warning")

        threading.Thread(target=_w, daemon=True).start()

    # --- EXECUÇÃO DA FILA PARALELA + PAUSA / CANCELAMENTO / RETRY ---
    def start_queue_processing(self) -> dict[str, Any]:
        if self.is_processing:
            return {"ok": False, "error": "A fila já está em processamento."}
        if not self.current_collection or not self.current_collection.items:
            return {"ok": False, "error": "A fila está vazia."}

        selected = [
            it
            for it in self.current_collection.items
            if it.selected and self.queue_runtime.get(it.item_id, {}).get("state") != "done"
        ]
        if not selected:
            selected = [it for it in self.current_collection.items if it.selected]
        if not selected:
            return {"ok": False, "error": "Selecione pelo menos uma faixa na fila."}

        return self._launch_queue_batch(selected)

    def _launch_queue_batch(self, items: list[DetectedMediaItem]) -> dict[str, Any]:
        out_root = self.settings["download_folder"] or str(get_default_music_library_dir())
        os.makedirs(out_root, exist_ok=True)
        self.settings_mgr.save(self.settings)

        self.is_processing = True
        self.is_paused = False
        self._cancel_requested = False
        self._pause_event.set()
        self.last_batch_summary = None
        self.global_status = {
            "text": f"Iniciando fila ({len(items)} itens)...",
            "kind": "info",
            "progress": 0.0,
            "badge": "PROCESSANDO",
        }

        threading.Thread(target=self._queue_worker, args=(items, out_root), daemon=True).start()
        return {"ok": True}

    def retry_queue_item(self, item_id: str) -> dict[str, Any]:
        if self.is_processing:
            return {"ok": False, "error": "Aguarde o processamento atual terminar."}
        if not self.current_collection or not self.current_collection.items:
            return {"ok": False, "error": "Nenhum item na fila."}

        target = next((it for it in self.current_collection.items if it.item_id == item_id), None)
        if not target:
            return {"ok": False, "error": "Faixa não encontrada na fila."}

        target.selected = True
        self.queue_runtime[target.item_id] = {
            "progress": 0.0,
            "status_text": "Tentando novamente...",
            "state": "idle",
            "error_detail": "",
        }
        return self._launch_queue_batch([target])

    def retry_failed_items(self) -> dict[str, Any]:
        if self.is_processing:
            return {"ok": False, "error": "Aguarde o processamento atual terminar."}
        if not self.current_collection or not self.current_collection.items:
            return {"ok": False, "error": "Nenhum item na fila."}

        failed_items = [
            it
            for it in self.current_collection.items
            if self.queue_runtime.get(it.item_id, {}).get("state") == "error"
        ]
        if not failed_items:
            return {"ok": False, "error": "Nenhum download com erro para tentar novamente."}

        for it in failed_items:
            it.selected = True
            self.queue_runtime[it.item_id] = {
                "progress": 0.0,
                "status_text": "Na fila para nova tentativa...",
                "state": "idle",
                "error_detail": "",
            }
        return self._launch_queue_batch(failed_items)

    def dismiss_batch_summary(self) -> dict[str, Any]:
        self.last_batch_summary = None
        return {"ok": True}

    def clear_session_completed(self) -> dict[str, Any]:
        self.session_completed.clear()
        return {"ok": True}

    def open_folder_path(self, folder_path: str) -> dict[str, Any]:
        if not folder_path:
            return {"ok": False, "error": "Pasta inválida."}
        p = Path(folder_path).resolve()
        lib_root = Path(self.settings["download_folder"]).resolve()
        if not p.is_relative_to(lib_root):
            return {"ok": False, "error": "Acesso restrito à pasta da biblioteca."}
        if not p.exists():
            return {"ok": False, "error": "A pasta ainda não existe no disco."}
        target = p.parent if p.is_file() else p
        _open_in_windows_explorer(p if p.is_file() else target)
        return {"ok": True}

    def toggle_pause_queue(self) -> dict[str, Any]:
        if not self.is_processing:
            return {"ok": False}
        if self._pause_event.is_set():
            self._pause_event.clear()
            self.is_paused = True
            self.global_status["text"] = "Fila pausada. Clique em Retomar para continuar."
            self.global_status["badge"] = "PAUSADO"
            self.push_toast("Fila pausada.", "warning")
        else:
            self._pause_event.set()
            self.is_paused = False
            self.global_status["text"] = "Retomando downloads..."
            self.global_status["badge"] = "PROCESSANDO"
            self.push_toast("Fila retomada!", "info")
        return {"ok": True, "is_paused": self.is_paused}

    def cancel_queue(self) -> dict[str, Any]:
        if not self.is_processing:
            return {"ok": False}
        self._cancel_requested = True
        self.is_paused = False
        self._pause_event.set()
        self.global_status["text"] = "Cancelando fila e removendo arquivos temporários..."
        self.global_status["badge"] = "CANCELANDO"
        return {"ok": True}

    def _queue_worker(self, items: list[DetectedMediaItem], output_root: str) -> None:
        ffmpeg_path = get_ffmpeg_path()
        total = len(items)
        is_single_collection = bool(self.current_collection and len(self.current_collection.items) == 1)
        completed = 0
        failed = 0
        done_tasks = 0
        m3u_entries: list[M3UTrackEntry] = []
        batch_artists: list[str] = []
        batch_folders: list[str] = []
        last_saved_info: dict[str, str] = {}
        root_path = Path(output_root).resolve()

        max_workers = max(1, min(3, int(self.settings.get("parallel_workers", 2))))
        if total == 1:
            max_workers = 1

        def _runner(pair: tuple[int, DetectedMediaItem]):
            idx, item = pair
            self._pause_event.wait()
            if self._cancel_requested:
                return idx, item, (False, [], None, "Cancelado")
            with self._lock:
                self.rate_limiter.wait_next_slot()
            if self._cancel_requested:
                return idx, item, (False, [], None, "Cancelado")

            self.queue_runtime[item.item_id] = {"progress": 0.05, "status_text": "Baixando...", "state": "active"}
            self.history_db.update_queue_item_status(item.item_id, "downloading")
            self.global_status["text"] = f"[{idx}/{total}] Baixando: {item.title}"
            return idx, item, self._download_and_enrich_item(
                item,
                idx,
                total,
                output_root,
                ffmpeg_path,
                is_single_collection=is_single_collection,
            )

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_runner, (idx, it)) for idx, it in enumerate(items, start=1)]
            for fut in as_completed(futs):
                idx, item, (ok, saved_paths, meta, err_msg) = fut.result()
                done_tasks += 1

                if ok and saved_paths:
                    completed += len(saved_paths)
                    primary_path = saved_paths[-1].resolve()
                    self.last_saved_file = primary_path
                    try:
                        rel_primary = str(primary_path.relative_to(root_path))
                    except ValueError:
                        rel_primary = primary_path.name

                    is_inst = bool(
                        meta
                        and detect_instrumental_track(
                            title=meta.title,
                            artist=meta.artist,
                            album=meta.album,
                            genre=meta.genre,
                            composer=meta.composer,
                        )
                    )
                    comp_name = (meta.composer if meta else "") or ""

                    self.queue_runtime[item.item_id] = {
                        "progress": 1.0,
                        "status_text": f"{len(saved_paths)} faixas salvas" if len(saved_paths) > 1 else "Concluído",
                        "state": "done",
                        "saved_path": str(primary_path),
                        "rel_path": rel_primary,
                        "folder_path": str(primary_path.parent),
                        "is_instrumental": is_inst,
                        "composer": comp_name,
                        "format": primary_path.suffix.lstrip(".").upper(),
                        "error_detail": "",
                    }
                    self.history_db.update_queue_item_status(item.item_id, "completed")

                    if meta:
                        with self._lock:
                            if meta.album_artist and meta.album_artist not in batch_artists:
                                batch_artists.append(meta.album_artist)
                            for idx_sp, sp in enumerate(saved_paths):
                                sp_res = sp.resolve()
                                self._known_external_files.add(str(sp_res))
                                rec_vid = (
                                    item.item_id
                                    if len(saved_paths) == 1
                                    else f"{item.item_id}_ch{idx_sp + 1:02d}"
                                )
                                rec_title = meta.title if len(saved_paths) == 1 else re.sub(r"^\d{1,3}\s*-\s*", "", sp.stem)
                                try:
                                    sp_rel = str(sp_res.relative_to(root_path))
                                except ValueError:
                                    sp_rel = sp_res.name
                                folder_str = str(sp_res.parent)
                                if folder_str not in batch_folders:
                                    batch_folders.append(folder_str)

                                after_tags = extract_existing_file_metadata(sp_res)
                                self.history_db.record_download(
                                    video_id=rec_vid,
                                    title=rec_title,
                                    artist=meta.artist,
                                    album=meta.album,
                                    file_path=sp_res,
                                    media_format=sp_res.suffix.lstrip("."),
                                    isrc=meta.isrc if len(saved_paths) == 1 else "",
                                    origin=meta.origin,
                                    genre=meta.genre,
                                    source_origin="app",
                                    needs_review=0,
                                    duration_sec=after_tags.duration_sec or item.duration_seconds,
                                    bitrate_kbps=after_tags.bitrate_kbps,
                                    year=(meta.original_year or meta.release_date or "")[:4],
                                    has_cover=1 if after_tags.has_cover else 0,
                                    cover_quality=after_tags.cover_quality,
                                    has_lyrics=1 if after_tags.has_lyrics else 0,
                                )
                                m3u_entries.append(
                                    M3UTrackEntry(
                                        file_path=sp_res,
                                        title=rec_title,
                                        artist=meta.artist,
                                        duration_seconds=item.duration_seconds,
                                    )
                                )
                                comp_entry = {
                                    "item_id": rec_vid,
                                    "title": rec_title,
                                    "artist": meta.artist,
                                    "album_artist": meta.album_artist,
                                    "album": meta.album,
                                    "format": sp_res.suffix.lstrip(".").upper(),
                                    "file_path": str(sp_res),
                                    "rel_path": sp_rel,
                                    "folder_path": folder_str,
                                    "is_instrumental": is_inst,
                                    "composer": comp_name,
                                    "completed_at": time.strftime("%H:%M:%S"),
                                }
                                self.session_completed = [
                                    c for c in self.session_completed if c.get("file_path") != str(sp_res)
                                ]
                                self.session_completed.insert(0, comp_entry)
                                self.session_completed = self.session_completed[:200]
                                last_saved_info = {
                                    "file_path": str(sp_res),
                                    "title": rec_title,
                                    "artist": meta.artist,
                                    "folder_path": folder_str,
                                    "rel_path": sp_rel,
                                }
                    log_event("INFO", f"Download concluído: {item.title} -> {saved_paths[0]}")
                else:
                    failed += 1
                    st_lbl = "Cancelado" if "Cancelado" in err_msg else f"Falha: {err_msg[:55]}"
                    self.queue_runtime[item.item_id] = {
                        "progress": 0.0,
                        "status_text": st_lbl,
                        "state": "error",
                        "error_detail": err_msg,
                    }
                    self.history_db.update_queue_item_status(item.item_id, "failed")
                    if "Cancelado" not in err_msg:
                        self.push_toast(f"Falha em '{item.title}': {err_msg}", "error")
                    log_event("WARNING", f"Item não processado ({item.title}): {err_msg}")

                self.global_status["progress"] = done_tasks / max(1, total)

        m3u_file: Path | None = None
        if not self._cancel_requested and self.settings["export_m3u8"] and len(m3u_entries) > 1 and self.current_collection:
            try:
                m3u_file = export_m3u8_playlist(
                    playlist_dir=output_root,
                    playlist_name=self.editor_meta["album"] or self.current_collection.header_title,
                    tracks=m3u_entries,
                )
            except Exception:
                pass

        was_cancelled = self._cancel_requested

        if was_cancelled:
            msg = f"Fila cancelada ({completed} concluída(s) antes de parar)."
            self.global_status = {"text": msg, "kind": "warning", "progress": 0.0, "badge": "CANCELADO"}
            self.push_toast(msg, "warning")
        else:
            if failed == 0:
                self.history_db.clear_persistent_queue()
            summary = f"{completed} arquivo(s) salvos com metadados completos"
            if m3u_file:
                summary += f" + {m3u_file.name}"
            if failed:
                summary += f" ({failed} com erro)"
            self.last_batch_summary = {
                "id": secrets.token_hex(6),
                "completed_count": completed,
                "failed_count": failed,
                "total_count": total,
                "artists": batch_artists[:5],
                "folders": batch_folders[:5],
                "last_file_path": last_saved_info.get("file_path", ""),
                "last_title": last_saved_info.get("title", ""),
                "last_artist": last_saved_info.get("artist", ""),
                "last_dir": last_saved_info.get("folder_path", output_root),
                "last_rel_path": last_saved_info.get("rel_path", ""),
                "finished_at": time.strftime("%H:%M"),
            }
            self._last_snapshot_prune_ts = 0.0
            self.global_status = {
                "text": summary,
                "kind": "success" if completed > 0 else "error",
                "progress": 1.0 if completed > 0 else 0.0,
                "badge": "CONCLUÍDO" if completed > 0 else "FALHA",
            }
            self.push_toast(summary, "success" if completed > 0 else "error")

        self.is_processing = False
        self.is_paused = False
        self._cancel_requested = False
        self._pause_event.set()

    def _download_and_enrich_item(
        self,
        item: DetectedMediaItem,
        track_index: int,
        track_total: int,
        output_root: str,
        ffmpeg_path: str | None,
        is_single_collection: bool = True,
    ) -> tuple[bool, list[Path], MediaMetadata | None, str]:
        mode = self.settings["download_mode"]
        quality = self.settings["quality"]
        flat_single = not self.settings["organize_hierarchy"]
        target_ext = self.get_output_ext()
        tmpl = str(self.settings.get("folder_template") or "nacional_artista")

        if self.settings["auto_clean_title"]:
            cl = smart_clean_title(item.title, item.uploader)
            base_title, base_artist = cl.title, cl.artist
        else:
            base_title, base_artist = item.title, item.uploader

        use_single_editor = is_single_collection
        ui_artist = (self.editor_meta["artist"].strip() if use_single_editor else base_artist) or base_artist
        if use_single_editor:
            ui_album_artist = self.editor_meta["album_artist"].strip() or normalize_artist_folder_name(ui_artist)
            ui_album = self.editor_meta["album"].strip() or item.album_name or "Singles"
            ui_year = self.editor_meta["year"].strip() or item.release_year or "2026"
            ui_title = (
                self.editor_meta["title"].strip()
                if not self.editor_meta["title"].startswith("[")
                else base_title
            ) or base_title
        else:
            ui_album_artist = "Various Artists" if self.editor_meta.get("compilation") else normalize_artist_folder_name(base_artist)
            ui_album = item.album_name or self.editor_meta["album"].strip() or "Singles"
            ui_year = item.release_year or self.editor_meta["year"].strip() or "2026"
            ui_title = base_title

        cat_match = None
        if mode == "musica" or self.settings["auto_catalog_tags"]:
            cat_match = fetch_official_catalog_metadata(ui_artist, ui_title, fetch_high_res_cover=True)
            if cat_match:
                ui_title = cat_match.title or ui_title
                ui_artist = cat_match.artist or ui_artist
                if not self.editor_meta["compilation"]:
                    ui_album_artist = normalize_artist_folder_name(cat_match.album_artist or cat_match.artist or ui_artist)
                # Sempre prioriza o álbum oficial de estúdio retornado pelo catálogo (ex: 'Humbug')
                # a menos que o usuário tenha digitado manualmente um nome de álbum customizado diferente do título da playlist
                if cat_match.album and (
                    ui_album in ("", "Singles", item.album_name)
                    or (self.current_collection and ui_album == self.current_collection.header_title)
                ):
                    ui_album = cat_match.album
                if cat_match.release_date:
                    ui_year = cat_match.release_date

        raw_genre_hint = (
            (cat_match.genre if cat_match and cat_match.genre else "")
            or (self.editor_meta.get("genre", "").strip() if use_single_editor else "")
            or ""
        )
        resolved_genre = normalize_primary_genre(
            raw_genre_hint,
            enabled=bool(self.settings.get("normalize_genres", True)),
            artist_hint=ui_album_artist or ui_artist,
        )
        resolved_origin = detect_origin(
            artist=ui_album_artist or ui_artist,
            title=ui_title,
            album=ui_album,
            genre=raw_genre_hint or resolved_genre,
            isrc=(cat_match.isrc if cat_match and cat_match.isrc else self.editor_meta.get("isrc", "")),
            country_code=(cat_match.country if cat_match else ""),
            explicit_origin=(self.editor_meta.get("origin", "") if use_single_editor else ""),
        )
        resolved_composer = resolve_composer_for_artist(
            artist=ui_artist,
            album_artist=ui_album_artist,
            existing_composer=(
                (cat_match.composer if cat_match and cat_match.composer else "")
                or (self.editor_meta.get("composer", "").strip() if use_single_editor else "")
            ),
        )
        is_instrumental = (
            bool(self.editor_meta.get("is_instrumental", False)) if use_single_editor else False
        ) or detect_instrumental_track(
            title=ui_title,
            artist=ui_artist,
            album=ui_album,
            genre=raw_genre_hint or resolved_genre,
            composer=resolved_composer,
        )
        primary_composer = ""
        if is_instrumental:
            primary_composer = resolve_primary_composer(
                composer=resolved_composer,
                artist=ui_artist,
                album_artist=ui_album_artist,
                title=ui_title,
            )
            ui_title = format_instrumental_title(primary_composer, ui_title)
            resolved_composer = primary_composer
            if tmpl in ("nacional_artista", "artista"):
                ui_album_artist = primary_composer
        elif tmpl in ("nacional_artista", "artista"):
            ui_album_artist = normalize_artist_folder_name(ui_album_artist)

        effective_track_num = (
            cat_match.track_number
            if (use_single_editor and cat_match and cat_match.track_number > 0)
            else track_index
        )
        effective_track_total = (
            cat_match.track_total
            if (use_single_editor and cat_match and cat_match.track_total > 0)
            else track_total
        )

        try:
            final_path = build_safe_media_path(
                base_dir=output_root,
                album_artist=ui_album_artist,
                year=ui_year,
                album=ui_album,
                track_number=effective_track_num,
                title=ui_title,
                ext=target_ext,
                flat_single=flat_single,
                origin=resolved_origin,
                genre=resolved_genre,
                folder_template=tmpl,
                custom_template=str(self.settings.get("custom_folder_template") or ""),
                is_instrumental=is_instrumental,
                composer=primary_composer,
            )
        except SecurityError as sec_err:
            return False, [], None, str(sec_err)

        final_path.parent.mkdir(parents=True, exist_ok=True)
        outtmpl_stem = str(final_path.with_suffix("")) + ".%(ext)s"

        def _hook(d: dict[str, Any]) -> None:
            self._pause_event.wait()
            if self._cancel_requested:
                raise QueueCancelledError("Cancelado")
            if d.get("status") == "downloading":
                tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                dl = d.get("downloaded_bytes", 0)
                if tot > 0:
                    frac = min(max(dl / tot, 0.0), 1.0)
                    self.queue_runtime[item.item_id] = {
                        "progress": frac,
                        "status_text": f"{int(frac * 100)}%",
                        "state": "active",
                    }
                    if track_total == 1:
                        self.global_status["progress"] = frac

        ydl_opts: dict[str, Any] = {
            "outtmpl": outtmpl_stem,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [_hook],
            "retries": 3,
            **build_yt_runtime_opts(),
        }
        if ffmpeg_path:
            ydl_opts["ffmpeg_location"] = ffmpeg_path

        cookies_p = str(self.settings.get("cookies_file") or "").strip()
        if cookies_p and Path(cookies_p).is_file():
            ydl_opts["cookiefile"] = cookies_p
        proxy_u = str(self.settings.get("proxy_url") or "").strip()
        if proxy_u:
            try:
                ydl_opts["proxy"] = validate_proxy_url(proxy_u)
            except SecurityError as proxy_err:
                return False, [], None, str(proxy_err)

        postprocessors: list[dict[str, Any]] = []
        if self.settings["sponsorblock"] and ffmpeg_path:
            ydl_opts["sponsorblock_remove"] = ["music_offtopic", "sponsor", "intro", "outro"]
            postprocessors.extend(
                [
                    {"key": "SponsorBlock", "categories": ["music_offtopic", "sponsor", "intro", "outro"], "when": "after_filter"},
                    {"key": "ModifyChapters", "remove_sponsor_segments": ["music_offtopic", "sponsor", "intro", "outro"]},
                ]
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
                    br = "320" if "320" in quality else "192"
                    postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": br})
        else:
            h_f = ""
            if "1080p" in quality and "4K" not in quality:
                h_f = "[height<=1080]"
            elif "720p" in quality:
                h_f = "[height<=720]"
            elif "480p" in quality:
                h_f = "[height<=480]"
            if ffmpeg_path:
                ydl_opts["format"] = f"bestvideo{h_f}[ext=mp4]+bestaudio[ext=m4a]/bestvideo{h_f}+bestaudio/best{h_f}[ext=mp4]/best"
                ydl_opts["merge_output_format"] = "mp4"
            else:
                ydl_opts["format"] = f"best{h_f}[ext=mp4]/best"
            if self.settings["download_subtitles"]:
                ydl_opts.update({"writesubtitles": True, "writeautomaticsub": True, "subtitleslangs": ["pt.*", "en.*"], "subtitlesformat": "srt/best"})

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
                self._cleanup_partials(final_path)
                return False, [], None, "Cancelado pelo usuário"
            except Exception as exc:
                last_err = str(exc)
                if self._cancel_requested or "Cancelado" in last_err:
                    self._cleanup_partials(final_path)
                    return False, [], None, "Cancelado pelo usuário"
                if "429" in last_err or "rate" in last_err.lower():
                    time.sleep(self.rate_limiter.compute_backoff(attempt))
                else:
                    break

        if not info:
            return False, [], None, classify_extraction_error(last_err)

        actual_path = final_path
        if not actual_path.exists():
            escaped_stem = re.sub(r"([\[\]?*])", r"[\1]", final_path.stem)
            cands = [
                c
                for c in final_path.parent.glob(escaped_stem + ".*")
                if c.suffix.lower() in (".mp3", ".flac", ".m4a", ".opus", ".mp4", ".webm")
            ]
            if not cands:
                cands = [
                    c
                    for c in final_path.parent.iterdir()
                    if c.is_file()
                    and c.stem == final_path.stem
                    and c.suffix.lower() in (".mp3", ".flac", ".m4a", ".opus", ".mp4", ".webm")
                ]
            if cands:
                actual_path = cands[0]
            else:
                return False, [], None, "Arquivo não encontrado após extração."

        # Garante que se o FFmpeg estava ausente ou o container veio diferente (ex: .webm/.m4a quando pediu .mp3),
        # converte explicitamente via FFmpeg se disponível para entregar sempre o formato prometido!
        if mode == "musica" and actual_path.suffix.lower() != f".{target_ext}" and ffmpeg_path:
            converted_target = final_path.with_suffix(f".{target_ext}")
            conv_args = [str(ffmpeg_path), "-hide_banner", "-loglevel", "error", "-y", "-i", str(actual_path), "-vn"]
            if target_ext == "flac":
                conv_args.extend(["-c:a", "flac"])
            elif target_ext == "m4a":
                conv_args.extend(["-c:a", "aac", "-b:a", "256k"])
            elif target_ext == "opus":
                conv_args.extend(["-c:a", "libopus", "-b:a", "160k"])
            else:
                br = "320k" if "320" in quality else "192k"
                conv_args.extend(["-c:a", "libmp3lame", "-b:a", br])
            conv_args.append(str(converted_target))
            try:
                subprocess.run(
                    conv_args,
                    capture_output=True,
                    timeout=180,
                    check=True,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0,
                )
                if converted_target.is_file() and converted_target.stat().st_size > 1024:
                    try:
                        actual_path.unlink()
                    except Exception:
                        pass
                    actual_path = converted_target
            except Exception as conv_exc:
                log_event("WARNING", f"Conversão complementar FFmpeg falhou: {conv_exc}")

        # Clip Trimmer + Filtros DSP + Mastering Presets
        c_start = parse_timecode_to_seconds(self.editor_meta.get("clip_start", "")) if use_single_editor else None
        c_end = parse_timecode_to_seconds(self.editor_meta.get("clip_end", "")) if use_single_editor else None
        preset_name = str(self.settings.get("dsp_preset") or "Original (Transparente)")

        if ffmpeg_path and (
            mode == "musica"
            or c_start is not None
            or c_end is not None
        ):
            apply_audio_dsp_filters(
                actual_path,
                ffmpeg_path=ffmpeg_path,
                trim_silence=bool(self.settings["trim_silence"]) if mode == "musica" else False,
                apply_active_loudnorm=bool(self.settings["active_loudnorm"]) if mode == "musica" else False,
                dsp_preset_name=preset_name if mode == "musica" else "Original (Transparente)",
                clip_start_sec=c_start,
                clip_end_sec=c_end,
            )

        # Prioridade de capa:
        # 1. Capa escolhida manualmente do PC pelo usuário (quando faixa única)
        # 2. Capa oficial 1000x1000 do álbum via Deezer/iTunes
        # 3. Capa em memória da pré-visualização (quando faixa única)
        # 4. Miniatura do YouTube (último recurso)
        raw_cov = (
            (self.user_picked_cover_bytes if use_single_editor else None)
            or (cat_match.artwork_bytes if cat_match and cat_match.artwork_bytes else None)
            or (self.custom_cover_bytes if use_single_editor else None)
            or (
                self.current_collection.thumbnail_bytes
                if (use_single_editor and self.current_collection and self.current_collection.thumbnail_bytes)
                else fetch_thumbnail_bytes(str(info.get("thumbnail") or item.thumbnail_url))
            )
        )
        anchor: CropAnchor = self.settings.get("cover_crop_anchor", "center")
        if anchor not in ("center", "top_left", "bottom_right"):
            anchor = "center"
        cropped_cov = None
        if raw_cov:
            try:
                cropped_cov = crop_cover_with_anchor(raw_cov, anchor=anchor, target_size=800)
            except Exception:
                cropped_cov = None

        meta = build_metadata_from_yt_info(
            info=info,
            track_index=effective_track_num,
            track_total=effective_track_total,
            album_override=ui_album,
            album_artist_override=ui_album_artist,
            is_compilation=bool(self.editor_meta["compilation"]),
            raw_cover_bytes=None,
        )
        meta.cover_bytes = cropped_cov
        meta.title = ui_title
        meta.artist = ui_artist
        meta.release_date = ui_year
        meta.original_year = (
            (cat_match.original_year if cat_match and cat_match.original_year else "")
            or self.editor_meta["orig_year"].strip()
            or ui_year[:4]
        )
        meta.origin = resolved_origin
        meta.genre = resolved_genre
        meta.composer = resolved_composer
        meta.record_label = (
            (cat_match.record_label if cat_match and cat_match.record_label else "")
            or (self.editor_meta["label"].strip() if use_single_editor else "")
            or meta.record_label
        )
        meta.isrc = (
            (cat_match.isrc if cat_match and cat_match.isrc else "")
            or (self.editor_meta["isrc"].strip() if use_single_editor else "")
            or meta.isrc
        )
        meta.musicbrainz_track_id = (
            (cat_match.musicbrainz_track_id if cat_match and cat_match.musicbrainz_track_id else "")
            or meta.musicbrainz_track_id
        )
        meta.explicit = cat_match.explicit if cat_match else bool(self.editor_meta["explicit"])
        if cat_match and cat_match.bpm > 0 and meta.bpm == 0:
            meta.bpm = cat_match.bpm

        if self.settings["measure_lufs"] and ffmpeg_path:
            loud = analyze_ebur128_loudness(actual_path, ffmpeg_path=ffmpeg_path)
            if loud:
                meta.replaygain_track_gain = loud.formatted_gain
                meta.replaygain_track_peak = loud.formatted_peak

        m_bpm = str(self.editor_meta.get("bpm") or "").strip()
        m_key = str(self.editor_meta.get("key") or "").strip()
        if m_bpm.isdigit():
            meta.bpm = int(m_bpm)
        if m_key:
            meta.initial_key = m_key

        if self.settings["detect_bpm_key"] and ffmpeg_path and (meta.bpm == 0 or not meta.initial_key):
            bk = detect_audio_bpm_and_key(actual_path, ffmpeg_path=ffmpeg_path)
            if bk:
                if meta.bpm == 0:
                    meta.bpm = bk.bpm
                if not meta.initial_key:
                    camelot = camelot_from_musical_key(bk.musical_key)
                    meta.initial_key = f"{bk.musical_key} ({camelot})" if camelot else bk.musical_key

        lrc_manual = str(self.editor_meta.get("synced_lyrics") or "").strip()
        is_intl = resolved_origin == "Internacional"
        if use_single_editor and lrc_manual:
            bi_plain, bi_lrc = format_bilingual_lyrics(
                plain_lyrics="" if "[00:" in lrc_manual else lrc_manual,
                synced_lrc=lrc_manual if "[00:" in lrc_manual else "",
                is_international=is_intl,
            )
            if bi_lrc:
                meta.synced_lyrics_lrc = bi_lrc
            if bi_plain:
                meta.unsynced_lyrics = bi_plain
        elif mode == "musica" and not is_instrumental:
            lrc_res = fetch_lyrics_lrclib(
                artist=meta.artist,
                title=meta.title,
                album=meta.album,
                duration_sec=int(info.get("duration") or item.duration_seconds or 0),
            )
            if lrc_res.synced_lrc or lrc_res.plain_lyrics:
                bi_plain, bi_lrc = format_bilingual_lyrics(
                    plain_lyrics=lrc_res.plain_lyrics,
                    synced_lrc=lrc_res.synced_lrc,
                    is_international=is_intl,
                )
                if bi_lrc:
                    meta.synced_lyrics_lrc = bi_lrc
                if bi_plain:
                    meta.unsynced_lyrics = bi_plain

        # Não gera arquivos externos (album.nfo, cover.jpg, folder.jpg, .lrc) — tudo vai embutido no arquivo de áudio.
        if self.settings["split_chapters"] and len(meta.chapters) > 1 and ffmpeg_path:
            splits = split_media_by_chapters(
                source_file=actual_path,
                base_dir=output_root,
                base_meta=meta,
                chapters=meta.chapters,
                ffmpeg_path=ffmpeg_path,
                flat_single=flat_single,
                remove_original_after_split=True,
            )
            if splits:
                return True, splits, meta, ""
        elif self.settings["generate_cue"] and len(meta.chapters) > 1 and mode == "musica":
            try:
                generate_cue_sheet(actual_path, meta, meta.chapters)
            except Exception:
                pass

        try:
            write_metadata(actual_path, meta, write_lrc_sidecar=False)
        except Exception as tag_err:
            return True, [actual_path], meta, f"Aviso de tag: {tag_err}"

        if tmpl in ("nacional_artista", "artista"):
            cleanup_shared_folder_art(actual_path.parent)
        elif self.settings.get("write_plex_assets"):
            try:
                write_media_server_assets(
                    album_dir=actual_path.parent,
                    album_title=meta.album,
                    album_artist=meta.album_artist,
                    year=meta.original_year or meta.release_date[:4],
                    genre=meta.genre,
                    cover_bytes=meta.cover_bytes,
                )
            except Exception as plex_exc:
                log_event("WARNING", f"Falha ao gravar assets Plex/Jellyfin: {plex_exc}")

        return True, [actual_path], meta, ""

    def _cleanup_partials(self, base_target: Path) -> None:
        if not base_target.parent.exists():
            return
        for p in base_target.parent.glob(base_target.stem + "*"):
            if p.suffix.lower() in (".part", ".ytdl", ".temp") or ".part" in p.name:
                try:
                    p.unlink()
                except Exception:
                    pass

    def _get_track_cover_url(self, p: Path, cover_bytes: bytes | None = None) -> str:
        """
        Retorna a URL servida localmente para a capa REAL embutida na própria faixa,
        com hash dependente de (caminho + mtime_ns + tamanho) para invalidar o cache
        instantaneamente sempre que o usuário editar ou substituir a capa do arquivo.
        """
        if not self.media_server or not p.is_file():
            return ""
        try:
            emb_bytes = cover_bytes
            if emb_bytes is None:
                tags_emb = extract_existing_file_metadata(p)
                emb_bytes = tags_emb.cover_bytes
            if emb_bytes:
                st = p.stat()
                cov_cache_dir = Path.home() / ".central_de_musica" / "cover_cache"
                cov_cache_dir.mkdir(parents=True, exist_ok=True)
                key_str = f"{p.resolve()}|{st.st_mtime_ns}|{st.st_size}"
                cov_hash = hashlib.sha1(key_str.encode("utf-8")).hexdigest()[:16]
                cached_jpg = cov_cache_dir / f"{cov_hash}.jpg"
                if not cached_jpg.is_file():
                    cached_jpg.write_bytes(emb_bytes)
                return self.media_server.register_media_file(cached_jpg)
        except Exception:
            pass

        tmpl = str(self.settings.get("folder_template") or "nacional_artista")
        if tmpl not in ("nacional_artista", "artista"):
            cov_file = p.parent / "cover.jpg"
            if cov_file.is_file():
                return self.media_server.register_media_file(cov_file)
        return ""

    # --- BIBLIOTECA, PLAYER STREAMING, ESPECTROGRAMA, DEDUPLICAÇÃO E DIAGNÓSTICO ---
    def get_library_tracks(self, query: str = "", sync_disk: bool = True) -> list[dict[str, Any]]:
        lib_root = self.settings.get("download_folder")
        if sync_disk:
            if lib_root:
                self.history_db.sync_filesystem_with_db(lib_root)
            else:
                self.history_db.prune_missing_entries()

        dup_flags: dict[str, dict[str, Any]] = {}
        if lib_root and Path(lib_root).is_dir():
            try:
                dup_analysis = analyze_library_duplicates_and_versions(lib_root, history_db=self.history_db)
                dup_flags = dup_analysis.get("file_flags") or {}
            except Exception:
                dup_flags = {}

        entries = self.history_db.list_recent(limit=1000)
        q = (query or "").strip().lower()
        out = []
        for e in entries:
            p = Path(e.file_path)
            if not p.is_file():
                self.history_db.remove_by_video_id(e.video_id)
                continue

            resolved_str = str(p.resolve())
            orig_val = e.origin or detect_origin(e.artist, e.title, e.album, e.genre, e.isrc)
            gen_val = normalize_primary_genre(e.genre or "", enabled=True, artist_hint=e.artist) if not e.genre else e.genre

            if q and not (
                q in e.title.lower()
                or q in e.artist.lower()
                or q in e.album.lower()
                or q in (e.isrc or "").lower()
                or q in e.media_format.lower()
                or q in orig_val.lower()
                or q in gen_val.lower()
            ):
                continue

            cover_url = self._get_track_cover_url(p)
            has_lrc = bool(e.has_lyrics) or p.with_suffix(".lrc").is_file()
            dup_info = dup_flags.get(resolved_str)

            out.append(
                {
                    "video_id": e.video_id,
                    "title": e.title,
                    "artist": e.artist,
                    "album": e.album,
                    "year": e.year or "",
                    "isrc": e.isrc,
                    "format": e.media_format.upper(),
                    "file_path": resolved_str,
                    "exists": True,
                    "has_lrc": has_lrc,
                    "has_cover": bool(e.has_cover) or bool(cover_url),
                    "cover_quality": e.cover_quality or ("ok" if cover_url else "missing"),
                    "duration_sec": int(e.duration_sec or 0),
                    "bitrate_kbps": int(e.bitrate_kbps or 0),
                    "source_origin": e.source_origin or "app",
                    "needs_review": bool(e.needs_review),
                    "distinct_version_note": e.distinct_version_note or "",
                    "duplicate_flag": dup_info,
                    "size_mb": round((e.file_size or p.stat().st_size) / (1024 * 1024), 2),
                    "downloaded_at": e.downloaded_at,
                    "cover_url": cover_url,
                    "origin": orig_val,
                    "genre": gen_val,
                }
            )
        return out

    def delete_library_track(self, file_path: str) -> dict[str, Any]:
        """Apaga o arquivo físico da biblioteca (junto com seu .lrc/.cue lateral e pastas vazias) e remove do SQLite."""
        if not file_path:
            return {"ok": False, "error": "Caminho inválido."}
        p = Path(file_path).resolve()
        lib_root = Path(self.settings["download_folder"]).resolve()

        # Segurança: só permite apagar arquivos dentro da biblioteca ou registrados no histórico
        in_db = self.history_db.get_by_file_path(p) is not None
        if not in_db and not p.is_relative_to(lib_root):
            return {"ok": False, "error": "Operação bloqueada fora da pasta da biblioteca."}

        self.history_db.remove_by_file_path(p)
        self._known_external_files.discard(str(p))

        try:
            parent_dir = p.parent
            if p.is_file():
                p.unlink()
            for sidecar_ext in (".lrc", ".cue", ".srt"):
                sc = p.with_suffix(sidecar_ext)
                if sc.is_file():
                    sc.unlink()
            if parent_dir.exists() and parent_dir.is_relative_to(lib_root):
                cleanup_empty_parent_dirs(parent_dir, lib_root)
        except PermissionError:
            return {"ok": False, "error": "O arquivo está em uso pelo player. Pause/troque de faixa e tente novamente."}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        self._last_snapshot_prune_ts = 0.0
        self.push_toast(f"Faixa '{p.stem}' excluída da biblioteca e do disco.", "info")
        return {"ok": True, "library_count": self.history_db.count_total(existing_only=True)}

    def reveal_track_in_explorer(self, file_path: str) -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.exists():
            self.history_db.remove_by_file_path(p)
            return {"ok": False, "error": "Arquivo já não existe no disco."}
        _open_in_windows_explorer(p)
        return {"ok": True}

    def prepare_track_stream(self, file_path: str) -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.is_file() or not self.media_server:
            return {"ok": False, "error": "Arquivo de áudio não encontrado."}

        stream_url = self.media_server.register_media_file(p, is_audio_stream=True)
        synced, plain = load_lyrics_for_media(p)
        cov_url = self._get_track_cover_url(p)

        return {
            "ok": True,
            "stream_url": stream_url,
            "cover_url": cov_url,
            "file_name": p.name,
            "is_video": p.suffix.lower() == ".mp4",
            "synced_lyrics": [{"time_ms": ln.time_ms, "text": ln.text} for ln in synced],
            "plain_lyrics": plain,
        }

    def inspect_file_metadata(self, file_path: str) -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.is_file():
            return {"ok": False, "error": "Arquivo não encontrado."}
        try:
            rep = read_metadata_inspector(p)
            return {"ok": True, "report": rep}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def build_spectrogram_url(self, file_path: str) -> dict[str, Any]:
        p = Path(file_path).resolve()
        ff = get_ffmpeg_path()
        if not p.is_file() or not ff or not self.media_server:
            return {"ok": False, "error": "Arquivo ou FFmpeg indisponível."}
        png = generate_audio_spectrogram(p, ffmpeg_path=ff)
        if not png or not png.is_file():
            return {"ok": False, "error": "Não foi possível renderizar o espectrograma."}
        return {"ok": True, "image_url": self.media_server.register_media_file(png), "file_name": p.name}

    def get_dashboard_insights(self, check_network: bool = False) -> dict[str, Any]:
        analytics = self.history_db.get_library_analytics(library_root=self.settings.get("download_folder"))
        diag = run_system_diagnostics(
            ffmpeg_path=get_ffmpeg_path(),
            library_dir=self.settings["download_folder"],
            db_path=self.history_db.db_path,
            check_network=check_network,
        )
        return {"analytics": analytics, "diagnostics": diag}

    def get_legacy_downloads_info(self, force: bool = False) -> dict[str, Any]:
        now_mono = time.monotonic()
        if not force and self._legacy_info_cache is not None and (now_mono - self._legacy_info_cache_ts) < 30.0:
            return dict(self._legacy_info_cache)
        legacy_dir = (Path.home() / "Downloads" / "CentralDeMusica").resolve()
        current_dir = Path(self.settings.get("download_folder") or get_default_music_library_dir()).resolve()
        if str(legacy_dir).lower() == str(current_dir).lower() or not legacy_dir.is_dir():
            res = {"has_legacy": False, "legacy_path": str(legacy_dir), "file_count": 0}
        else:
            supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
            count = sum(1 for p in legacy_dir.rglob("*") if p.is_file() and p.suffix.lower() in supported)
            res = {"has_legacy": count > 0, "legacy_path": str(legacy_dir), "file_count": count}
        self._legacy_info_cache = res
        self._legacy_info_cache_ts = now_mono
        return dict(res)

    def import_legacy_downloads(self) -> dict[str, Any]:
        info = self.get_legacy_downloads_info(force=True)
        if not info.get("has_legacy"):
            return {"ok": False, "error": "Nenhuma música encontrada na pasta antiga de Downloads."}
        legacy_dir = Path(info["legacy_path"]).resolve()
        current_dir = Path(self.settings["download_folder"]).resolve()
        current_dir.mkdir(parents=True, exist_ok=True)
        supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
        copied = 0
        for src in sorted(legacy_dir.rglob("*")):
            if not src.is_file() or src.suffix.lower() not in supported:
                continue
            try:
                rel = src.relative_to(legacy_dir)
                dest = (current_dir / rel).resolve()
                if not dest.is_relative_to(current_dir):
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest = _resolve_non_colliding_path(dest, src)
                shutil.copy2(str(src), str(dest))
                lrc_src = src.with_suffix(".lrc")
                if lrc_src.is_file() and not dest.with_suffix(".lrc").exists():
                    shutil.copy2(str(lrc_src), str(dest.with_suffix(".lrc")))
                self._known_external_files.add(str(dest.resolve()))
                copied += 1
            except Exception as exc:
                log_event("DEBUG", f"Falha ao importar arquivo legado '{src}': {exc}")
                continue
        self.history_db.sync_filesystem_with_db(current_dir)
        self._last_snapshot_prune_ts = 0.0
        self._legacy_info_cache = None
        msg = f"{copied} arquivo(s) importado(s) da pasta Downloads para {current_dir}."
        self.push_toast(msg, "success")
        return {"ok": True, "copied": copied}

    def get_track_details(self, file_path: str) -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.is_file():
            return {"ok": False, "error": "Arquivo não encontrado no disco."}
        tags = extract_existing_file_metadata(p)
        db_entry = self.history_db.get_by_file_path(p)
        cover_b64 = ""
        if tags.cover_bytes:
            try:
                thumb = crop_cover_with_anchor(tags.cover_bytes, anchor="center", target_size=320)
                cover_b64 = "data:image/jpeg;base64," + base64.b64encode(thumb).decode("ascii")
            except Exception:
                pass
        inferred_artist = tags.artist or (db_entry.artist if db_entry else "") or p.parent.name
        inferred_title = tags.title or (db_entry.title if db_entry else "") or re.sub(r"^\d{1,3}\s*[-._]\s*", "", p.stem)
        inferred_genre = tags.genre or (db_entry.genre if db_entry else "")
        inferred_origin = tags.origin or (db_entry.origin if db_entry else "") or detect_origin(
            inferred_artist, inferred_title, tags.album, inferred_genre, tags.isrc
        )
        return {
            "ok": True,
            "file_path": str(p),
            "file_name": p.name,
            "format": p.suffix.lstrip(".").upper(),
            "title": inferred_title,
            "artist": inferred_artist,
            "album_artist": tags.album_artist or normalize_artist_folder_name(inferred_artist),
            "album": tags.album or (db_entry.album if db_entry else "") or "Singles",
            "composer": tags.composer or resolve_composer_for_artist(inferred_artist, tags.album_artist or inferred_artist),
            "year": tags.year or (db_entry.year if db_entry else ""),
            "orig_year": tags.orig_year or (tags.year[:4] if tags.year else ""),
            "origin": inferred_origin,
            "genre": inferred_genre,
            "isrc": tags.isrc or (db_entry.isrc if db_entry else ""),
            "bpm": str(tags.bpm) if tags.bpm > 0 else "",
            "key": tags.initial_key or "",
            "synced_lyrics": tags.synced_lyrics_lrc or tags.unsynced_lyrics or "",
            "has_cover": tags.has_cover,
            "cover_quality": tags.cover_quality,
            "cover_dims": f"{tags.cover_width}×{tags.cover_height}" if tags.cover_width > 0 else "Ausente",
            "cover_b64": cover_b64,
            "duration_sec": tags.duration_sec,
            "bitrate_kbps": tags.bitrate_kbps,
            "source_origin": db_entry.source_origin if db_entry else "external",
            "needs_review": bool(db_entry.needs_review) if db_entry else True,
            "distinct_version_note": db_entry.distinct_version_note if db_entry else "",
        }

    def autocomplete_track_metadata(self, file_path: str, artist: str = "", title: str = "") -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.is_file():
            return {"ok": False, "error": "Arquivo não encontrado."}
        tags = extract_existing_file_metadata(p)
        q_artist = (artist or tags.artist or p.parent.name or "").strip()
        q_title = (title or tags.title or re.sub(r"^\d{1,3}\s*[-._]\s*", "", p.stem)).strip()
        cleaned = smart_clean_title(q_title, fallback_artist=q_artist)
        m = fetch_official_catalog_metadata(cleaned.artist, cleaned.title, fetch_high_res_cover=True)
        if not m:
            return {"ok": False, "error": "Nenhuma ficha exata encontrada no Deezer/iTunes/MusicBrainz."}

        norm_g = bool(self.settings.get("normalize_genres", True))
        final_artist = m.artist or cleaned.artist
        final_title = m.title or cleaned.title
        final_album_artist = normalize_artist_folder_name(m.album_artist or final_artist)
        final_genre = normalize_primary_genre(m.genre, enabled=norm_g, artist_hint=final_artist)
        final_origin = detect_origin(
            artist=final_album_artist or final_artist,
            title=final_title,
            album=m.album or tags.album,
            genre=m.genre or final_genre,
            isrc=m.isrc or tags.isrc,
            country_code=m.country,
        )
        cov_b64 = ""
        cov_dims = ""
        if m.artwork_bytes:
            try:
                cropped = crop_cover_with_anchor(m.artwork_bytes, anchor="center", target_size=800)
                self.track_editor_cover_cache[str(p)] = cropped
                cov_b64 = "data:image/jpeg;base64," + base64.b64encode(
                    crop_cover_with_anchor(cropped, anchor="center", target_size=320)
                ).decode("ascii")
                cov_dims = "800×800"
            except Exception:
                pass
        return {
            "ok": True,
            "source": m.source,
            "title": final_title,
            "artist": final_artist,
            "album_artist": final_album_artist,
            "album": m.album or tags.album or "Singles",
            "composer": m.composer or resolve_composer_for_artist(final_artist, final_album_artist),
            "year": m.release_date or tags.year or "2026",
            "orig_year": m.original_year or (m.release_date[:4] if m.release_date else ""),
            "genre": final_genre,
            "origin": final_origin,
            "isrc": m.isrc or tags.isrc,
            "bpm": str(m.bpm) if m.bpm > 0 else (str(tags.bpm) if tags.bpm > 0 else ""),
            "label": m.record_label or tags.record_label,
            "explicit": m.explicit,
            "cover_b64": cov_b64,
            "cover_dims": cov_dims,
        }

    def fetch_track_lyrics(self, file_path: str, artist: str = "", title: str = "", origin: str = "") -> dict[str, Any]:
        p = Path(file_path).resolve()
        if not p.is_file():
            return {"ok": False, "error": "Arquivo não encontrado."}
        tags = extract_existing_file_metadata(p)
        q_artist = (artist or tags.artist or p.parent.name).strip()
        q_title = (title or tags.title or p.stem).strip()
        q_origin = origin or tags.origin or detect_origin(q_artist, q_title, tags.album, tags.genre, tags.isrc)
        res = fetch_lyrics_lrclib(artist=q_artist, title=q_title, album=tags.album, duration_sec=tags.duration_sec)
        if res.is_instrumental and not res.synced_lrc and not res.plain_lyrics:
            return {"ok": True, "is_instrumental": True, "lyrics": "", "synced_lrc": "", "plain_lyrics": ""}
        if not res.synced_lrc and not res.plain_lyrics:
            return {"ok": False, "error": "Nenhuma letra encontrada no LRCLIB para esta faixa."}
        bi_plain, bi_lrc = format_bilingual_lyrics(
            plain_lyrics=res.plain_lyrics,
            synced_lrc=res.synced_lrc,
            is_international=(q_origin == "Internacional"),
        )
        return {
            "ok": True,
            "is_instrumental": False,
            "synced_lrc": bi_lrc or res.synced_lrc,
            "plain_lyrics": bi_plain or res.plain_lyrics,
            "lyrics": bi_lrc or bi_plain or res.synced_lrc or res.plain_lyrics,
        }

    def save_track_metadata(self, file_path: str, payload: dict[str, Any], reorganize: bool = False) -> dict[str, Any]:
        src = Path(file_path).resolve()
        if not src.is_file():
            return {"ok": False, "error": "Arquivo não encontrado no disco."}
        root = Path(self.settings["download_folder"]).resolve()
        if not src.is_relative_to(root):
            return {"ok": False, "error": "Acesso restrito aos arquivos dentro da pasta da biblioteca."}

        existing = extract_existing_file_metadata(src)
        prev_entry = self.history_db.get_by_file_path(src)

        title = str(payload.get("title") or existing.title or src.stem).strip()
        artist = str(payload.get("artist") or existing.artist or "Artista Desconhecido").strip()
        album_artist = str(payload.get("album_artist") or existing.album_artist or normalize_artist_folder_name(artist)).strip()
        album = str(payload.get("album") or existing.album or "Singles").strip()
        year = str(payload.get("year") or existing.year or "").strip()
        orig_year = str(payload.get("orig_year") or existing.orig_year or (year[:4] if year else "")).strip()
        norm_g = bool(self.settings.get("normalize_genres", True))
        genre = normalize_primary_genre(
            str(payload.get("genre") or existing.genre or ""),
            enabled=norm_g,
            artist_hint=album_artist or artist,
        )
        isrc = str(payload.get("isrc") if payload.get("isrc") is not None else existing.isrc).strip()
        origin = detect_origin(
            artist=album_artist or artist,
            title=title,
            album=album,
            genre=genre,
            isrc=isrc,
            explicit_origin=str(payload.get("origin") or ""),
        )
        composer = str(payload.get("composer") if payload.get("composer") is not None else existing.composer).strip()
        bpm_raw = str(payload.get("bpm") or "").strip()
        bpm_val = int(bpm_raw) if bpm_raw.isdigit() else existing.bpm
        key_val = str(payload.get("key") if payload.get("key") is not None else existing.initial_key).strip()
        is_inst = bool(payload.get("is_instrumental", False))
        is_comp = bool(payload.get("compilation", False))
        is_exp = bool(payload.get("explicit", False))

        cov_bytes = self.track_editor_cover_cache.pop(str(src), None) or existing.cover_bytes
        if cov_bytes:
            try:
                anchor: CropAnchor = self.settings.get("cover_crop_anchor", "center")
                if anchor not in ("center", "top_left", "bottom_right"):
                    anchor = "center"
                cov_bytes = crop_cover_with_anchor(cov_bytes, anchor=anchor, target_size=800)
            except Exception as exc:
                log_event("DEBUG", f"Mantendo capa original após erro no recorte 1:1: {exc}")

        lyrics_txt = str(payload.get("synced_lyrics") if payload.get("synced_lyrics") is not None else (existing.synced_lyrics_lrc or existing.unsynced_lyrics)).strip()
        synced_lrc = existing.synced_lyrics_lrc
        unsynced_lyr = existing.unsynced_lyrics
        if lyrics_txt:
            if "[00:" in lyrics_txt or re.search(r"\[\d{1,2}:\d{2}", lyrics_txt):
                synced_lrc = lyrics_txt
                unsynced_lyr = ""
            else:
                unsynced_lyr = lyrics_txt
                synced_lrc = ""

        tmpl = str(self.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self.settings.get("custom_folder_template") or "")
        ext = src.suffix.lstrip(".").lower()
        dest = src
        if reorganize:
            target_art = normalize_artist_folder_name(album_artist or artist) if tmpl in ("nacional_artista", "artista") else (album_artist or artist)
            dest = build_safe_media_path(
                base_dir=root,
                album_artist=target_art,
                year=year or orig_year or "2026",
                album=album,
                track_number=existing.track_number or 1,
                title=title,
                ext=ext,
                origin=origin,
                genre=genre,
                folder_template=tmpl,
                custom_template=ctmpl,
                is_instrumental=is_inst,
                composer=composer,
            )
            dest = _resolve_non_colliding_path(dest, src, album=album, year=year)

        old_parent = src.parent
        old_lrc = src.with_suffix(".lrc")
        if dest.resolve() != src.resolve():
            dest.parent.mkdir(parents=True, exist_ok=True)
            self.history_db.remove_by_file_path(src)
            shutil.move(str(src), str(dest))
            if old_lrc.is_file():
                try:
                    shutil.move(str(old_lrc), str(dest.with_suffix(".lrc")))
                except Exception as exc:
                    log_event("DEBUG", f"Falha ao mover letra .lrc '{old_lrc}': {exc}")

        meta = MediaMetadata(
            title=title,
            artist=artist,
            album_artist=album_artist,
            album=album,
            track_number=existing.track_number or 1,
            track_total=existing.track_total or 1,
            is_compilation=is_comp,
            composer=composer,
            record_label=existing.record_label,
            release_date=year,
            original_year=orig_year or (year[:4] if year else ""),
            origin=origin,
            genre=genre,
            isrc=isrc,
            explicit=is_exp,
            bpm=bpm_val,
            initial_key=key_val,
            cover_bytes=cov_bytes,
            unsynced_lyrics=unsynced_lyr,
            synced_lyrics_lrc=synced_lrc,
        )
        write_metadata(dest, meta, write_lrc_sidecar=False)

        if tmpl in ("nacional_artista", "artista"):
            cleanup_shared_folder_art(dest.parent)
        cleanup_empty_parent_dirs(old_parent, root)

        after_tags = extract_existing_file_metadata(dest)
        vid_key = (
            prev_entry.video_id
            if (prev_entry and prev_entry.video_id)
            else f"disk_{hashlib.sha1(str(dest.resolve()).encode('utf-8')).hexdigest()[:12]}"
        )
        self.history_db.record_download(
            video_id=vid_key,
            title=title,
            artist=artist,
            album=album,
            file_path=dest,
            media_format=ext,
            isrc=isrc,
            origin=origin,
            genre=genre,
            source_origin=prev_entry.source_origin if prev_entry else "external",
            needs_review=0,
            duration_sec=after_tags.duration_sec,
            bitrate_kbps=after_tags.bitrate_kbps,
            year=(orig_year or year)[:4],
            has_cover=1 if after_tags.has_cover else 0,
            cover_quality=after_tags.cover_quality,
            has_lyrics=1 if after_tags.has_lyrics else 0,
            distinct_version_note=prev_entry.distinct_version_note if prev_entry else "",
        )
        self._known_external_files.add(str(dest.resolve()))
        self._last_snapshot_prune_ts = 0.0
        try:
            rel_p = str(dest.resolve().relative_to(root))
        except ValueError:
            rel_p = dest.name
        self.push_toast(f"Ficha e capa 1:1 salvas em '{dest.name}'!", "success")
        return {
            "ok": True,
            "file_path": str(dest.resolve()),
            "rel_path": rel_p,
            "cover_url": self._get_track_cover_url(dest, after_tags.cover_bytes),
        }

    def batch_enrich_tracks(
        self,
        file_paths: list[str],
        fetch_metadata: bool = True,
        fetch_lyrics: bool = True,
        organize_files: bool = False,
    ) -> dict[str, Any]:
        if not file_paths:
            return {"ok": False, "error": "Selecione pelo menos uma música."}
        root = Path(self.settings["download_folder"]).resolve()
        ff = get_ffmpeg_path()
        tmpl = str(self.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self.settings.get("custom_folder_template") or "")
        norm_g = bool(self.settings.get("normalize_genres", True))

        def _w() -> None:
            done = 0
            total = len(file_paths)
            for idx, fp in enumerate(file_paths, start=1):
                p = Path(fp)
                if not p.is_file():
                    continue
                self.global_status = {
                    "text": f"Atualizando ficha e capa [{idx}/{total}]: {p.stem}",
                    "kind": "info",
                    "progress": idx / max(1, total),
                    "badge": f"CURADORIA {idx}/{total}",
                }
                if organize_files:
                    prop = build_staging_proposal_for_file(
                        p,
                        root,
                        lookup_online=fetch_metadata,
                        normalize_genres=norm_g,
                        folder_template=tmpl,
                        custom_template=ctmpl,
                    )
                    saved = apply_staging_proposal(
                        asdict(prop) | {"_cover_bytes": prop._cover_bytes},
                        library_root=root,
                        history_db=self.history_db,
                        ffmpeg_path=ff,
                        fetch_lrc=fetch_lyrics,
                        write_plex_assets=bool(self.settings.get("write_plex_assets", False)),
                        folder_template=tmpl,
                        custom_template=ctmpl,
                    )
                    if saved:
                        self._known_external_files.add(str(saved.resolve()))
                        done += 1
                else:
                    det = self.get_track_details(str(p))
                    if not det.get("ok"):
                        continue
                    payload = {
                        "title": det["title"],
                        "artist": det["artist"],
                        "album_artist": det["album_artist"],
                        "album": det["album"],
                        "composer": det["composer"],
                        "year": det["year"],
                        "orig_year": det["orig_year"],
                        "origin": det["origin"],
                        "genre": det["genre"],
                        "isrc": det["isrc"],
                        "bpm": det["bpm"],
                        "key": det["key"],
                        "synced_lyrics": det["synced_lyrics"],
                    }
                    if fetch_metadata:
                        ac = self.autocomplete_track_metadata(str(p), det["artist"], det["title"])
                        if ac.get("ok"):
                            for k in ("title", "artist", "album_artist", "album", "composer", "year", "orig_year", "origin", "genre", "isrc", "bpm"):
                                if ac.get(k):
                                    payload[k] = ac[k]
                    if fetch_lyrics and not payload.get("synced_lyrics"):
                        lyr = self.fetch_track_lyrics(str(p), payload["artist"], payload["title"], payload["origin"])
                        if lyr.get("ok") and lyr.get("lyrics"):
                            payload["synced_lyrics"] = lyr["lyrics"]
                    res = self.save_track_metadata(str(p), payload, reorganize=False)
                    if res.get("ok"):
                        done += 1

            self._last_snapshot_prune_ts = 0.0
            self.global_status = {
                "text": f"Curadoria concluída: {done} faixa(s) atualizadas.",
                "kind": "success",
                "progress": 0.0,
                "badge": "PRONTO",
            }
            self.push_toast(f"{done} música(s) atualizadas com ficha oficial, capa 1:1 e letra!", "success")

        threading.Thread(target=_w, daemon=True).start()
        return {"ok": True}

    def get_duplicates_and_versions(self) -> dict[str, Any]:
        lib_dir = self.settings["download_folder"]
        res = analyze_library_duplicates_and_versions(lib_dir, history_db=self.history_db)
        for grp in res.get("groups", []):
            for it in grp.get("items", []):
                p = Path(it["file_path"])
                it["cover_url"] = self._get_track_cover_url(p)
        return res


class StudioDesktopAPI:
    """Ponte exposta ao JavaScript (`window.pywebview.api.*`)."""

    def __init__(self, core: StudioCoreController):
        self._core = core
        self._window: Any = None

    def attach_window(self, win: Any) -> None:
        self._window = win

    def get_snapshot(self) -> dict[str, Any]:
        return self._core.get_snapshot()

    def update_settings(self, partial: dict[str, Any]) -> dict[str, Any]:
        return self._core.update_settings(partial)

    def update_editor_meta(self, partial: dict[str, Any]) -> dict[str, Any]:
        return self._core.update_editor_meta(partial)

    def analyze_input(self, raw_input: str | list[str]) -> dict[str, Any]:
        return self._core.start_analyze(raw_input)

    def analyze_multi_urls(self, url_list: list[str]) -> dict[str, Any]:
        return self._core.start_analyze(url_list)

    def import_batch_lines(self, raw_text: str) -> dict[str, Any]:
        lines = [ln for ln in (raw_text or "").splitlines() if ln.strip()]
        return self._core.start_batch_import(lines)

    def toggle_queue_selection(self, mode: str, item_id: str = "", checked: bool = True) -> dict[str, Any]:
        return self._core.toggle_queue_selection(mode, item_id, checked)

    def fetch_official_tags(self) -> dict[str, Any]:
        self._core.fetch_catalog_tags_async()
        return {"ok": True}

    def fetch_lyrics(self) -> dict[str, Any]:
        self._core.fetch_lyrics_async()
        return {"ok": True}

    def start_queue(self) -> dict[str, Any]:
        return self._core.start_queue_processing()

    def retry_queue_item(self, item_id: str) -> dict[str, Any]:
        return self._core.retry_queue_item(item_id)

    def retry_failed_items(self) -> dict[str, Any]:
        return self._core.retry_failed_items()

    def dismiss_batch_summary(self) -> dict[str, Any]:
        return self._core.dismiss_batch_summary()

    def clear_session_completed(self) -> dict[str, Any]:
        return self._core.clear_session_completed()

    def open_folder_path(self, folder_path: str) -> dict[str, Any]:
        return self._core.open_folder_path(folder_path)

    def pause_resume_queue(self) -> dict[str, Any]:
        return self._core.toggle_pause_queue()

    def cancel_queue(self) -> dict[str, Any]:
        return self._core.cancel_queue()

    def get_library(self, query: str = "", sync_disk: bool = True) -> list[dict[str, Any]]:
        return self._core.get_library_tracks(query, sync_disk=sync_disk)

    def sync_library(self) -> dict[str, Any]:
        res = self._core.history_db.sync_filesystem_with_db(self._core.settings["download_folder"])
        self._core._last_snapshot_prune_ts = 0.0
        msg = (
            f"Biblioteca sincronizada: {res['pruned']} registro(s) apagado(s) limpo(s), "
            f"{res['added']} arquivo(s) novo(s) indexado(s)."
        )
        self._core.push_toast(msg, "success")
        return {"ok": True, **res, "library_count": self._core.history_db.count_total(existing_only=True)}

    def delete_track(self, file_path: str) -> dict[str, Any]:
        return self._core.delete_library_track(file_path)

    def reveal_track(self, file_path: str) -> dict[str, Any]:
        return self._core.reveal_track_in_explorer(file_path)

    def prepare_stream(self, file_path: str) -> dict[str, Any]:
        return self._core.prepare_track_stream(file_path)

    def inspect_tags(self, file_path: str) -> dict[str, Any]:
        return self._core.inspect_file_metadata(file_path)

    def generate_spectrogram(self, file_path: str) -> dict[str, Any]:
        return self._core.build_spectrogram_url(file_path)

    def get_dashboard(self, check_network: bool = False) -> dict[str, Any]:
        return self._core.get_dashboard_insights(check_network)

    def verify_integrity(self) -> dict[str, Any]:
        res = self._core.history_db.verify_library_integrity(clean_missing=True)
        self._core.push_toast(
            f"Auditoria SHA-256: {res['intact']} íntegro(s), {res['cleaned_missing']} ausente(s) removido(s) do catálogo.",
            "success" if not res["corrupted"] else "warning",
        )
        return res

    def scan_duplicates(self, delete_now: bool = False) -> dict[str, Any]:
        # Política de segurança musical: nunca apaga duplicatas/regravações automaticamente.
        # Retorna sempre a análise detalhada com nuances para decisão manual do usuário.
        return self.get_duplicates_and_versions()

    def get_duplicates_and_versions(self) -> dict[str, Any]:
        return self._core.get_duplicates_and_versions()

    def get_legacy_downloads_info(self) -> dict[str, Any]:
        return self._core.get_legacy_downloads_info()

    def import_legacy_downloads(self) -> dict[str, Any]:
        return self._core.import_legacy_downloads()

    def get_track_details(self, file_path: str) -> dict[str, Any]:
        return self._core.get_track_details(file_path)

    def autocomplete_track_metadata(self, file_path: str, artist: str = "", title: str = "") -> dict[str, Any]:
        return self._core.autocomplete_track_metadata(file_path, artist=artist, title=title)

    def fetch_track_lyrics(self, file_path: str, artist: str = "", title: str = "", origin: str = "") -> dict[str, Any]:
        return self._core.fetch_track_lyrics(file_path, artist=artist, title=title, origin=origin)

    def pick_track_cover(self, file_path: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Imagens (*.jpg;*.jpeg;*.png;*.webp)",),
        )
        if res and len(res) > 0:
            raw = Path(res[0]).read_bytes()
            cropped = crop_cover_with_anchor(raw, anchor="center", target_size=800)
            p_res = str(Path(file_path).resolve())
            self._core.track_editor_cover_cache[p_res] = cropped
            thumb = crop_cover_with_anchor(cropped, anchor="center", target_size=320)
            b64 = "data:image/jpeg;base64," + base64.b64encode(thumb).decode("ascii")
            self._core.push_toast("Nova capa 1:1 carregada! Clique em Salvar Alterações para gravar no arquivo.", "success")
            return {"ok": True, "cover_b64": b64, "cover_dims": "800×800"}
        return {"ok": False}

    def save_track_metadata(self, file_path: str, payload: dict[str, Any], reorganize: bool = False) -> dict[str, Any]:
        return self._core.save_track_metadata(file_path, payload, reorganize=reorganize)

    def batch_enrich_tracks(
        self,
        file_paths: list[str],
        fetch_metadata: bool = True,
        fetch_lyrics: bool = True,
        organize_files: bool = False,
    ) -> dict[str, Any]:
        return self._core.batch_enrich_tracks(
            file_paths,
            fetch_metadata=fetch_metadata,
            fetch_lyrics=fetch_lyrics,
            organize_files=organize_files,
        )

    def mark_track_reviewed(self, file_path: str) -> dict[str, Any]:
        self._core.history_db.mark_reviewed(file_path)
        return {"ok": True}

    def mark_version_distinct(self, file_path: str, note: str = "Versão / Regravação distinta confirmada") -> dict[str, Any]:
        self._core.history_db.set_distinct_version_note(file_path, note)
        self._core.push_toast("Faixa marcada como versão distinta / regravação!", "success")
        return {"ok": True}

    def autocomplete_staging_item(self, file_path: str, artist: str = "", title: str = "") -> dict[str, Any]:
        res = self._core.autocomplete_track_metadata(file_path, artist=artist, title=title)
        if res.get("ok"):
            p_res = str(Path(file_path).resolve())
            prop_id = f"stg_{hashlib.sha1(p_res.encode('utf-8')).hexdigest()[:10]}"
            cached_cov = self._core.track_editor_cover_cache.get(p_res)
            if cached_cov:
                self._core.staging_cache[prop_id] = cached_cov
        return res

    def fetch_staging_lyrics(self, file_path: str, artist: str = "", title: str = "", origin: str = "") -> dict[str, Any]:
        return self._core.fetch_track_lyrics(file_path, artist=artist, title=title, origin=origin)

    def export_catalog(self) -> dict[str, Any]:
        out_dir = self._core.settings["download_folder"] or str(get_default_music_library_dir())
        paths = self._core.history_db.export_catalog(out_dir)
        self._core.push_toast("Catálogo exportado em HTML, CSV e JSON!", "success")
        if os.name == "nt":
            os.startfile(str(paths["html"]))
        return {"ok": True, "html": str(paths["html"])}

    def open_library_folder(self) -> dict[str, Any]:
        folder = self._core.settings["download_folder"]
        os.makedirs(folder, exist_ok=True)
        if os.name == "nt":
            os.startfile(folder)
        return {"ok": True}

    # --- DIÁLOGOS NATIVOS DO SISTEMA OPERACIONAL ---
    def pick_download_folder(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=self._core.settings["download_folder"])
        if res and len(res) > 0:
            chosen = str(res[0])
            self._core.update_settings({"download_folder": chosen})
            self._core.push_toast(f"Pasta atualizada: {chosen}", "success")
            return {"ok": True, "folder": chosen}
        return {"ok": False}

    def pick_custom_cover(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Imagens (*.jpg;*.jpeg;*.png;*.webp)",),
        )
        if res and len(res) > 0:
            raw = Path(res[0]).read_bytes()
            self._core.user_picked_cover_bytes = raw
            self._core.custom_cover_bytes = raw
            self._core.preview_cover_b64 = self._core._encode_cover_preview(raw)
            self._core.push_toast("Capa 1:1 personalizada aplicada!", "success")
            return {"ok": True, "cover_b64": self._core.preview_cover_b64}
        return {"ok": False}

    def pick_and_organize_cd_folder(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if not res or len(res) == 0:
            return {"ok": False}

        src_folder = str(res[0])
        dst_root = self._core.settings["download_folder"]
        self._core.push_toast(f"Organizando e aplicando tags em '{Path(src_folder).name}'...", "info")

        def _w() -> None:
            tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
            ctmpl = str(self._core.settings.get("custom_folder_template") or "")
            norm_g = bool(self._core.settings.get("normalize_genres", True))
            organized = organize_and_retag_local_folder(
                source_folder=src_folder,
                target_library_root=dst_root,
                ffmpeg_path=get_ffmpeg_path(),
                use_online_catalog=True,
                fetch_lrc=bool(self._core.settings["auto_lyrics_lrclib"]),
                write_plex_assets=bool(self._core.settings.get("write_plex_assets", False)),
                folder_template=tmpl,
                custom_template=ctmpl,
                normalize_genres=norm_g,
            )
            for p_file in organized:
                self._core._known_external_files.add(str(p_file.resolve()))
                tags = extract_existing_file_metadata(p_file)
                self._core.history_db.record_download(
                    video_id=f"local_cd_{hashlib.sha1(str(p_file.resolve()).encode('utf-8')).hexdigest()[:12]}",
                    title=tags.title or re.sub(r"^\d{1,3}\s*-\s*", "", p_file.stem),
                    artist=tags.artist or p_file.parent.parent.name,
                    album=tags.album or re.sub(r"^\(\d{4}\)\s*", "", p_file.parent.name),
                    file_path=p_file,
                    media_format=p_file.suffix.lstrip("."),
                    isrc=tags.isrc,
                    origin=tags.origin,
                    genre=tags.genre,
                )
            self._core.push_toast(f"{len(organized)} faixa(s) do CD/pasta catalogadas com sucesso!", "success")

        threading.Thread(target=_w, daemon=True).start()
        return {"ok": True}

    def pick_batch_list_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Listas de Músicas (*.txt;*.csv;*.m3u;*.m3u8)",),
        )
        if res and len(res) > 0:
            txt = Path(res[0]).read_text(encoding="utf-8", errors="replace")
            return {"ok": True, "content": txt, "name": Path(res[0]).name}
        return {"ok": False}

    def pick_cookies_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Cookies Netscape (*.txt)",),
        )
        if res and len(res) > 0:
            c_path = str(res[0])
            self._core.update_settings({"cookies_file": c_path})
            self._core.push_toast("Arquivo cookies.txt configurado!", "success")
            return {"ok": True, "path": c_path}
        return {"ok": False}

    # --- API DA NOVA ABA: GESTÃO DA BIBLIOTECA & MONTADOR DE ÁLBUNS ---
    def open_inbox_folder(self) -> dict[str, Any]:
        inbox = ensure_inbox_folder(self._core.settings["download_folder"])
        if os.name == "nt":
            os.startfile(str(inbox))
        return {"ok": True, "inbox": str(inbox)}

    def scan_staging_inbox(self, lookup_online: bool = True) -> dict[str, Any]:
        root = self._core.settings["download_folder"]
        proposals = scan_unorganized_files(
            library_root=root,
            lookup_online=lookup_online,
            normalize_genres=bool(self._core.settings.get("normalize_genres", True)),
            folder_template=str(self._core.settings.get("folder_template") or "nacional_artista"),
            custom_template=str(self._core.settings.get("custom_folder_template") or ""),
            history_db=self._core.history_db,
            include_external_review=True,
        )
        self._core.staging_cache.clear()
        out = []
        for pr in proposals:
            if pr._cover_bytes:
                self._core.staging_cache[pr.proposal_id] = pr._cover_bytes
            d = asdict(pr)
            d.pop("_cover_bytes", None)
            out.append(d)
        return {"ok": True, "proposals": out, "inbox_dir": str(Path(root) / INBOX_FOLDER_NAME)}

    def apply_staging_batch(self, proposals: list[dict[str, Any]]) -> dict[str, Any]:
        if not proposals:
            return {"ok": False, "error": "Nenhum item para organizar."}

        root = self._core.settings["download_folder"]
        ff = get_ffmpeg_path()
        tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self._core.settings.get("custom_folder_template") or "")
        norm_g = bool(self._core.settings.get("normalize_genres", True))

        def _w() -> None:
            done = 0
            for item in proposals:
                pid = str(item.get("proposal_id") or "")
                cov = self._core.staging_cache.get(pid)
                item["genre"] = normalize_primary_genre(
                    str(item.get("genre") or ""),
                    enabled=norm_g,
                    artist_hint=str(item.get("album_artist") or item.get("artist") or ""),
                )
                saved = apply_staging_proposal(
                    item,
                    library_root=root,
                    history_db=self._core.history_db,
                    ffmpeg_path=ff,
                    fetch_lrc=bool(self._core.settings.get("auto_lyrics_lrclib", True)),
                    write_plex_assets=bool(self._core.settings.get("write_plex_assets", False)),
                    folder_template=tmpl,
                    custom_template=ctmpl,
                    override_cover_bytes=cov,
                )
                if saved:
                    self._core._known_external_files.add(str(saved.resolve()))
                    done += 1
            self._core.push_toast(
                f"{done} música(s) preenchidas e organizadas em Nacional/Internacional -> Artista.",
                "success",
            )

        self._core.push_toast(f"Organizando {len(proposals)} música(s) na estrutura padronizada...", "info")
        threading.Thread(target=_w, daemon=True).start()
        return {"ok": True}

    def get_curation_issues(self) -> dict[str, Any]:
        root = self._core.settings["download_folder"]
        tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
        return audit_library_curation_issues(library_root=root, folder_template=tmpl)

    def fix_curation_batch(self, file_paths: list[str]) -> dict[str, Any]:
        if not file_paths:
            return {"ok": False, "error": "Selecione pelo menos um arquivo."}
        root = Path(self._core.settings["download_folder"]).resolve()
        ff = get_ffmpeg_path()
        tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self._core.settings.get("custom_folder_template") or "")
        norm_g = bool(self._core.settings.get("normalize_genres", True))

        def _w() -> None:
            fixed = 0
            for fp in file_paths:
                p = Path(fp)
                if not p.is_file():
                    continue
                prop = build_staging_proposal_for_file(
                    p,
                    root,
                    lookup_online=True,
                    normalize_genres=norm_g,
                    folder_template=tmpl,
                    custom_template=ctmpl,
                )
                res = apply_staging_proposal(
                    asdict(prop) | {"_cover_bytes": prop._cover_bytes},
                    library_root=root,
                    history_db=self._core.history_db,
                    ffmpeg_path=ff,
                    fetch_lrc=bool(self._core.settings.get("auto_lyrics_lrclib", True)),
                    write_plex_assets=bool(self._core.settings.get("write_plex_assets", False)),
                    folder_template=tmpl,
                    custom_template=ctmpl,
                )
                if res:
                    self._core._known_external_files.add(str(res.resolve()))
                    fixed += 1
            self._core.push_toast(f"{fixed} faixa(s) corrigidas na internet e reorganizadas.", "success")

        self._core.push_toast(f"Buscando metadados, capas e letras para {len(file_paths)} faixa(s)...", "info")
        threading.Thread(target=_w, daemon=True).start()
        return {"ok": True}

    def reorganize_library_structure(self, lookup_online: bool = False) -> dict[str, Any]:
        root = self._core.settings["download_folder"]
        tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self._core.settings.get("custom_folder_template") or "")
        norm_g = bool(self._core.settings.get("normalize_genres", True))

        def _w() -> None:
            moved = reorganize_entire_library(
                library_root=root,
                history_db=self._core.history_db,
                normalize_genres=norm_g,
                folder_template=tmpl,
                custom_template=ctmpl,
                lookup_missing_online=lookup_online,
            )
            self._core.push_toast(
                f"Biblioteca reorganizada: {moved} arquivo(s) estruturados no padrão ativo.",
                "success",
            )

        self._core.push_toast("Reorganizando pastas da biblioteca...", "info")
        threading.Thread(target=_w, daemon=True).start()
        return {"ok": True}

    def pick_album_builder_cover(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False}
        import webview

        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Imagens (*.jpg;*.jpeg;*.png;*.webp)",),
        )
        if res and len(res) > 0:
            raw = Path(res[0]).read_bytes()
            cropped = crop_cover_with_anchor(raw, anchor="center", target_size=800)
            self._core.album_builder_cover_bytes = cropped
            b64 = "data:image/jpeg;base64," + base64.b64encode(cropped).decode("ascii")
            self._core.push_toast("Nova capa 1:1 carregada para o álbum personalizado!", "success")
            return {"ok": True, "cover_b64": b64}
        return {"ok": False}

    def create_custom_album(self, payload: dict[str, Any]) -> dict[str, Any]:
        tracks_spec = payload.get("tracks") or []
        if not tracks_spec:
            return {"ok": False, "error": "Adicione pelo menos uma música para montar o álbum."}

        album_name = str(payload.get("album_name") or "").strip()
        if not album_name:
            return {"ok": False, "error": "Informe o nome do álbum que deseja montar."}

        album_artist = str(payload.get("album_artist") or "Artista").strip()
        origin = str(payload.get("origin") or "Nacional").strip()
        genre = str(payload.get("genre") or "Rock").strip()
        year = str(payload.get("year") or "2026").strip()
        is_comp = bool(payload.get("is_compilation", False))
        use_picked_cover = bool(payload.get("use_picked_cover", False))

        cover_bytes = self._core.album_builder_cover_bytes if use_picked_cover else None
        root = self._core.settings["download_folder"]
        tmpl = str(self._core.settings.get("folder_template") or "nacional_artista")
        ctmpl = str(self._core.settings.get("custom_folder_template") or "")
        norm_g = bool(self._core.settings.get("normalize_genres", True))

        saved_paths = build_custom_unified_album(
            library_root=root,
            history_db=self._core.history_db,
            tracks_spec=tracks_spec,
            album_name=album_name,
            album_artist=album_artist,
            origin=origin,
            genre=genre,
            year=year,
            is_compilation=is_comp,
            custom_cover_bytes=cover_bytes,
            normalize_genres=norm_g,
            folder_template=tmpl,
            custom_template=ctmpl,
            export_m3u=bool(self._core.settings.get("export_m3u8", True)),
        )
        for sp in saved_paths:
            self._core._known_external_files.add(str(sp.resolve()))

        self._core.album_builder_cover_bytes = None
        msg = f"Álbum '{album_name}' montado com {len(saved_paths)} faixa(s) em {origin}/{album_artist}."
        self._core.push_toast(msg, "success")
        return {"ok": True, "count": len(saved_paths), "album_dir": str(saved_paths[0].parent) if saved_paths else ""}
