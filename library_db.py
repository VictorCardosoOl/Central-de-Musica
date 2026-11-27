"""
Banco de Dados Local (SQLite), Watchlist de Playlists, Exportador de Catálogo (CSV/JSON/HTML),
Gerador de Arquivos para Plex/Jellyfin/Kodi (cover.jpg, album.nfo, .m3u8) e Persistência (settings.json):

1. Histórico Anti-Duplicatas (Sincronização Incremental de Playlists):
   - Registra cada `video_id`, `isrc`, `title`, `artist`, `album`, `file_path`, `format` e `downloaded_at`.
2. Assinatura de Playlists e Canais ("Watchlist" / Auto-Sync):
   - Salva URLs de playlists ou páginas de artistas no SQLite para sincronização incremental com 1 clique.
3. Exportação Completa do Catálogo da Biblioteca:
   - Exporta todo o acervo para `.csv`, `.json` e um relatório visual interativo `.html`.
4. Integração com Servidores de Mídia (Plex, Jellyfin, Kodi, Poweramp):
   - Salva `cover.jpg`, `folder.jpg` e `album.nfo` (XML) na pasta do álbum, além de `.m3u8`.
5. Persistência Automática de Configurações (`settings.json`).
"""

from __future__ import annotations

import contextlib
import csv
import html
import json
import os
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from security import sanitize_filename_component


@dataclass
class HistoryEntry:
    video_id: str
    title: str
    artist: str
    album: str
    isrc: str
    file_path: str
    media_format: str
    downloaded_at: str


@dataclass
class WatchlistEntry:
    url: str
    title: str
    kind: str
    added_at: str
    last_synced_at: str


