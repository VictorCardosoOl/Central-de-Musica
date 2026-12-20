"""
Exportador de playlists para ecossistema Apple Music / iTunes e players desktop:
- Extended M3U8 (#EXTM3U UTF-8)
- Apple iTunes / Apple Music XML (.xml plist com Location file://localhost/...)
- PLS v2 (.pls)
- Detecção opcional da pasta "Adicionar Automaticamente ao iTunes / Apple Music" no Windows.
"""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

from security import sanitize_filename_component


def _clean_single_line(val: Any) -> str:
    return " ".join(str(val or "").replace("\r", " ").replace("\n", " ").split()).strip()


def _to_file_localhost_uri(file_path: str | Path) -> str:
    p = Path(file_path).resolve()
    posix = p.as_posix()
    # Windows paths like C:/Users/... -> file://localhost/C:/Users/...
    if len(posix) >= 2 and posix[1] == ":":
        drive = posix[0]
        rest = quote(posix[2:], safe="/-_.~()")
        return f"file://localhost/{drive}:{rest}"
    return f"file://localhost{quote(posix, safe='/-_.~()')}"


def generate_m3u8_content(playlist_name: str, tracks: list[dict[str, Any]]) -> str:
    lines = ["#EXTM3U"]
    safe_name = _clean_single_line(playlist_name)
    if safe_name:
        lines.append(f"#PLAYLIST:{safe_name}")
    for tr in tracks or []:
        fp = _clean_single_line(tr.get("file_path") or tr.get("path") or "")
        if not fp:
            continue
        raw_dur = tr.get("duration_sec") or tr.get("duration_seconds") or -1
        try:
            dur = max(0, int(round(float(raw_dur)))) if float(raw_dur) > 0 else -1
        except (TypeError, ValueError):
            dur = -1
        artist = _clean_single_line(tr.get("artist") or "Artista Desconhecido")
        title = _clean_single_line(tr.get("title") or Path(fp).stem)
        lines.append(f"#EXTINF:{dur},{artist} - {title}")
        lines.append(fp)
    return "\n".join(lines) + "\n"


def generate_pls_content(playlist_name: str, tracks: list[dict[str, Any]]) -> str:
    valid = [tr for tr in (tracks or []) if _clean_single_line(tr.get("file_path") or tr.get("path") or "")]
    lines = ["[playlist]"]
    safe_name = _clean_single_line(playlist_name)
    if safe_name:
        lines.append(f"X-PlaylistName={safe_name}")
    for idx, tr in enumerate(valid, start=1):
        fp = _clean_single_line(tr.get("file_path") or tr.get("path") or "")
        artist = _clean_single_line(tr.get("artist") or "Artista Desconhecido")
        title = _clean_single_line(tr.get("title") or Path(fp).stem)
        raw_dur = tr.get("duration_sec") or tr.get("duration_seconds") or -1
        try:
            dur = max(0, int(round(float(raw_dur)))) if float(raw_dur) > 0 else -1
        except (TypeError, ValueError):
            dur = -1
        lines.append(f"File{idx}={fp}")
        lines.append(f"Title{idx}={artist} - {title}")
        lines.append(f"Length{idx}={dur}")
    lines.append(f"NumberOfEntries={len(valid)}")
    lines.append("Version=2")
    return "\n".join(lines) + "\n"


