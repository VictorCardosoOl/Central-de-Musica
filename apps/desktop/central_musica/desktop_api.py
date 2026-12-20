"""Ponte `StudioDesktopAPI` exposta ao JavaScript (`window.pywebview.api.*`)."""

from __future__ import annotations

import base64
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import re
import threading
from typing import Any

from audio_processor import crop_cover_with_anchor, organize_and_retag_local_folder
from central_musica.runtime_utils import get_ffmpeg_path
from central_musica.window_chrome import apply_windows_titlebar_and_icon
from diagnostics import log_event
from library_organizer import (
    INBOX_FOLDER_NAME,
    apply_staging_proposal,
    audit_library_curation_issues,
    build_custom_unified_album,
    build_staging_proposal_for_file,
    ensure_inbox_folder,
    extract_existing_file_metadata,
    normalize_primary_genre,
    reorganize_entire_library,
    scan_unorganized_files,
)
from security import get_default_music_library_dir


class StudioDesktopAPI:
    """Ponte exposta ao JavaScript (`window.pywebview.api.*`)."""

    def __init__(self, core: Any):
        self._core = core
        self._window: Any = None

    def attach_window(self, win: Any) -> None:
        self._window = win

    def get_snapshot(self) -> dict[str, Any]:
        return self._core.get_snapshot()

    def update_settings(self, partial: dict[str, Any]) -> dict[str, Any]:
        res = self._core.update_settings(partial)
        if isinstance(partial, dict) and "theme_palette" in partial and self._window is not None:
            try:
                apply_windows_titlebar_and_icon(theme_key=str(partial["theme_palette"]))
            except Exception as exc:
                log_event("DEBUG", f"Falha ao atualizar barra DWM ao trocar tema: {exc}")
        return res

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
        self._core.prune_missing_files_from_runtime()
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

    def export_diagnostics_bundle(self) -> dict[str, Any]:
        return self._core.export_diagnostics_bundle()

    def check_for_updates(self) -> dict[str, Any]:
        return self._core.check_for_updates()

    def verify_integrity(self) -> dict[str, Any]:
        res = self._core.history_db.verify_library_integrity(clean_missing=True)
        self._core.push_toast(
            f"Auditoria SHA-256: {res['intact']} íntegro(s), {res['cleaned_missing']} ausente(s) removido(s) do catálogo.",
            "success" if not res["corrupted"] else "warning",
        )
        return res

    def scan_duplicates(self, delete_now: bool = False) -> dict[str, Any]:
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

    def get_artist_photos(self, artist_names: list[str]) -> dict[str, str]:
        return self._core.get_artist_photos(artist_names)

    def get_playlists_workspace(self) -> dict[str, Any]:
        return self._core.get_playlists_workspace()

    def export_custom_playlist(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._core.export_custom_playlist(payload)

    def open_playlists_folder(self) -> dict[str, Any]:
        return self._core.open_playlists_folder()
