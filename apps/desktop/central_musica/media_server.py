"""
Servidor HTTP local seguro (`127.0.0.1:0`) protegido por token de sessão.
Serve a SPA de `ui/` com headers de segurança e CSP restrita, além de
transmitir áudios e imagens registradas com suporte a HTTP 206 Byte-Range
e resposta 416 Range Not Satisfiable para ranges inválidos.
"""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
from pathlib import Path
import re
import secrets
import threading
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


class LocalStudioMediaServer:
    """
    Servidor HTTP local (`127.0.0.1:0`) que serve os arquivos estáticos de `ui/`
    e transmite mídias autorizadas com suporte a `Range: bytes=...` (`HTTP 206`)
    mediante validação de token de sessão.
    """

    def __init__(self, ui_dir: Path):
        self.ui_dir = ui_dir.resolve()
        self.token = secrets.token_urlsafe(24)
        self._allowed_files: dict[str, Path] = {}
        self._path_to_id: dict[Path, str] = {}
        self._protected_stream_ids: set[str] = set()
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self.port: int = 0

    def register_media_file(self, path: str | Path, is_audio_stream: bool = False) -> str:
        p = Path(path).resolve()
        with self._lock:
            existing_id = self._path_to_id.get(p)
            if existing_id and existing_id in self._allowed_files:
                if is_audio_stream:
                    self._protected_stream_ids.add(existing_id)
                return f"http://127.0.0.1:{self.port}/stream/{existing_id}?token={self.token}"

            media_id = secrets.token_hex(12)
            # Evita despejar streams de áudio ativos ao limitar capas em memória
            while len(self._allowed_files) >= 2000:
                victim = next(
                    (k for k in self._allowed_files if k not in self._protected_stream_ids),
                    None,
                )
                if victim is None:
                    victim = next(iter(self._allowed_files))
                old_path = self._allowed_files.pop(victim, None)
                self._protected_stream_ids.discard(victim)
                if old_path and self._path_to_id.get(old_path) == victim:
                    self._path_to_id.pop(old_path, None)

            self._allowed_files[media_id] = p
            self._path_to_id[p] = media_id
            if is_audio_stream:
                self._protected_stream_ids.add(media_id)
        return f"http://127.0.0.1:{self.port}/stream/{media_id}?token={self.token}"

    def start(self) -> str:
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return  # Silencioso

            def _send_security_headers(
                self,
                is_html: bool = False,
                cache_control: str = "no-store",
            ) -> None:
                self.send_header("Access-Control-Allow-Origin", f"http://127.0.0.1:{outer.port}")
                self.send_header("Cache-Control", cache_control)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                if is_html:
                    csp = (
                        f"default-src 'self' http://127.0.0.1:{outer.port}; "
                        f"script-src 'self'; "
                        f"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                        f"font-src 'self' https://fonts.gstatic.com data:; "
                        f"img-src 'self' http://127.0.0.1:{outer.port} data:; "
                        f"media-src 'self' http://127.0.0.1:{outer.port} blob:; "
                        f"connect-src 'self' http://127.0.0.1:{outer.port}; "
                        f"object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
                    )
                    self.send_header("Content-Security-Policy", csp)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                req_path = unquote(parsed.path)
                qs = parse_qs(parsed.query)

                # 1. Streaming de mídia registrada com suporte a HTTP 206 Byte-Range
                if req_path.startswith("/stream/"):
                    tok = (qs.get("token") or [""])[0]
                    if not secrets.compare_digest(tok, outer.token):
                        self.send_error(HTTPStatus.FORBIDDEN, "Invalid session token")
                        return
                    media_id = req_path.split("/stream/", 1)[1].strip("/")
                    with outer._lock:
                        file_path = outer._allowed_files.get(media_id)
                    if not file_path or not file_path.is_file():
                        self.send_error(HTTPStatus.NOT_FOUND, "Media not found")
                        return
                    self._serve_file_with_range(file_path)
                    return

                # 2. Arquivos estáticos da UI (`ui/index.html`, `ui/styles.css`, `ui/app.js`, `ui/a11y.js`)
                rel = req_path.lstrip("/") or "index.html"
                candidate = (outer.ui_dir / rel).resolve()
                if not candidate.is_relative_to(outer.ui_dir) or not candidate.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "UI asset not found")
                    return

                mime, _ = mimetypes.guess_type(str(candidate))
                suf = candidate.suffix.lower()
                if suf == ".js":
                    mime = "application/javascript; charset=utf-8"
                elif suf == ".css":
                    mime = "text/css; charset=utf-8"
                elif suf == ".html":
                    mime = "text/html; charset=utf-8"
                elif suf == ".svg":
                    mime = "image/svg+xml"
                elif suf == ".ico":
                    mime = "image/x-icon"

                cache_hdr = "no-store"
                if suf in (".svg", ".png", ".ico"):
                    cache_hdr = "public, max-age=3600"
                elif suf in (".css", ".js"):
                    cache_hdr = "no-cache"

                data = candidate.read_bytes()
                self.send_response(HTTPStatus.OK)
                self._send_security_headers(is_html=(suf == ".html"), cache_control=cache_hdr)
                self.send_header("Content-Type", mime or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_range_not_satisfiable(self, total_size: int) -> None:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self._send_security_headers(is_html=False)
                self.send_header("Content-Range", f"bytes */{total_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _serve_file_with_range(self, file_path: Path) -> None:
                total_size = file_path.stat().st_size
                ext = file_path.suffix.lower()
                mime_map = {
                    ".mp3": "audio/mpeg",
                    ".flac": "audio/flac",
                    ".m4a": "audio/mp4",
                    ".mp4": "video/mp4",
                    ".opus": "audio/ogg",
                    ".ogg": "audio/ogg",
                    ".wav": "audio/wav",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                }
                ctype = mime_map.get(ext, "application/octet-stream")
                range_header = self.headers.get("Range")

                start = 0
                end = max(0, total_size - 1)
                status = HTTPStatus.OK

                if range_header and range_header.startswith("bytes="):
                    if total_size <= 0:
                        self._send_range_not_satisfiable(total_size)
                        return
                    m = re.match(r"bytes=(\d*)-(\d*)", range_header)
                    if not m or (not m.group(1) and not m.group(2)):
                        self._send_range_not_satisfiable(total_size)
                        return
                    if m.group(1):
                        start = int(m.group(1))
                        end = min(total_size - 1, int(m.group(2))) if m.group(2) else (total_size - 1)
                    else:
                        suffix_len = int(m.group(2))
                        if suffix_len <= 0:
                            self._send_range_not_satisfiable(total_size)
                            return
                        start = max(0, total_size - suffix_len)
                        end = total_size - 1

                    if start >= total_size or start > end:
                        self._send_range_not_satisfiable(total_size)
                        return
                    status = HTTPStatus.PARTIAL_CONTENT

                length = max(0, end - start + 1) if total_size > 0 else 0
                self.send_response(status)
                self._send_security_headers(is_html=False)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(length))
                if status == HTTPStatus.PARTIAL_CONTENT:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
                self.end_headers()

                if length == 0:
                    return

                try:
                    with open(file_path, "rb") as fp:
                        fp.seek(start)
                        remaining = length
                        while remaining > 0:
                            chunk = fp.read(min(65536, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._httpd.server_address[1])
        t = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        t.start()
        return f"http://127.0.0.1:{self.port}/index.html"

    def shutdown(self) -> None:
        if self._httpd:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except OSError:
                return
