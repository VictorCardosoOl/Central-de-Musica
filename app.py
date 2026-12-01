"""
Central Studio Pro 7.0 — Entrypoint Desktop Nativo (WebView2 High-DPI + Gestão Inteligente da Biblioteca)
- Inicia o controlador `StudioCoreController` e o servidor local seguro `LocalStudioMediaServer` (`127.0.0.1:0` com HTTP 206 Byte-Range e token de sessão).
- Monitora automaticamente a pasta da biblioteca e a Caixa de Entrada (`_Para_Organizar`):
  - No modo 'Piloto Automático', busca os metadados na internet (iTunes + MusicBrainz + LRCLIB), classifica
    em `Nacional` ou `Internacional`, normaliza o `Gênero`, grava capa `1:1` e organiza em:
    `Nacional (ou Internacional) / Gênero Musical / Artista / (Ano) Álbum / 01 - Faixa.ext`.
  - No modo 'Revisar Antes', avisa via Toast para aprovação visual ("Antes -> Depois") na aba Gestão da Biblioteca.
- Executa 100% sem abrir janelas de terminal no Windows (`CREATE_NO_WINDOW`).
"""

from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
import subprocess
import threading
import time

if os.name == "nt":
    _ORIG_POPEN = subprocess.Popen
    _NO_WIN_FLAG = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    class _SilentPopen(_ORIG_POPEN):
        def __init__(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | _NO_WIN_FLAG
            super().__init__(*args, **kwargs)

    subprocess.Popen = _SilentPopen  # type: ignore[misc]

    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

from diagnostics import log_event
from library_organizer import (
    INBOX_FOLDER_NAME,
    apply_staging_proposal,
    build_staging_proposal_for_file,
    is_path_compliant_with_standard,
)
from security import analyze_and_validate_url
from studio_backend import (
    LocalStudioMediaServer,
    StudioCoreController,
    StudioDesktopAPI,
    get_ffmpeg_path,
    get_resource_base_dir,
)


def _read_windows_clipboard_text() -> str:
    """Lê texto Unicode da área de transferência do Windows via Win32 API (thread-safe, sem Tk)."""
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes

    cf_unicodetext = 13
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(cf_unicodetext)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr).strip()
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _start_background_daemons(core: StudioCoreController, stop_evt: threading.Event) -> None:
    last_clip = ""

    def _clipboard_loop() -> None:
        nonlocal last_clip
        while not stop_evt.is_set():
            time.sleep(1.6)
            if not core.settings.get("clipboard_watch") or core.is_processing or core.is_analyzing:
                continue
            try:
                clip = _read_windows_clipboard_text()
                if clip and clip != last_clip:
                    res = analyze_and_validate_url(clip, allow_search_query=False)
                    if res.is_valid:
                        last_clip = clip
                        core.push_toast("Link do YouTube detectado na área de transferência.", "info")
                        core.start_analyze(clip)
            except Exception as exc:
                log_event("WARNING", f"Erro ao ler área de transferência: {exc}")

    def _external_organizer_watcher_loop() -> None:
        supported = {".mp3", ".flac", ".m4a", ".opus"}
        while not stop_evt.is_set():
            time.sleep(5.5)
            if not core.settings.get("auto_watch_external_files") or core.is_processing:
                continue
            try:
                lib_dir = Path(core.settings["download_folder"]).resolve()
                if not lib_dir.is_dir():
                    continue
                # Remove pasta _Para_Organizar caso exista vazia (não cria pasta visível automaticamente)
                legacy_inbox = lib_dir / INBOX_FOLDER_NAME
                if legacy_inbox.is_dir():
                    try:
                        if not any(legacy_inbox.iterdir()):
                            legacy_inbox.rmdir()
                    except Exception:
                        pass

                # Limpa automaticamente registros órfãos do SQLite caso o usuário tenha apagado músicas pelo Explorer
                core.history_db.prune_missing_entries(library_root=lib_dir)
                core._known_external_files = {p for p in core._known_external_files if Path(p).is_file()}

                tmpl = str(core.settings.get("folder_template") or "nacional_artista")
                ctmpl = str(core.settings.get("custom_folder_template") or "")
                norm_g = bool(core.settings.get("normalize_genres", True))

                cataloged = {str(Path(e.file_path).resolve()) for e in core.history_db.list_recent(limit=10000)}
                untracked: list[Path] = []

                for p in lib_dir.rglob("*"):
                    if not p.is_file() or p.suffix.lower() not in supported:
                        continue
                    if "._dsp_tmp" in p.name or ".part" in p.name:
                        continue
                    resolved_str = str(p.resolve())
                    if resolved_str in core._known_external_files:
                        continue
                    # Detecta qualquer arquivo novo fora do SQLite OU colocado em _Para_Organizar / fora da estrutura
                    if resolved_str not in cataloged or not is_path_compliant_with_standard(p, lib_dir, tmpl):
                        untracked.append(p)

                if not untracked:
                    continue

                for p in untracked:
                    core._known_external_files.add(str(p.resolve()))

                mode = str(core.settings.get("auto_organize_mode") or "review")
                if mode == "review":
                    sync_res = core.history_db.sync_filesystem_with_db(lib_dir)
                    if sync_res.get("added", 0) > 0:
                        core._last_snapshot_prune_ts = 0.0
                    core.push_toast(
                        f"{len(untracked)} música(s) nova(s)/solta(s) detectada(s). Analise e edite em 'Gestão da Biblioteca → Novos & Soltos'.",
                        "info",
                    )
                    continue

                # Modo Piloto Automático ("Drop & Forget"): busca metadados na internet e organiza sozinho!
                ff = get_ffmpeg_path()
                organized_count = 0
                for f_path in untracked:
                    prop = build_staging_proposal_for_file(
                        f_path,
                        lib_dir,
                        lookup_online=True,
                        normalize_genres=norm_g,
                        folder_template=tmpl,
                        custom_template=ctmpl,
                    )
                    saved = apply_staging_proposal(
                        asdict(prop) | {"_cover_bytes": prop._cover_bytes},
                        library_root=lib_dir,
                        history_db=core.history_db,
                        ffmpeg_path=ff,
                        fetch_lrc=bool(core.settings.get("auto_lyrics_lrclib", True)),
                        write_plex_assets=bool(core.settings.get("write_plex_assets", False)),
                        folder_template=tmpl,
                        custom_template=ctmpl,
                    )
                    if saved:
                        core._known_external_files.add(str(saved.resolve()))
                        organized_count += 1

                if organized_count > 0:
                    core._last_snapshot_prune_ts = 0.0
                    core.push_toast(
                        f"{organized_count} música(s) externa(s) identificadas e organizadas por artista.",
                        "success",
                    )
            except Exception as exc:
                log_event("WARNING", f"Erro no organizador automático de biblioteca: {exc}")

    threading.Thread(target=_clipboard_loop, daemon=True).start()
    threading.Thread(target=_external_organizer_watcher_loop, daemon=True).start()


def main() -> None:
    import webview

    ui_dir = get_resource_base_dir() / "ui"
    server = LocalStudioMediaServer(ui_dir=ui_dir)
    entry_url = server.start()

    core = StudioCoreController(media_server=server)
    api = StudioDesktopAPI(core)
    stop_evt = threading.Event()
    _start_background_daemons(core, stop_evt)

    window = webview.create_window(
        title="Central Studio Pro — Música, Vídeo & Gestão de Biblioteca",
        url=entry_url,
        js_api=api,
        width=1300,
        height=860,
        min_size=(360, 640),
        background_color="#F7F8FB",
        text_select=False,
    )
    api.attach_window(window)

    def _on_closed() -> None:
        stop_evt.set()
        core.cancel_queue()
        core.settings_mgr.save(core.settings)
        server.shutdown()

    window.events.closed += _on_closed
    webview.start(debug=False)


if __name__ == "__main__":
    main()
