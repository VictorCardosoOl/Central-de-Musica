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
import hashlib
import html
import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from security import sanitize_filename_component

SCHEMA_VERSION = 2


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
    sha256: str = ""
    file_size: int = 0
    origin: str = ""
    genre: str = ""
    source_origin: str = "app"
    needs_review: int = 0
    duration_sec: int = 0
    bitrate_kbps: int = 0
    year: str = ""
    has_cover: int = 0
    cover_quality: str = ""
    has_lyrics: int = 0
    distinct_version_note: str = ""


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
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return contextlib.closing(conn)

    def get_schema_version(self) -> int:
        """Retorna a versão formal do schema SQLite (`PRAGMA user_version`)."""
        with self._connect() as conn:
            row = conn.execute("PRAGMA user_version").fetchone()
            return int(row[0]) if row else 0

    def _backup_before_migration(self, from_version: int) -> Path | None:
        """Cria backup consistente via SQLite Backup API antes de migrar o schema."""
        if not self.db_path.is_file() or self.db_path.stat().st_size <= 0:
            return None
        backup_dir = self.db_path.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"library_history_v{from_version}_{stamp}.db"
        if backup_path.exists():
            backup_path = backup_dir / f"library_history_v{from_version}_{stamp}_{os.getpid()}.db"
        with contextlib.closing(sqlite3.connect(str(self.db_path), timeout=15.0)) as src_conn:
            with contextlib.closing(sqlite3.connect(str(backup_path), timeout=15.0)) as dst_conn:
                src_conn.backup(dst_conn)
        # Mantém no máximo os 5 backups mais recentes para não inflar o disco
        backups = sorted(backup_dir.glob("library_history_v*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in backups[5:]:
            try:
                old.unlink()
            except OSError:
                pass
        return backup_path

    def _init_schema(self) -> None:
        with self._connect() as conn:
            current_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            has_existing_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='download_history'"
            ).fetchone() is not None

        if has_existing_table and current_version < SCHEMA_VERSION:
            try:
                self._backup_before_migration(current_version)
            except Exception:
                pass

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
                    downloaded_at TEXT NOT NULL,
                    sha256 TEXT DEFAULT '',
                    file_size INTEGER DEFAULT 0
                )
                """
            )
            # Migração suave caso o banco já exista de versões anteriores sem sha256 / file_size
            existing_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(download_history)").fetchall()
            }
            if "sha256" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN sha256 TEXT DEFAULT ''")
            if "file_size" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN file_size INTEGER DEFAULT 0")
            if "origin" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN origin TEXT DEFAULT ''")
            if "genre" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN genre TEXT DEFAULT ''")
            if "source_origin" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN source_origin TEXT DEFAULT 'app'")
            if "needs_review" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN needs_review INTEGER DEFAULT 0")
            if "duration_sec" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN duration_sec INTEGER DEFAULT 0")
            if "bitrate_kbps" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN bitrate_kbps INTEGER DEFAULT 0")
            if "year" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN year TEXT DEFAULT ''")
            if "has_cover" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN has_cover INTEGER DEFAULT 0")
            if "cover_quality" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN cover_quality TEXT DEFAULT ''")
            if "has_lyrics" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN has_lyrics INTEGER DEFAULT 0")
            if "distinct_version_note" not in existing_cols:
                conn.execute("ALTER TABLE download_history ADD COLUMN distinct_version_note TEXT DEFAULT ''")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_isrc ON download_history(isrc)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_file_path ON download_history(file_path)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_needs_review ON download_history(needs_review)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_sha256 ON download_history(sha256)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_downloaded_at ON download_history(downloaded_at DESC)"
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
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS persistent_queue (
                    item_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    uploader TEXT NOT NULL,
                    url TEXT NOT NULL,
                    duration_seconds INTEGER DEFAULT 0,
                    category TEXT DEFAULT 'Vídeo',
                    album_name TEXT DEFAULT 'Singles',
                    release_year TEXT DEFAULT '',
                    thumbnail_url TEXT DEFAULT '',
                    selected INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'pending',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()

    def is_already_downloaded(self, video_id: str, isrc: str = "", verify_file_exists: bool = True) -> bool:
        if not video_id and not isrc:
            return False

        with self._connect() as conn:
            row = None
            if video_id:
                row = conn.execute(
                    "SELECT video_id, file_path FROM download_history WHERE video_id = ?",
                    (video_id,),
                ).fetchone()
            if not row and isrc:
                row = conn.execute(
                    "SELECT video_id, file_path FROM download_history WHERE isrc = ? AND isrc != ''",
                    (isrc,),
                ).fetchone()

            if not row:
                return False

            if verify_file_exists:
                fp = Path(row["file_path"])
                if not fp.is_file():
                    conn.execute("DELETE FROM download_history WHERE video_id = ?", (row["video_id"],))
                    conn.commit()
                    return False
            return True

    def get_existing_video_ids(self, video_ids: list[str]) -> set[str]:
        """Retorna em uma única query SQLite quais video_ids da fila já existem no histórico."""
        clean_ids = [str(v).strip() for v in video_ids if v]
        if not clean_ids:
            return set()
        found: set[str] = set()
        with self._connect() as conn:
            # Fatiamento seguro para respeitar limite de parâmetros do SQLite (999)
            for idx in range(0, len(clean_ids), 400):
                chunk = clean_ids[idx : idx + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT video_id FROM download_history WHERE video_id IN ({placeholders})",
                    chunk,
                ).fetchall()
                for r in rows:
                    found.add(str(r["video_id"]))
        return found

    def count_fast(self) -> int:
        """Retorna a contagem total do catálogo sem varrer arquivos no disco."""
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM download_history").fetchone()
            return int(row["cnt"]) if row else 0

    def get_snapshot_counts(self) -> tuple[int, int]:
        """Retorna (total, needs_review) em uma única conexão e consulta SQL."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COALESCE(SUM(CASE WHEN needs_review = 1 THEN 1 ELSE 0 END), 0) AS review_cnt
                FROM download_history
                """
            ).fetchone()
            if not row:
                return 0, 0
            return int(row["total_cnt"]), int(row["review_cnt"])

    @staticmethod
    def _row_to_entry(r: sqlite3.Row) -> HistoryEntry:
        keys = set(r.keys())
        return HistoryEntry(
            video_id=r["video_id"],
            title=r["title"],
            artist=r["artist"],
            album=r["album"],
            isrc=r["isrc"],
            file_path=r["file_path"],
            media_format=r["media_format"],
            downloaded_at=r["downloaded_at"],
            sha256=r["sha256"] if "sha256" in keys else "",
            file_size=int(r["file_size"]) if "file_size" in keys and r["file_size"] else 0,
            origin=r["origin"] if "origin" in keys else "",
            genre=r["genre"] if "genre" in keys else "",
            source_origin=r["source_origin"] if "source_origin" in keys and r["source_origin"] else "app",
            needs_review=int(r["needs_review"]) if "needs_review" in keys and r["needs_review"] else 0,
            duration_sec=int(r["duration_sec"]) if "duration_sec" in keys and r["duration_sec"] else 0,
            bitrate_kbps=int(r["bitrate_kbps"]) if "bitrate_kbps" in keys and r["bitrate_kbps"] else 0,
            year=r["year"] if "year" in keys and r["year"] else "",
            has_cover=int(r["has_cover"]) if "has_cover" in keys and r["has_cover"] else 0,
            cover_quality=r["cover_quality"] if "cover_quality" in keys and r["cover_quality"] else "",
            has_lyrics=int(r["has_lyrics"]) if "has_lyrics" in keys and r["has_lyrics"] else 0,
            distinct_version_note=r["distinct_version_note"] if "distinct_version_note" in keys and r["distinct_version_note"] else "",
        )

    def get_by_file_path(self, file_path: str | Path) -> HistoryEntry | None:
        resolved = str(Path(file_path).resolve())
        with self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM download_history WHERE file_path = ?",
                (resolved,),
            ).fetchone()
        if not r:
            return None
        return self._row_to_entry(r)

    def prune_missing_entries(self, library_root: str | Path | None = None) -> int:
        """
        Remove registros órfãos do SQLite cujo arquivo físico foi apagado do disco.
        Nota de segurança: se `library_root` for informado e a pasta raiz inteira não existir
        (ex: HD externo desconectado), não apaga o histórico até que a pasta exista.
        """
        if library_root is not None:
            root_p = Path(library_root)
            if not root_p.exists():
                return 0

        removed = 0
        with self._connect() as conn:
            rows = conn.execute("SELECT video_id, file_path FROM download_history").fetchall()
            orphan_ids = [
                r["video_id"]
                for r in rows
                if not r["file_path"] or not Path(r["file_path"]).is_file()
            ]
            if orphan_ids:
                conn.executemany(
                    "DELETE FROM download_history WHERE video_id = ?",
                    [(vid,) for vid in orphan_ids],
                )
                conn.commit()
                removed = len(orphan_ids)
        return removed

    def sync_filesystem_with_db(self, library_root: str | Path) -> dict[str, int]:
        """
        Sincroniza bidirecionalmente a pasta da biblioteca com o banco SQLite:
        1. Remove registros órfãos de arquivos que foram apagados ou movidos externamente.
        2. Descobre e cataloga arquivos de áudio/vídeo presentes no disco que ainda não constavam no banco.
        """
        root = Path(library_root).resolve()
        if not root.is_dir():
            return {"pruned": 0, "added": 0}

        pruned = self.prune_missing_entries(library_root=root)

        supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
        with self._connect() as conn:
            known_paths = {
                str(Path(r["file_path"]).resolve())
                for r in conn.execute("SELECT file_path FROM download_history").fetchall()
                if r["file_path"]
            }

        added = 0
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in supported:
                continue
            if "._dsp_tmp" in p.name or ".part" in p.name or "_Para_Organizar" in p.parts:
                continue
            resolved_str = str(p.resolve())
            if resolved_str in known_paths:
                continue

            # Extrai metadados reais do arquivo para indexar no catálogo
            title = re.sub(r"^\d{1,3}\s*[-._]\s*", "", p.stem).strip() or p.stem
            artist = p.parent.parent.name if p.parent != root and p.parent.parent != root else "Artista Desconhecido"
            album = re.sub(r"^\(\d{4}\)\s*", "", p.parent.name).strip() if p.parent != root else "Singles"
            isrc = ""
            origin = ""
            genre = ""
            duration_sec = 0
            bitrate_kbps = 0
            year = ""
            has_cover = 0
            cover_quality = "missing"
            has_lyrics = 0
            try:
                from library_organizer import detect_origin, extract_existing_file_metadata

                tags = extract_existing_file_metadata(p)
                title = tags.title or title
                artist = tags.artist or tags.album_artist or artist
                album = tags.album or album
                isrc = tags.isrc or ""
                genre = tags.genre or ""
                origin = tags.origin or detect_origin(artist, title, album, genre, isrc)
                duration_sec = int(tags.duration_sec or 0)
                bitrate_kbps = int(tags.bitrate_kbps or 0)
                year = (tags.year or tags.orig_year or "")[:4]
                has_cover = 1 if tags.has_cover else 0
                cover_quality = tags.cover_quality or ("ok" if tags.has_cover else "missing")
                has_lyrics = 1 if tags.has_lyrics else 0
            except Exception:
                pass

            vid_key = f"disk_{hashlib.sha1(resolved_str.encode('utf-8')).hexdigest()[:12]}"
            self.record_download(
                video_id=vid_key,
                title=title,
                artist=artist,
                album=album,
                file_path=p,
                media_format=p.suffix.lstrip(".").lower(),
                isrc=isrc,
                compute_hash=True,
                origin=origin,
                genre=genre,
                source_origin="external",
                needs_review=1,
                duration_sec=duration_sec,
                bitrate_kbps=bitrate_kbps,
                year=year,
                has_cover=has_cover,
                cover_quality=cover_quality,
                has_lyrics=has_lyrics,
            )
            known_paths.add(resolved_str)
            added += 1

        return {"pruned": pruned, "added": added}

    def record_download(
        self,
        video_id: str,
        title: str,
        artist: str,
        album: str,
        file_path: str | Path,
        media_format: str,
        isrc: str = "",
        compute_hash: bool = True,
        origin: str = "",
        genre: str = "",
        source_origin: str = "app",
        needs_review: int = 0,
        duration_sec: int = 0,
        bitrate_kbps: int = 0,
        year: str = "",
        has_cover: int = 0,
        cover_quality: str = "",
        has_lyrics: int = 0,
        distinct_version_note: str = "",
    ) -> None:
        if not video_id:
            return
        resolved = Path(file_path).resolve()
        f_size = 0
        sha_hex = ""
        if resolved.exists():
            try:
                f_size = resolved.stat().st_size
                if compute_hash and f_size > 0:
                    h = hashlib.sha256()
                    with open(resolved, "rb") as fp:
                        while chunk := fp.read(131072):
                            h.update(chunk)
                    sha_hex = h.hexdigest()
            except Exception:
                pass

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO download_history (
                    video_id, title, artist, album, isrc, file_path, media_format,
                    downloaded_at, sha256, file_size, origin, genre,
                    source_origin, needs_review, duration_sec, bitrate_kbps,
                    year, has_cover, cover_quality, has_lyrics, distinct_version_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    title = excluded.title,
                    artist = excluded.artist,
                    album = excluded.album,
                    isrc = excluded.isrc,
                    file_path = excluded.file_path,
                    media_format = excluded.media_format,
                    downloaded_at = excluded.downloaded_at,
                    sha256 = excluded.sha256,
                    file_size = excluded.file_size,
                    origin = excluded.origin,
                    genre = excluded.genre,
                    source_origin = excluded.source_origin,
                    needs_review = excluded.needs_review,
                    duration_sec = CASE WHEN excluded.duration_sec > 0 THEN excluded.duration_sec ELSE download_history.duration_sec END,
                    bitrate_kbps = CASE WHEN excluded.bitrate_kbps > 0 THEN excluded.bitrate_kbps ELSE download_history.bitrate_kbps END,
                    year = CASE WHEN excluded.year != '' THEN excluded.year ELSE download_history.year END,
                    has_cover = excluded.has_cover,
                    cover_quality = CASE WHEN excluded.cover_quality != '' THEN excluded.cover_quality ELSE download_history.cover_quality END,
                    has_lyrics = excluded.has_lyrics,
                    distinct_version_note = CASE WHEN excluded.distinct_version_note != '' THEN excluded.distinct_version_note ELSE download_history.distinct_version_note END
                """,
                (
                    video_id,
                    title,
                    artist,
                    album,
                    isrc,
                    str(resolved),
                    media_format,
                    now_iso,
                    sha_hex,
                    f_size,
                    origin,
                    genre,
                    source_origin or "app",
                    int(needs_review),
                    int(duration_sec or 0),
                    int(bitrate_kbps or 0),
                    str(year or ""),
                    int(has_cover or 0),
                    str(cover_quality or ""),
                    int(has_lyrics or 0),
                    str(distinct_version_note or ""),
                ),
            )
            conn.commit()

    def mark_reviewed(self, file_path: str | Path) -> None:
        resolved = str(Path(file_path).resolve())
        with self._connect() as conn:
            conn.execute("UPDATE download_history SET needs_review = 0 WHERE file_path = ?", (resolved,))
            conn.commit()

    def set_distinct_version_note(self, file_path: str | Path, note: str) -> None:
        resolved = str(Path(file_path).resolve())
        with self._connect() as conn:
            conn.execute(
                "UPDATE download_history SET distinct_version_note = ?, needs_review = 0 WHERE file_path = ?",
                (str(note or ""), resolved),
            )
            conn.commit()

    def count_needs_review(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM download_history WHERE needs_review = 1").fetchone()
            return int(row["cnt"]) if row else 0

    def remove_by_file_path(self, file_path: str | Path) -> None:
        resolved = str(Path(file_path).resolve())
        with self._connect() as conn:
            conn.execute("DELETE FROM download_history WHERE file_path = ?", (resolved,))
            conn.commit()

    def remove_by_video_id(self, video_id: str) -> None:
        if not video_id:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM download_history WHERE video_id = ?", (video_id,))
            conn.commit()

    def list_recent(self, limit: int = 500) -> list[HistoryEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM download_history ORDER BY downloaded_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def count_total(self, existing_only: bool = True) -> int:
        if existing_only:
            self.prune_missing_entries()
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
        self.prune_missing_entries()
        entries = [e for e in self.list_recent(limit=10000) if Path(e.file_path).is_file()]
        dicts = [asdict(e) for e in entries]

        # 1. JSON
        json_path = out / "Catalogo_Biblioteca.json"
        json_path.write_text(json.dumps(dicts, indent=2, ensure_ascii=False), encoding="utf-8")

        # 2. CSV
        csv_path = out / "Catalogo_Biblioteca.csv"
        fieldnames = ["video_id", "title", "artist", "album", "isrc", "media_format", "file_path", "downloaded_at", "sha256", "file_size"]
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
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
    <h1>Catálogo da Biblioteca — Central Studio</h1>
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

    # --- FILA PERSISTENTE (CRASH-SAFE QUEUE) ---
    def save_persistent_queue(self, items: list[dict[str, Any]]) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._connect() as conn:
            conn.execute("DELETE FROM persistent_queue")
            for it in items:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO persistent_queue (
                        item_id, title, uploader, url, duration_seconds, category,
                        album_name, release_year, thumbnail_url, selected, status, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(it.get("item_id") or ""),
                        str(it.get("title") or "Faixa"),
                        str(it.get("uploader") or "Artista"),
                        str(it.get("url") or ""),
                        int(it.get("duration_seconds") or 0),
                        str(it.get("category") or "Vídeo"),
                        str(it.get("album_name") or "Singles"),
                        str(it.get("release_year") or ""),
                        str(it.get("thumbnail_url") or ""),
                        1 if it.get("selected", True) else 0,
                        str(it.get("status") or "pending"),
                        now_iso,
                    ),
                )
            conn.commit()

    def update_queue_item_status(self, item_id: str, status: str) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._connect() as conn:
            conn.execute(
                "UPDATE persistent_queue SET status = ?, updated_at = ? WHERE item_id = ?",
                (status, now_iso, item_id),
            )
            conn.commit()

    def load_pending_queue(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM persistent_queue WHERE status != 'completed' ORDER BY rowid ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def clear_persistent_queue(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM persistent_queue")
            conn.commit()

    # --- ANALYTICS & AUDITORIA DE INTEGRIDADE SHA-256 ---
    def get_library_analytics(self, library_root: str | Path | None = None) -> dict[str, Any]:
        if library_root is not None:
            self.sync_filesystem_with_db(library_root)
        else:
            self.prune_missing_entries()
        entries = self.list_recent(limit=10000)
        total_tracks = len(entries)
        total_bytes = 0
        with_isrc = 0
        with_lrc = 0
        existing_files = 0
        formats: dict[str, int] = {}
        artists: dict[str, int] = {}
        albums: set[str] = set()

        for e in entries:
            fmt = (e.media_format or "mp3").upper()
            formats[fmt] = formats.get(fmt, 0) + 1
            if e.artist:
                artists[e.artist] = artists.get(e.artist, 0) + 1
            if e.album:
                albums.add(f"{e.artist}::{e.album}")
            if e.isrc:
                with_isrc += 1

            p = Path(e.file_path)
            if p.exists():
                existing_files += 1
                size = e.file_size if e.file_size > 0 else p.stat().st_size
                total_bytes += size
                if p.with_suffix(".lrc").exists():
                    with_lrc += 1

        top_artists = [
            {"artist": k, "count": v}
            for k, v in sorted(artists.items(), key=lambda kv: kv[1], reverse=True)[:6]
        ]

        health_score = 100
        if total_tracks > 0:
            presence_ratio = existing_files / total_tracks
            isrc_ratio = with_isrc / total_tracks
            lrc_ratio = with_lrc / total_tracks
            health_score = int(round((presence_ratio * 60) + (isrc_ratio * 20) + (lrc_ratio * 20)))

        return {
            "total_tracks": total_tracks,
            "existing_files": existing_files,
            "total_size_mb": round(total_bytes / (1024 * 1024), 2),
            "unique_artists": len(artists),
            "unique_albums": len(albums),
            "with_isrc_count": with_isrc,
            "with_lrc_count": with_lrc,
            "health_score": health_score,
            "formats": formats,
            "top_artists": top_artists,
            "watchlist_count": len(self.list_watchlist()),
        }

    def verify_library_integrity(self, clean_missing: bool = False) -> dict[str, Any]:
        """Verifica se todos os arquivos catalogados existem e se o hash SHA-256 permanece íntegro."""
        entries = self.list_recent(limit=5000)
        intact = 0
        missing: list[str] = []
        corrupted: list[str] = []
        missing_ids: list[str] = []

        for e in entries:
            p = Path(e.file_path)
            if not p.exists():
                missing.append(f"{e.artist} — {e.title} ({e.file_path})")
                missing_ids.append(e.video_id)
                continue
            if e.sha256:
                h = hashlib.sha256()
                try:
                    with open(p, "rb") as fp:
                        while chunk := fp.read(131072):
                            h.update(chunk)
                    if h.hexdigest() != e.sha256:
                        corrupted.append(f"{e.artist} — {e.title}")
                        continue
                except Exception:
                    corrupted.append(f"{e.artist} — {e.title}")
                    continue
            intact += 1

        if clean_missing and missing_ids:
            with self._connect() as conn:
                conn.executemany(
                    "DELETE FROM download_history WHERE video_id = ?",
                    [(vid,) for vid in missing_ids],
                )
                conn.commit()

        return {
            "checked": len(entries),
            "intact": intact,
            "missing": missing,
            "corrupted": corrupted,
            "cleaned_missing": len(missing_ids) if clean_missing else 0,
        }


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
