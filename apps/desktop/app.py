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
import sys
import threading
import time
import traceback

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

if not getattr(sys, "frozen", False):
    _DESKTOP_DIR = Path(__file__).resolve().parent
    _CORE_DIR = _DESKTOP_DIR / "central_musica"
    for _p in (str(_DESKTOP_DIR), str(_CORE_DIR)):
        if _p not in sys.path:
            sys.path.insert(0, _p)

from diagnostics import STUDIO_LOG_PATH, log_event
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
from central_musica.runtime_utils import get_ui_dir
from central_musica.window_chrome import (
    apply_windows_titlebar_and_icon,
    set_windows_app_user_model_id,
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

    def _compute_dir_mtime_signature(root_dir: Path) -> tuple[int, int]:
        max_ns = 0
        dir_count = 0
        stack = [root_dir]
        while stack:
            cur = stack.pop()
            try:
                st = cur.stat()
                dir_count += 1
                if st.st_mtime_ns > max_ns:
                    max_ns = st.st_mtime_ns
                with os.scandir(cur) as it:
                    for entry in it:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
            except OSError as exc:
                log_event("DEBUG", f"Watcher ignorou diretório inacessível ({cur}): {exc}")
        return dir_count, max_ns

    def _external_organizer_watcher_loop() -> None:
        supported = {".mp3", ".flac", ".m4a", ".opus"}
        last_dir_sig: tuple[Path, tuple[int, int]] | None = None
        while not stop_evt.is_set():
            time.sleep(12.0)
            if not core.settings.get("auto_watch_external_files") or core.is_processing:
                continue
            try:
                lib_dir = Path(core.settings["download_folder"]).resolve()
                if not lib_dir.is_dir():
                    continue
                cur_sig = (lib_dir, _compute_dir_mtime_signature(lib_dir))
                if cur_sig == last_dir_sig:
                    continue
                last_dir_sig = cur_sig

                # Remove pasta _Para_Organizar caso exista vazia (não cria pasta visível automaticamente)
                legacy_inbox = lib_dir / INBOX_FOLDER_NAME
                if legacy_inbox.is_dir():
                    try:
                        if not any(legacy_inbox.iterdir()):
                            legacy_inbox.rmdir()
                    except OSError as exc:
                        log_event("DEBUG", f"Não foi possível remover pasta {INBOX_FOLDER_NAME}: {exc}")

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


class SingleInstanceGuard:
    """Garante instância única no Windows via `CreateMutexW` sem disputar SQLite ou portas."""

    def __init__(self, mutex_name: str = "Local\\CentralDeMusica_Studio_SingleInstance"):
        self.mutex_name = mutex_name
        self._handle: int | None = None

    def acquire(self) -> bool:
        if os.name != "nt":
            return True
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        err = ctypes.get_last_error()
        if not handle:
            return True
        if err == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        self._handle = int(handle)
        return True

    def release(self) -> None:
        if os.name != "nt" or not self._handle:
            self._handle = None
            return
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle(self._handle)
        except Exception:
            pass
        finally:
            self._handle = None


def _focus_existing_window(title_prefix: str = "Central Studio") -> bool:
    """Traz a janela existente para frente quando outra instância é aberta."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found = {"matched": False}
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value.startswith(title_prefix):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
                found["matched"] = True
                return False
            return True

        user32.EnumWindows(enum_proc(_cb), 0)
        return found["matched"]
    except Exception:
        return False


def install_global_crash_hooks(show_dialog: bool = True) -> None:
    """Registra hooks globais para gravar traceback em log e alertar usuário em modo `--windowed`."""

    def _report_fatal(context: str, exc_type, exc_value, exc_tb) -> None:
        if exc_type is KeyboardInterrupt:
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        tb_txt = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_event("ERROR", f"Erro fatal ({context}):\n{tb_txt}")
        if show_dialog and os.name == "nt":
            try:
                import ctypes

                msg = (
                    "O Central Studio encontrou um erro inesperado e precisou registrar o diagnóstico.\n\n"
                    f"Detalhes gravados em:\n{STUDIO_LOG_PATH}"
                )
                ctypes.windll.user32.MessageBoxW(None, msg, "Central Studio Pro — Erro Crítico", 0x10)
            except Exception:
                pass

    def _sys_hook(exc_type, exc_value, exc_tb) -> None:
        _report_fatal("main", exc_type, exc_value, exc_tb)

    def _thread_hook(args) -> None:
        t_name = getattr(args.thread, "name", "worker") if getattr(args, "thread", None) else "worker"
        _report_fatal(f"thread:{t_name}", args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = _sys_hook
    threading.excepthook = _thread_hook


def main() -> None:
    import webview

    install_global_crash_hooks(show_dialog=True)
    set_windows_app_user_model_id()
    guard = SingleInstanceGuard()
    if not guard.acquire():
        log_event("INFO", "Segunda instância detectada; focando janela existente.")
        _focus_existing_window("Central Studio")
        return

    try:
        base_dir = get_resource_base_dir()
        ui_dir = get_ui_dir()
        ico_path = base_dir / "assets" / "central_studio.ico"
        server = LocalStudioMediaServer(ui_dir=ui_dir)
        entry_url = server.start()

        core = StudioCoreController(media_server=server)
        api = StudioDesktopAPI(core)
        stop_evt = threading.Event()
        _start_background_daemons(core, stop_evt)

        window = webview.create_window(
            title="Central Studio — Vinyl & Hi-Fi Archive",
            url=entry_url,
            js_api=api,
            width=1300,
            height=860,
            min_size=(360, 640),
            background_color="#0F1F18",
            text_select=False,
        )
        api.attach_window(window)

        def _apply_chrome() -> None:
            theme_key = str(core.settings.get("theme_palette") or "alabaster")
            apply_windows_titlebar_and_icon(
                theme_key=theme_key,
                icon_path=ico_path if ico_path.is_file() else None,
            )

        def _on_shown_or_loaded() -> None:
            _apply_chrome()
            threading.Timer(0.18, _apply_chrome).start()

        def _on_closed() -> None:
            stop_evt.set()
            core.cancel_queue()
            core.settings_mgr.save(core.settings)
            server.shutdown()

        window.events.shown += _on_shown_or_loaded
        window.events.loaded += _on_shown_or_loaded
        window.events.closed += _on_closed
        webview.start(debug=False)
    finally:
        guard.release()


if __name__ == "__main__":
    main()