class MediaHistoryDB:
    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            app_dir = Path.home() / ".central_de_musica"
            app_dir.mkdir(parents=True, exist_ok=True)
            db_path = app_dir / "library_history.db"
        self.db_path = Path(db_path)
        self._init_schema()

    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return contextlib.closing(conn)

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS download_history (
                    video_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT NOT NULL,
                    isrc TEXT DEFAULT '',
                    file_path TEXT NOT NULL,
                    media_format TEXT NOT NULL,
                    downloaded_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_isrc ON download_history(isrc)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist_subscriptions (
                    url TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    added_at TEXT NOT NULL,
                    last_synced_at TEXT DEFAULT ''
                )
                """
            )
            conn.commit()

    def is_already_downloaded(self, video_id: str, isrc: str = "", verify_file_exists: bool = False) -> bool:
        if not video_id and not isrc:
            return False

        with self._connect() as conn:
            row = None
            if video_id:
                row = conn.execute(
                    "SELECT file_path FROM download_history WHERE video_id = ?",
                    (video_id,),
                ).fetchone()
            if not row and isrc:
                row = conn.execute(
                    "SELECT file_path FROM download_history WHERE isrc = ? AND isrc != ''",
                    (isrc,),
                ).fetchone()

            if not row:
                return False

            if verify_file_exists:
                return Path(row["file_path"]).exists()
            return True

    def record_download(
        self,
        video_id: str,
        title: str,
        artist: str,
        album: str,
        file_path: str | Path,
        media_format: str,
        isrc: str = "",
    ) -> None:
        if not video_id:
            return
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO download_history (
                    video_id, title, artist, album, isrc, file_path, media_format, downloaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    title = excluded.title,
                    artist = excluded.artist,
                    album = excluded.album,
                    isrc = excluded.isrc,
                    file_path = excluded.file_path,
                    media_format = excluded.media_format,
                    downloaded_at = excluded.downloaded_at
                """,
                (
                    video_id,
                    title,
                    artist,
                    album,
                    isrc,
                    str(Path(file_path).resolve()),
                    media_format,
                    now_iso,
                ),
            )
            conn.commit()

    def list_recent(self, limit: int = 500) -> list[HistoryEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM download_history ORDER BY downloaded_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [
            HistoryEntry(
                video_id=r["video_id"],
                title=r["title"],
                artist=r["artist"],
                album=r["album"],
                isrc=r["isrc"],
                file_path=r["file_path"],
                media_format=r["media_format"],
                downloaded_at=r["downloaded_at"],
            )
            for r in rows
        ]

    def count_total(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM download_history").fetchone()
            return int(row["cnt"]) if row else 0

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM download_history")
            conn.commit()

    # --- WATCHLIST (ASSINATURA DE PLAYLISTS E CANAIS) ---
    def add_to_watchlist(self, url: str, title: str, kind: str = "playlist") -> None:
        if not url:
            return
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO watchlist_subscriptions (url, title, kind, added_at, last_synced_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    title = excluded.title,
                    kind = excluded.kind,
                    last_synced_at = excluded.last_synced_at
                """,
                (url.strip(), title.strip() or "Playlist Monitorada", kind, now_iso, now_iso),
            )
            conn.commit()

    def remove_from_watchlist(self, url: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM watchlist_subscriptions WHERE url = ?", (url.strip(),))
            conn.commit()

    def list_watchlist(self) -> list[WatchlistEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM watchlist_subscriptions ORDER BY added_at DESC"
            ).fetchall()
        return [
            WatchlistEntry(
                url=r["url"],
                title=r["title"],
                kind=r["kind"],
                added_at=r["added_at"],
                last_synced_at=r["last_synced_at"],
            )
            for r in rows
        ]

    # --- EXPORTAÇÃO DO CATÁLOGO COMPLETO (CSV / JSON / HTML) ---
    def export_catalog(self, output_dir: str | Path) -> dict[str, Path]:
        """Exporta todo o catálogo da biblioteca nos formatos CSV, JSON e HTML interativo."""
        out = Path(output_dir).resolve()
        out.mkdir(parents=True, exist_ok=True)
        entries = self.list_recent(limit=10000)
        dicts = [asdict(e) for e in entries]

        # 1. JSON
        json_path = out / "Catalogo_Biblioteca.json"
        json_path.write_text(json.dumps(dicts, indent=2, ensure_ascii=False), encoding="utf-8")

        # 2. CSV
        csv_path = out / "Catalogo_Biblioteca.csv"
        fieldnames = ["video_id", "title", "artist", "album", "isrc", "media_format", "file_path", "downloaded_at"]
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for d in dicts:
                writer.writerow(d)

        # 3. HTML Minimalista em Tema Claro
        html_path = out / "Catalogo_Biblioteca.html"
        rows_html = []
        for idx, e in enumerate(entries, start=1):
            rows_html.append(
                f"<tr>"
                f"<td>{idx}</td>"
                f"<td><strong>{html.escape(e.title)}</strong></td>"
                f"<td>{html.escape(e.artist)}</td>"
                f"<td>{html.escape(e.album)}</td>"
                f"<td><code>{html.escape(e.isrc or '-')}</code></td>"
                f"<td><span class='badge'>{html.escape(e.media_format.upper())}</span></td>"
                f"<td><small>{html.escape(e.downloaded_at)}</small></td>"
                f"</tr>"
            )

        html_doc = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Catálogo da Biblioteca — Central de Música & Vídeo</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #F8FAFC; color: #0F172A; margin: 32px; }}
  .card {{ background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 24px; box-shadow: 0 1px 3px rgba(0,0,0,0.03); }}
  h1 {{ margin-top: 0; font-size: 22px; }}
  p {{ color: #475569; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid #E2E8F0; }}
  th {{ background: #F1F5F9; color: #334155; font-weight: 600; }}
  .badge {{ background: #DBEAFE; color: #2563EB; padding: 2px 8px; border-radius: 6px; font-weight: 600; font-size: 11px; }}
</style>
</head>
<body>
  <div class="card">
    <h1>🎵 Catálogo da Biblioteca — Central de Música & Vídeo</h1>
    <p>Total de faixas catalogadas: <strong>{len(entries)}</strong></p>
    <table>
      <thead>
        <tr><th>#</th><th>Título</th><th>Artista</th><th>Álbum</th><th>ISRC</th><th>Formato</th><th>Data</th></tr>
      </thead>
      <tbody>
        {"".join(rows_html) or "<tr><td colspan='7'>Nenhum item no catálogo.</td></tr>"}
      </tbody>
    </table>
  </div>
</body>
</html>"""
        html_path.write_text(html_doc, encoding="utf-8")

        return {"json": json_path, "csv": csv_path, "html": html_path}


@dataclass
class M3UTrackEntry:
    file_path: Path
    title: str
    artist: str
    duration_seconds: int = -1


def export_m3u8_playlist(
    playlist_dir: str | Path,
    playlist_name: str,
    tracks: list[M3UTrackEntry],
) -> Path:
    base_dir = Path(playlist_dir).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_filename_component(playlist_name, fallback="Playlist", max_length=80)
    m3u_path = base_dir / f"{safe_name}.m3u8"

    lines = ["#EXTM3U", f"#PLAYLIST:{playlist_name}"]
    for tr in tracks:
        dur = int(tr.duration_seconds) if tr.duration_seconds and tr.duration_seconds > 0 else -1
        display = f"{tr.artist} - {tr.title}" if tr.artist else tr.title
        lines.append(f"#EXTINF:{dur},{display}")

        try:
            rel_path = os.path.relpath(tr.file_path.resolve(), base_dir)
            rel_posix = rel_path.replace("\\", "/")
            lines.append(rel_posix)
        except ValueError:
            lines.append(str(tr.file_path.resolve()))

    m3u_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return m3u_path


def write_media_server_assets(
    album_dir: str | Path,
    album_title: str,
    album_artist: str,
    year: str,
    genre: str,
    record_label: str = "",
    musicbrainz_release_id: str = "",
    cover_bytes: bytes | None = None,
    is_compilation: bool = False,
) -> list[Path]:
    """
    Gera os arquivos locais exigidos por Plex, Jellyfin, Kodi, Emby e Poweramp dentro da pasta do álbum:
    - `cover.jpg` e `folder.jpg` (capa quadrada 1:1 para leitura instantânea sem abrir o áudio)
    - `album.nfo` (metadados XML padronizados para Kodi / Jellyfin / Emby)
    """
    folder = Path(album_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    if cover_bytes:
        for img_name in ("cover.jpg", "folder.jpg"):
            img_path = folder / img_name
            if not img_path.exists():
                img_path.write_bytes(cover_bytes)
            created.append(img_path)

    root = ET.Element("album")
    ET.SubElement(root, "title").text = album_title or "Singles"
    ET.SubElement(root, "artist").text = album_artist or "Artista Desconhecido"
    ET.SubElement(root, "albumartist").text = album_artist or "Artista Desconhecido"
    if year:
        ET.SubElement(root, "year").text = str(year)[:4]
        ET.SubElement(root, "releasedate").text = str(year)
    if genre:
        ET.SubElement(root, "genre").text = genre
    if record_label:
        ET.SubElement(root, "label").text = record_label
    if musicbrainz_release_id:
        ET.SubElement(root, "musicbrainzreleasegroupid").text = musicbrainz_release_id
    ET.SubElement(root, "compilation").text = "true" if is_compilation else "false"

    nfo_path = folder / "album.nfo"
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(nfo_path, encoding="utf-8", xml_declaration=True)
    created.append(nfo_path)

    return created


class AppSettingsManager:
    """Gerencia a persistência automática de preferências do usuário em `settings.json`."""

    def __init__(self, settings_path: str | Path | None = None):
        if settings_path is None:
            app_dir = Path.home() / ".central_de_musica"
            app_dir.mkdir(parents=True, exist_ok=True)
            settings_path = app_dir / "settings.json"
        self.settings_path = Path(settings_path)

    def load(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return {}
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save(self, data: dict[str, Any]) -> None:
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
