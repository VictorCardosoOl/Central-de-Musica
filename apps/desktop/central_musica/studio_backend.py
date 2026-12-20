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
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
import unicodedata

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

import yt_dlp

from central_musica.desktop_api import StudioDesktopAPI
from central_musica.playlist_exporter import (
    detect_itunes_auto_add_dir,
    save_playlist_file,
)
from central_musica.runtime_utils import (
    QueueCancelledError,
    get_ffmpeg_path,
    get_resource_base_dir,
    open_in_windows_explorer as _open_in_windows_explorer,
)
from central_musica.studio_curation import LibraryCurationMixin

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
from diagnostics import APP_VERSION, export_diagnostic_bundle, log_event, run_system_diagnostics
from enrichment import (
    detect_instrumental_track,
    fetch_artist_photo_bytes,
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
    _is_non_music_noise_entry,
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


def format_short_error_reason(err_msg: str) -> str:
    """Converte erros técnicos longos do yt-dlp/FFmpeg em mensagens curtas e legíveis na fila."""
    raw = (err_msg or "").strip()
    low = raw.lower()
    if "cancelado" in low:
        return "Cancelado pelo usuário."
    if "private" in low or "privado" in low:
        return "Vídeo privado ou restrito ao dono."
    if "deleted" in low or "removido" in low or "not available" in low or "unavailable" in low:
        return "Vídeo removido ou indisponível no YouTube."
    if "age" in low or "sign in" in low or "login" in low or "cookies" in low:
        return "Exige login ou verificação de idade (use cookies.txt em Ajustes)."
    if "copyright" in low or "direitos autorais" in low or "blocked" in low:
        return "Bloqueado por direitos autorais ou região."
    if "429" in low or "rate" in low or "too many requests" in low:
        return "Limite temporário do YouTube (tente novamente em instantes)."
    if "timeout" in low or "timed out" in low or "connection" in low or "network" in low or "ssl" in low:
        return "Oscilação de rede ou tempo esgotado."
    if "ffmpeg" in low:
        return "Falha ao converter áudio com o FFmpeg."
    cleaned = re.sub(r"^ERROR:\s*(?:\[[^\]]+\]\s*[^:]+:\s*)?", "", raw, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:96] + "…") if len(cleaned) > 96 else (cleaned or "Não foi possível baixar esta faixa.")

