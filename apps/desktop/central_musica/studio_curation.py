"""Mixin de Biblioteca, Editor de Faixas, Curadoria em Lote e Diagnóstico do Central Studio."""

from __future__ import annotations

import base64
from dataclasses import asdict
import hashlib
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any

from audio_processor import (
    CropAnchor,
    analyze_library_duplicates_and_versions,
    crop_cover_with_anchor,
    generate_audio_spectrogram,
)
from central_musica.runtime_utils import get_ffmpeg_path, open_in_windows_explorer
from central_musica.update_checker import check_github_release_update
from diagnostics import APP_VERSION, export_diagnostic_bundle, log_event, run_system_diagnostics
from enrichment import (
    fetch_lyrics_lrclib,
    fetch_official_catalog_metadata,
    format_bilingual_lyrics,
    normalize_artist_folder_name,
    resolve_composer_for_artist,
    smart_clean_title,
)
from library_organizer import (
    _resolve_non_colliding_path,
    apply_staging_proposal,
    build_staging_proposal_for_file,
    cleanup_empty_parent_dirs,
    cleanup_shared_folder_art,
    detect_origin,
    extract_existing_file_metadata,
    normalize_primary_genre,
)
from metadata_engine import MediaMetadata, read_metadata_inspector, write_metadata
from mini_player import load_lyrics_for_media
from security import build_safe_media_path, get_default_music_library_dir


class LibraryCurationMixin:
    """Agrupa métodos de biblioteca, streaming, curadoria, diagnóstico e updates para `StudioCoreController`."""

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
        except Exception as exc:
            log_event("DEBUG", f"Falha ao gerar cache de capa '{p}': {exc}")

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
            if hasattr(self, "prune_missing_files_from_runtime"):
                self.prune_missing_files_from_runtime()

        dup_flags: dict[str, dict[str, Any]] = {}
        if lib_root and Path(lib_root).is_dir():
            try:
                dup_analysis = analyze_library_duplicates_and_versions(lib_root, history_db=self.history_db)
                dup_flags = dup_analysis.get("file_flags") or {}
            except Exception as exc:
                log_event("DEBUG", f"Falha ao analisar duplicatas da biblioteca: {exc}")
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
        if hasattr(self, "_remove_file_from_runtime"):
            self._remove_file_from_runtime(p)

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
        open_in_windows_explorer(p)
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
        diag["app_version"] = APP_VERSION
        diag["schema_version"] = self.history_db.get_schema_version()
        return {"analytics": analytics, "diagnostics": diag}

    def export_diagnostics_bundle(self) -> dict[str, Any]:
        out_dir = Path(self.settings.get("download_folder") or get_default_music_library_dir()).resolve()
        zip_path = export_diagnostic_bundle(
            output_dir=out_dir,
            ffmpeg_path=get_ffmpeg_path(),
            library_dir=out_dir,
            db_path=self.history_db.db_path,
            schema_version=self.history_db.get_schema_version(),
            extra_info={
                "library_count": self.history_db.count_fast(),
                "folder_template": self.settings.get("folder_template", ""),
                "auto_organize_mode": self.settings.get("auto_organize_mode", ""),
            },
        )
        log_event("INFO", f"Pacote de diagnóstico exportado: {zip_path.name}")
        self.push_toast(f"Pacote de diagnóstico salvo em: {zip_path.name}", "success")
        open_in_windows_explorer(zip_path)
        return {"ok": True, "zip_path": str(zip_path)}

    def check_for_updates(self) -> dict[str, Any]:
        res = check_github_release_update(current_version=APP_VERSION)
        if not res.get("ok"):
            self.push_toast(res.get("error") or "Não foi possível verificar atualizações.", "warning")
        elif res.get("update_available"):
            self.push_toast(
                f"Nova versão disponível: v{res['latest_version']} (atual: v{res['current_version']}).",
                "info",
            )
        else:
            self.push_toast(f"Você já está na versão mais recente (v{res['current_version']}).", "success")
        return res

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
            except Exception as exc:
                log_event("DEBUG", f"Falha ao gerar miniatura da capa de '{p}': {exc}")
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
            except Exception as exc:
                log_event("DEBUG", f"Falha ao recortar capa de catálogo para '{p}': {exc}")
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