def generate_itunes_xml_content(playlist_name: str, tracks: list[dict[str, Any]]) -> str:
    valid = [tr for tr in (tracks or []) if _clean_single_line(tr.get("file_path") or tr.get("path") or "")]
    safe_pl_name = xml_escape(_clean_single_line(playlist_name) or "Playlist Central Studio")

    track_entries: list[str] = []
    playlist_item_entries: list[str] = []

    for idx, tr in enumerate(valid, start=1):
        fp = _clean_single_line(tr.get("file_path") or tr.get("path") or "")
        title = xml_escape(_clean_single_line(tr.get("title") or Path(fp).stem))
        artist = xml_escape(_clean_single_line(tr.get("artist") or "Desconhecido"))
        album_artist = xml_escape(_clean_single_line(tr.get("album_artist") or tr.get("artist") or "Desconhecido"))
        album = xml_escape(_clean_single_line(tr.get("album") or "Singles"))
        genre = xml_escape(_clean_single_line(tr.get("genre") or ""))
        year_raw = _clean_single_line(tr.get("year") or "")[:4]
        year_int = int(year_raw) if year_raw.isdigit() else 0
        raw_dur = tr.get("duration_sec") or tr.get("duration_seconds") or 0
        try:
            total_ms = max(0, int(round(float(raw_dur) * 1000)))
        except (TypeError, ValueError):
            total_ms = 0
        loc_uri = xml_escape(_to_file_localhost_uri(fp))
        pid = f"{idx:016X}"

        fields = [
            f"<key>Track ID</key><integer>{idx}</integer>",
            f"<key>Name</key><string>{title}</string>",
            f"<key>Artist</key><string>{artist}</string>",
            f"<key>Album Artist</key><string>{album_artist}</string>",
            f"<key>Album</key><string>{album}</string>",
            f"<key>Kind</key><string>MPEG audio file</string>",
            f"<key>Track Type</key><string>File</string>",
            f"<key>Location</key><string>{loc_uri}</string>",
            f"<key>Persistent ID</key><string>{pid}</string>",
        ]
        if genre:
            fields.append(f"<key>Genre</key><string>{genre}</string>")
        if year_int > 0:
            fields.append(f"<key>Year</key><integer>{year_int}</integer>")
        if total_ms > 0:
            fields.append(f"<key>Total Time</key><integer>{total_ms}</integer>")

        inner = "\n".join(f"        {ln}" for ln in fields)
        track_entries.append(f"    <key>{idx}</key>\n    <dict>\n{inner}\n    </dict>")
        playlist_item_entries.append(f"        <dict><key>Track ID</key><integer>{idx}</integer></dict>")

    tracks_xml = "\n".join(track_entries)
    items_xml = "\n".join(playlist_item_entries)

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple Computer//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "  <key>Major Version</key><integer>1</integer>\n"
        "  <key>Minor Version</key><integer>1</integer>\n"
        "  <key>Application Version</key><string>Central Studio Pro 7.0</string>\n"
        "  <key>Features</key><integer>5</integer>\n"
        "  <key>Show Content Ratings</key><true/>\n"
        "  <key>Tracks</key>\n"
        "  <dict>\n"
        f"{tracks_xml}\n"
        "  </dict>\n"
        "  <key>Playlists</key>\n"
        "  <array>\n"
        "    <dict>\n"
        f"      <key>Name</key><string>{safe_pl_name}</string>\n"
        "      <key>Playlist ID</key><integer>1</integer>\n"
        "      <key>Playlist Persistent ID</key><string>0000000000000001</string>\n"
        "      <key>All Items</key><true/>\n"
        "      <key>Playlist Items</key>\n"
        "      <array>\n"
        f"{items_xml}\n"
        "      </array>\n"
        "    </dict>\n"
        "  </array>\n"
        "</dict>\n"
        "</plist>\n"
    )


def detect_itunes_auto_add_dir() -> Path | None:
    home = Path.home()
    candidates = [
        home / "Music" / "iTunes" / "iTunes Media" / "Adicionar Automaticamente ao iTunes",
        home / "Music" / "iTunes" / "iTunes Media" / "Automatically Add to iTunes",
        home / "Music" / "Apple Music" / "Media" / "Automatically Add to Music",
        home / "Music" / "Apple Music" / "Media" / "Adicionar Automaticamente ao Música",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return None


def save_playlist_file(
    library_root: str | Path,
    playlist_name: str,
    tracks: list[dict[str, Any]],
    fmt: str = "m3u8",
    copy_to_itunes: bool = False,
) -> dict[str, Any]:
    fmt_clean = (fmt or "m3u8").strip().lower().lstrip(".")
    if fmt_clean not in ("m3u8", "m3u", "xml", "pls"):
        return {"ok": False, "error": f"Formato de playlist inválido: {fmt}"}

    valid_tracks = [
        tr for tr in (tracks or []) if _clean_single_line(tr.get("file_path") or tr.get("path") or "")
    ]
    if not valid_tracks:
        return {"ok": False, "error": "Selecione pelo menos uma faixa válida para exportar a playlist."}

    safe_stem = sanitize_filename_component(playlist_name or "Playlist Central Studio", fallback="Playlist")
    playlists_dir = Path(library_root).resolve() / "Playlists"
    playlists_dir.mkdir(parents=True, exist_ok=True)
    out_file = playlists_dir / f"{safe_stem}.{fmt_clean}"

    if fmt_clean == "xml":
        content = generate_itunes_xml_content(playlist_name, valid_tracks)
    elif fmt_clean == "pls":
        content = generate_pls_content(playlist_name, valid_tracks)
    else:
        content = generate_m3u8_content(playlist_name, valid_tracks)

    out_file.write_text(content, encoding="utf-8")

    copied_to_itunes = 0
    itunes_dir = detect_itunes_auto_add_dir()
    if copy_to_itunes and itunes_dir:
        for tr in valid_tracks:
            src = Path(str(tr.get("file_path") or tr.get("path") or ""))
            if src.is_file():
                dst = itunes_dir / src.name
                if not dst.exists():
                    try:
                        shutil.copy2(src, dst)
                        copied_to_itunes += 1
                    except OSError:
                        pass

    return {
        "ok": True,
        "format": fmt_clean,
        "file_path": str(out_file),
        "file_name": out_file.name,
        "playlists_dir": str(playlists_dir),
        "track_count": len(valid_tracks),
        "itunes_detected": itunes_dir is not None,
        "itunes_dir": str(itunes_dir) if itunes_dir else "",
        "copied_to_itunes": copied_to_itunes,
    }