def _normalize_compare_key(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower().strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def _albums_roughly_match(a: str, b: str) -> bool:
    na = _normalize_compare_key(a)
    nb = _normalize_compare_key(b)
    if not na or not nb:
        return False
    return na == nb or na in nb or nb in na


def _upgrade_ytm_thumbnail_url(url: str) -> str:
    u = str(url or "").strip()
    if not u:
        return ""
    if "googleusercontent.com" in u or "ggpht.com" in u:
        u = re.sub(r"=w\d+-h\d+[^?#]*", "=w1000-h1000-l90-rj", u)
        u = re.sub(r"=s\d+[^?#]*", "=s1000-l90-rj", u)
    return u


class StudioCoreController(LibraryCurationMixin):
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
        self._batch_artist_origin: dict[str, str] = {}
        self._batch_album_covers: dict[tuple[str, str], bytes] = {}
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
        if self.current_collection and getattr(self.current_collection, "group_by_album", False):
            tmpl = "nacional_artista_album"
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
                        "error_raw": rt.get("error_raw", ""),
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
                "is_mix": bool(getattr(collection, "is_mix", False)),
                "mix_notice": str(getattr(collection, "mix_notice", "") or ""),
                "group_by_album": bool(getattr(collection, "group_by_album", False)),
                "items": items_out,
            }

        now_mono = time.monotonic()
        if (now_mono - self._last_snapshot_prune_ts) >= 4.0 and not self.is_processing:
            self._last_snapshot_prune_ts = now_mono
            self.prune_missing_files_from_runtime()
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
                cookies_p = str(self.settings.get("cookies_file") or "")
                col = self.extractor.detect_multiple_urls(clean, progress_callback=_prog, cookies_file=cookies_p)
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
            cookies_p = str(self.settings.get("cookies_file") or "")
            col = self.extractor.detect_url(raw_input, allow_search_query=True, cookies_file=cookies_p)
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
        self.session_completed.clear()
        self.last_batch_summary = None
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
        with self._lock:
            self._batch_artist_origin = {}
            self._batch_album_covers = {}
            for it in items:
                a_name = str((it.raw_info or {}).get("ytmusic_artist") or it.uploader or "").strip()
                a_key = _normalize_compare_key(normalize_artist_folder_name(a_name))
                if not a_key:
                    continue
                if detect_origin(artist=a_name, title=it.title, album=it.album_name) == "Nacional":
                    self._batch_artist_origin[a_key] = "Nacional"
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
                    is_cancel = "Cancelado" in err_msg
                    short_reason = "Cancelado pelo usuário." if is_cancel else format_short_error_reason(err_msg)
                    self.queue_runtime[item.item_id] = {
                        "progress": 0.0,
                        "status_text": "Cancelado" if is_cancel else "Falha",
                        "state": "error",
                        "error_detail": short_reason,
                        "error_raw": err_msg[:240],
                    }
                    self.history_db.update_queue_item_status(item.item_id, "failed")
                    if not is_cancel:
                        self.push_toast(f"Falha em '{item.title}': {short_reason}", "error")
                    log_event("WARNING", f"Item não processado ({item.title}): {err_msg}")

                self.global_status["progress"] = done_tasks / max(1, total)

        if not self._cancel_requested and m3u_entries and self.current_collection:
            try:
                pl_name = self.current_collection.header_title or self.editor_meta.get("album") or "Playlist"
                src_url = getattr(getattr(self.current_collection, "url_analysis", None), "normalized_url", "")
                self._record_saved_playlist(
                    name=pl_name,
                    file_paths=[str(e.file_path) for e in m3u_entries],
                    source_url=src_url,
                )
            except Exception:
                pass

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
        force_album = bool(
            (item.raw_info or {}).get("force_album_folder")
            or (self.current_collection and getattr(self.current_collection, "group_by_album", False))
        )
        ytm_album = str((item.raw_info or {}).get("ytmusic_album") or "").strip()
        if force_album:
            tmpl = "nacional_artista_album"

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
        album_hint = ytm_album or (ui_album if ui_album not in ("", "Singles") else "")
        if mode == "musica" or self.settings["auto_catalog_tags"]:
            cat_match = fetch_official_catalog_metadata(
                ui_artist,
                ui_title,
                fetch_high_res_cover=True,
                album_hint=album_hint,
            )
        cat_album_matches = bool(
            cat_match
            and cat_match.album
            and (
                not (force_album or ytm_album)
                or _albums_roughly_match(cat_match.album, ytm_album or ui_album)
            )
        )
        if cat_match:
            ui_title = cat_match.title or ui_title
            ui_artist = cat_match.artist or ui_artist
            if not self.editor_meta["compilation"]:
                ui_album_artist = normalize_artist_folder_name(cat_match.album_artist or cat_match.artist or ui_artist)
            # Sempre prioriza o álbum oficial de estúdio retornado pelo catálogo (ex: 'Humbug')
            # a menos que venha agrupado por álbum do YouTube Music ou nome customizado do usuário
            if cat_match.album and not force_album and (
                ui_album in ("", "Singles", item.album_name)
                or (self.current_collection and ui_album == self.current_collection.header_title)
            ):
                ui_album = cat_match.album
            if force_album and ytm_album:
                ui_album = ytm_album
            if cat_match.release_date and (not (force_album or ytm_album) or cat_album_matches):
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
        batch_artist_key = _normalize_compare_key(ui_album_artist or ui_artist)
        if batch_artist_key and not (use_single_editor and self.editor_meta.get("origin", "")):
            with self._lock:
                locked = self._batch_artist_origin.get(batch_artist_key)
                if resolved_origin == "Nacional":
                    self._batch_artist_origin[batch_artist_key] = "Nacional"
                elif locked == "Nacional":
                    resolved_origin = "Nacional"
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

        base_postprocessors: list[dict[str, Any]] = []
        sb_postprocessors: list[dict[str, Any]] = []
        skip_sponsorblock = bool(force_album or ytm_album)
        if self.settings["sponsorblock"] and ffmpeg_path and not skip_sponsorblock:
            sb_postprocessors = [
                {"key": "SponsorBlock", "categories": ["music_offtopic", "sponsor", "intro", "outro"], "when": "after_filter"},
                {"key": "ModifyChapters", "remove_sponsor_segments": ["music_offtopic", "sponsor", "intro", "outro"]},
            ]

        default_video_fmt = "best"
        if mode == "musica":
            if ffmpeg_path:
                if target_ext == "flac":
                    base_postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "flac"})
                elif target_ext == "m4a":
                    base_postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "256"})
                elif target_ext == "opus":
                    base_postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "opus", "preferredquality": "160"})
                else:
                    br = "320" if "320" in quality else "192"
                    base_postprocessors.append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": br})
        else:
            h_f = ""
            if "1080p" in quality and "4K" not in quality:
                h_f = "[height<=1080]"
            elif "720p" in quality:
                h_f = "[height<=720]"
            elif "480p" in quality:
                h_f = "[height<=480]"
            if ffmpeg_path:
                default_video_fmt = f"bestvideo{h_f}[ext=mp4]+bestaudio[ext=m4a]/bestvideo{h_f}+bestaudio/best{h_f}[ext=mp4]/best"
                ydl_opts["merge_output_format"] = "mp4"
            else:
                default_video_fmt = f"best{h_f}[ext=mp4]/best"
            if self.settings["download_subtitles"]:
                ydl_opts.update({"writesubtitles": True, "writeautomaticsub": True, "subtitleslangs": ["pt.*", "en.*"], "subtitlesformat": "srt/best"})

        # Pipeline resiliente em 4 estágios (evita abortar em erros 403 / formato / PO token / vídeo indisponível)
        download_profiles: list[dict[str, Any]]
        if mode == "musica":
            download_profiles = [
                {
                    "label": "android_vr/web_safari",
                    "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
                    "extractor_args": {"youtube": {"player_client": ["android_vr", "web_safari", "web"]}},
                    "use_sb": bool(sb_postprocessors),
                },
                {
                    "label": "tv/ios/mweb",
                    "format": "bestaudio/best",
                    "extractor_args": {"youtube": {"player_client": ["tv", "ios", "mweb"]}},
                    "use_sb": False,
                },
                {
                    "label": "auto",
                    "format": "bestaudio/best/ba*/b",
                    "extractor_args": None,
                    "use_sb": False,
                },
            ]
        else:
            download_profiles = [
                {"label": "primary", "format": default_video_fmt, "extractor_args": {"youtube": {"player_client": ["android_vr", "web_safari", "web"]}}, "use_sb": bool(sb_postprocessors)},
                {"label": "fallback", "format": "best[ext=mp4]/best", "extractor_args": None, "use_sb": False},
            ]

        info: dict[str, Any] | None = None
        last_err = ""
        download_target_url = (
            f"https://www.youtube.com/watch?v={item.item_id}"
            if item.item_id and re.match(r"^[A-Za-z0-9_-]{11}$", item.item_id)
            else item.url
        )

        for attempt_idx, prof in enumerate(download_profiles, start=1):
            if self._cancel_requested:
                self._cleanup_partials(final_path)
                return False, [], None, "Cancelado pelo usuário"
            self._cleanup_partials(final_path)
            attempt_opts = dict(ydl_opts)
            attempt_opts["format"] = prof["format"]
            if prof.get("extractor_args"):
                attempt_opts["extractor_args"] = prof["extractor_args"]
            else:
                attempt_opts.pop("extractor_args", None)
            if prof.get("use_sb") and sb_postprocessors:
                attempt_opts["sponsorblock_remove"] = ["music_offtopic", "sponsor", "intro", "outro"]
                attempt_opts["postprocessors"] = sb_postprocessors + base_postprocessors
            else:
                attempt_opts.pop("sponsorblock_remove", None)
                if base_postprocessors:
                    attempt_opts["postprocessors"] = list(base_postprocessors)
                else:
                    attempt_opts.pop("postprocessors", None)
            try:
                if attempt_idx > 1:
                    backoff = self.rate_limiter.compute_backoff(attempt_idx - 1) + random.uniform(0.35, 1.0)
                    time.sleep(min(backoff, 8.0))
                with yt_dlp.YoutubeDL(attempt_opts) as ydl:
                    info = ydl.extract_info(download_target_url, download=True)
                if info:
                    break
            except QueueCancelledError:
                self._cleanup_partials(final_path)
                return False, [], None, "Cancelado pelo usuário"
            except Exception as exc:
                last_err = str(exc)
                if self._cancel_requested or "Cancelado" in last_err:
                    self._cleanup_partials(final_path)
                    return False, [], None, "Cancelado pelo usuário"
                log_event("WARNING", f"Perfil yt-dlp '{prof['label']}' falhou ({item.title}): {last_err[:160]}")

        # Estágio 4: Fallback de busca oficial por áudio alternativo quando os 3 perfis diretos falham
        if not info and mode == "musica" and not self._cancel_requested and ui_title:
            search_q = f"ytsearch3:{ui_artist} {ui_title} audio".strip()
            search_opts: dict[str, Any] = {
                "quiet": True,
                "no_warnings": True,
                "extract_flat": True,
                **build_yt_runtime_opts(),
            }
            if cookies_p and Path(cookies_p).is_file():
                search_opts["cookiefile"] = cookies_p
            if ydl_opts.get("proxy"):
                search_opts["proxy"] = ydl_opts["proxy"]
            try:
                with yt_dlp.YoutubeDL(search_opts) as s_ydl:
                    s_res = s_ydl.extract_info(search_q, download=False)
                expected_dur = int(item.duration_seconds or 0)
                alt_url = ""
                for cand in (s_res or {}).get("entries") or []:
                    if not cand:
                        continue
                    c_id = str(cand.get("id") or "")
                    if not c_id or c_id == item.item_id:
                        continue
                    if _is_non_music_noise_entry(str(cand.get("title") or "")):
                        continue
                    c_dur = int(cand.get("duration") or 0)
                    if expected_dur > 0 and c_dur > 0 and abs(c_dur - expected_dur) > 45:
                        continue
                    alt_url = f"https://www.youtube.com/watch?v={c_id}"
                    break
                if alt_url:
                    self._cleanup_partials(final_path)
                    fb_opts = dict(ydl_opts)
                    fb_opts["format"] = "bestaudio/best"
                    fb_opts["extractor_args"] = {"youtube": {"player_client": ["tv", "ios", "mweb"]}}
                    fb_opts.pop("sponsorblock_remove", None)
                    if base_postprocessors:
                        fb_opts["postprocessors"] = list(base_postprocessors)
                    with yt_dlp.YoutubeDL(fb_opts) as fb_ydl:
                        info = fb_ydl.extract_info(alt_url, download=True)
                    if info:
                        log_event("INFO", f"Fallback de busca resgatou '{ui_artist} - {ui_title}' via {alt_url}")
            except QueueCancelledError:
                self._cleanup_partials(final_path)
                return False, [], None, "Cancelado pelo usuário"
            except Exception as fb_exc:
                log_event("WARNING", f"Fallback de busca falhou ({item.title}): {str(fb_exc)[:160]}")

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

        # Prioridade de capa exata (trava de álbum impede capa de outro álbum como o debut de 2016 em 'claraboia' 2025):
        album_cover_key = (_normalize_compare_key(ui_album_artist or ui_artist), _normalize_compare_key(ui_album))
        ytm_album_cov_url = _upgrade_ytm_thumbnail_url(str((item.raw_info or {}).get("ytmusic_album_cover_url") or ""))
        with self._lock:
            cached_album_cov = self._batch_album_covers.get(album_cover_key) if (album_cover_key[0] and album_cover_key[1]) else None

        if force_album or ytm_album:
            raw_cov = (
                (self.user_picked_cover_bytes if use_single_editor else None)
                or (cat_match.artwork_bytes if (cat_match and cat_match.artwork_bytes and cat_album_matches) else None)
                or cached_album_cov
                or (fetch_thumbnail_bytes(ytm_album_cov_url) if ytm_album_cov_url else None)
                or (fetch_thumbnail_bytes(_upgrade_ytm_thumbnail_url(item.thumbnail_url)) if item.thumbnail_url else None)
                or (cat_match.artwork_bytes if (cat_match and cat_match.artwork_bytes) else None)
                or fetch_thumbnail_bytes(_upgrade_ytm_thumbnail_url(str(info.get("thumbnail") or "")))
            )
        else:
            raw_cov = (
                (self.user_picked_cover_bytes if use_single_editor else None)
                or cached_album_cov
                or (cat_match.artwork_bytes if cat_match and cat_match.artwork_bytes else None)
                or (self.custom_cover_bytes if use_single_editor else None)
                or (
                    self.current_collection.thumbnail_bytes
                    if (use_single_editor and self.current_collection and self.current_collection.thumbnail_bytes)
                    else fetch_thumbnail_bytes(_upgrade_ytm_thumbnail_url(str(info.get("thumbnail") or item.thumbnail_url)))
                )
            )
        if raw_cov and album_cover_key[0] and album_cover_key[1] and album_cover_key[1] not in ("singles", "single"):
            with self._lock:
                self._batch_album_covers.setdefault(album_cover_key, raw_cov)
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

        if tmpl in ("nacional_artista", "artista") or not self.settings.get("write_plex_assets"):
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

    # --- SINCRONIZAÇÃO DE EXCLUSÃO EM DISCO COM FILA / CONCLUÍDOS ---
    def _remove_file_from_runtime(self, file_path: Path | str) -> None:
        try:
            target = str(Path(file_path).resolve()).lower()
        except Exception:
            target = str(file_path or "").lower()
        if not target:
            return
        with self._lock:
            self.session_completed = [
                c
                for c in self.session_completed
                if str(c.get("file_path") or "").strip() and str(Path(c["file_path"]).resolve()).lower() != target
            ]
            if self.current_collection and self.current_collection.items:
                removed_ids: set[str] = set()
                kept: list[DetectedMediaItem] = []
                for it in self.current_collection.items:
                    rt = self.queue_runtime.get(it.item_id) or {}
                    sp = str(rt.get("saved_path") or "").strip()
                    if rt.get("state") == "done" and sp:
                        try:
                            is_match = str(Path(sp).resolve()).lower() == target
                        except Exception:
                            is_match = sp.lower() == target
                        if is_match:
                            removed_ids.add(it.item_id)
                            continue
                    kept.append(it)
                for rid in removed_ids:
                    self.queue_runtime.pop(rid, None)
                self.current_collection.items = kept
                if not kept:
                    self.current_collection = None
                    self.last_batch_summary = None

    def prune_missing_files_from_runtime(self) -> int:
        removed_count = 0
        with self._lock:
            new_completed = []
            for c in self.session_completed:
                fp = str(c.get("file_path") or "").strip()
                if fp and Path(fp).is_file():
                    new_completed.append(c)
                else:
                    removed_count += 1
            self.session_completed = new_completed

            if self.current_collection and self.current_collection.items:
                kept: list[DetectedMediaItem] = []
                removed_ids: set[str] = set()
                for it in self.current_collection.items:
                    rt = self.queue_runtime.get(it.item_id) or {}
                    sp = str(rt.get("saved_path") or "").strip()
                    if rt.get("state") == "done" and sp and not Path(sp).is_file():
                        removed_ids.add(it.item_id)
                        removed_count += 1
                        continue
                    kept.append(it)
                for rid in removed_ids:
                    self.queue_runtime.pop(rid, None)
                self.current_collection.items = kept
                if not kept:
                    self.current_collection = None
                    self.last_batch_summary = None

        if removed_count > 0:
            try:
                self.history_db.prune_missing_entries()
            except Exception:
                pass
        return removed_count

    # --- CACHE DE FOTOS DE ARTISTAS (GALERIA BIBLIOTECA -> ARTISTAS) ---
    def get_artist_photos(self, artist_names: list[str]) -> dict[str, str]:
        if not artist_names:
            return {}
        cache_dir = Path.home() / ".central_de_musica" / "artist_photos"
        cache_dir.mkdir(parents=True, exist_ok=True)
        out: dict[str, str] = {}

        for raw_name in artist_names[:48]:
            name = str(raw_name or "").strip()
            if not name:
                continue
            key_hash = hashlib.sha1(name.lower().encode("utf-8")).hexdigest()[:16]
            img_path = cache_dir / f"{key_hash}.jpg"
            miss_marker = cache_dir / f"{key_hash}.miss"

            if not img_path.is_file() and not miss_marker.is_file():
                raw_bytes = fetch_artist_photo_bytes(name, timeout=5)
                if raw_bytes:
                    try:
                        img_path.write_bytes(raw_bytes)
                    except OSError:
                        continue
                else:
                    try:
                        miss_marker.write_text("", encoding="utf-8")
                    except OSError:
                        pass
                    continue

            if img_path.is_file():
                if self.media_server:
                    out[name] = self.media_server.register_media_file(img_path)
                else:
                    try:
                        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                        out[name] = f"data:image/jpeg;base64,{b64}"
                    except OSError:
                        pass
        return out

    # --- WORKSPACE DE PLAYLISTS & EXPORTAÇÃO PARA ITUNES / APPLE MUSIC / IPHONE ---
    def _get_saved_playlists_path(self) -> Path:
        p = Path.home() / ".central_de_musica" / "saved_playlists.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def _load_saved_playlists(self) -> list[dict[str, Any]]:
        p = self._get_saved_playlists_path()
        if not p.is_file():
            return []
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _record_saved_playlist(self, name: str, file_paths: list[str], source_url: str = "") -> None:
        clean_name = str(name or "").strip()
        if not clean_name or not file_paths:
            return
        dedup_paths = list(dict.fromkeys(str(Path(fp).resolve()) for fp in file_paths if fp))
        existing = self._load_saved_playlists()
        entry = {
            "id": "pl_" + hashlib.sha1(f"{clean_name}:{source_url}".encode("utf-8")).hexdigest()[:10],
            "name": clean_name,
            "source_url": source_url,
            "file_paths": dedup_paths,
            "track_count": len(dedup_paths),
            "saved_at": time.strftime("%d/%m/%Y %H:%M"),
        }
        updated = [entry] + [x for x in existing if x.get("id") != entry["id"]]
        self._get_saved_playlists_path().write_text(
            json.dumps(updated[:30], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_playlists_workspace(self) -> dict[str, Any]:
        lib_tracks = self.get_library_tracks("", sync_disk=False)
        existing_map = {t["file_path"]: t for t in lib_tracks}
        saved_raw = self._load_saved_playlists()
        playlists = []
        for pl in saved_raw:
            valid_paths = [fp for fp in (pl.get("file_paths") or []) if fp in existing_map]
            if valid_paths:
                playlists.append(
                    {
                        "id": pl.get("id"),
                        "name": pl.get("name"),
                        "source_url": pl.get("source_url", ""),
                        "file_paths": valid_paths,
                        "track_count": len(valid_paths),
                        "saved_at": pl.get("saved_at", ""),
                    }
                )
        itunes_dir = detect_itunes_auto_add_dir()
        lib_root = Path(self.settings["download_folder"] or str(get_default_music_library_dir())).resolve()
        return {
            "ok": True,
            "playlists": playlists,
            "library_count": len(lib_tracks),
            "itunes_detected": itunes_dir is not None,
            "itunes_dir": str(itunes_dir) if itunes_dir else "",
            "playlists_dir": str(lib_root / "Playlists"),
        }

    def export_custom_playlist(self, payload: dict[str, Any]) -> dict[str, Any]:
        pl_name = str(payload.get("name") or "Playlist Central Studio").strip()
        fmt = str(payload.get("format") or "m3u8").strip().lower()
        file_paths = payload.get("file_paths") or []
        copy_itunes = bool(payload.get("copy_to_itunes", False))
        lib_tracks = self.get_library_tracks("", sync_disk=False)
        by_path = {t["file_path"]: t for t in lib_tracks}
        selected = [by_path[fp] for fp in file_paths if fp in by_path]
        if not selected:
            return {"ok": False, "error": "Nenhuma faixa válida selecionada para exportar."}
        res = save_playlist_file(
            library_root=self.settings["download_folder"] or str(get_default_music_library_dir()),
            playlist_name=pl_name,
            tracks=selected,
            fmt=fmt,
            copy_to_itunes=copy_itunes,
        )
        if res.get("ok"):
            extra = f" (+{res['copied_to_itunes']} copiada(s) ao iTunes)" if res.get("copied_to_itunes") else ""
            self.push_toast(f"Playlist '{res['file_name']}' salva com {res['track_count']} faixa(s){extra}!", "success")
        return res

    def open_playlists_folder(self) -> dict[str, Any]:
        lib_root = Path(self.settings["download_folder"] or str(get_default_music_library_dir())).resolve()
        pl_dir = lib_root / "Playlists"
        pl_dir.mkdir(parents=True, exist_ok=True)
        _open_in_windows_explorer(pl_dir)
        return {"ok": True, "path": str(pl_dir)}

