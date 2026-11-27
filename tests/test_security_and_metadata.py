"""
Suíte de Testes Automatizados de Segurança, Sanitização, Enriquecimento, DSP (BPM/Key),
Watchlist SQLite, Exportação de Catálogo (CSV/JSON/HTML), Plex/Jellyfin Assets e Metadados.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audio_processor import (
    crop_cover_with_anchor,
    estimate_bpm_and_key_from_pcm,
    get_no_window_creationflags,
    organize_and_retag_local_folder,
    scan_library_for_duplicates,
)
from enrichment import smart_clean_title
from library_db import (
    AppSettingsManager,
    M3UTrackEntry,
    MediaHistoryDB,
    export_m3u8_playlist,
    write_media_server_assets,
)
from metadata_engine import (
    ChapterMarker,
    MediaMetadata,
    read_metadata_inspector,
    write_metadata,
)
from security import (
    RateLimiter,
    SecurityError,
    analyze_and_validate_url,
    build_safe_media_path,
    classify_extraction_error,
    process_and_crop_cover_art,
    sanitize_filename_component,
)


def _create_dummy_mp3(path: Path) -> None:
    mpeg_frame = b"\xff\xfb\x90\x00" + (b"\x00" * 413)
    path.write_bytes(mpeg_frame * 10)


class SecurityAndMetadataTestSuite(unittest.TestCase):
    def test_url_validation_and_search_query_classification(self) -> None:
        r_vid = analyze_and_validate_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertTrue(r_vid.is_valid)
        self.assertEqual(r_vid.kind, "video")

        r_pl = analyze_and_validate_url("https://www.youtube.com/playlist?list=PL1234567890ABCDEF")
        self.assertTrue(r_pl.is_valid)
        self.assertEqual(r_pl.kind, "playlist")

        r_art = analyze_and_validate_url("https://www.youtube.com/@Radiohead/releases")
        self.assertTrue(r_art.is_valid)
        self.assertEqual(r_art.kind, "artist")

        # Busca direta por texto habilitada
        r_search = analyze_and_validate_url("Daft Punk Veridis Quo", allow_search_query=True)
        self.assertTrue(r_search.is_valid)
        self.assertEqual(r_search.kind, "search")
        self.assertEqual(r_search.normalized_url, "ytsearch12:Daft Punk Veridis Quo")

        # Bloqueio de flags, path traversal em busca, esquemas perigosos e SSRF
        self.assertFalse(analyze_and_validate_url("--exec='calc.exe'", allow_search_query=True).is_valid)
        self.assertFalse(analyze_and_validate_url("../../etc/passwd", allow_search_query=True).is_valid)
        self.assertFalse(analyze_and_validate_url("file:///C:/Windows/System32/cmd.exe").is_valid)
        self.assertFalse(analyze_and_validate_url("javascript:alert(1)").is_valid)
        self.assertFalse(analyze_and_validate_url("http://127.0.0.1:8080/watch?v=1234567").is_valid)
        self.assertFalse(analyze_and_validate_url("https://192.168.1.1/watch?v=1234567").is_valid)

    def test_path_traversal_and_windows_reserved_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir).resolve()
            safe_path = build_safe_media_path(
                base_dir=root,
                album_artist="../../../Windows/System32",
                year="2026",
                album="..\\..\\etc\\passwd",
                track_number=1,
                title="CON:Faixa*Maliciosa?<script>|NUL\x00",
                ext="mp3",
            )
            self.assertTrue(safe_path.is_relative_to(root))
            self.assertEqual(sanitize_filename_component("CON"), "_CON")
            self.assertEqual(sanitize_filename_component("LPT1.mp3"), "_LPT1.mp3")

    def test_cover_art_validation_and_anchors(self) -> None:
        img = Image.new("RGB", (1280, 720), color=(37, 99, 235))
        buf = BytesIO()
        img.save(buf, format="PNG")
        raw = buf.getvalue()

        for anchor in ("center", "top_left", "bottom_right"):
            cropped_bytes = crop_cover_with_anchor(raw, anchor=anchor, target_size=600)
            with Image.open(BytesIO(cropped_bytes)) as out_img:
                self.assertEqual(out_img.size, (600, 600))
                self.assertEqual(out_img.format, "JPEG")

        with self.assertRaises(SecurityError):
            process_and_crop_cover_art(b"NOT_AN_IMAGE_PAYLOAD_1234567890")

    def test_smart_title_cleaner(self) -> None:
        cleaned = smart_clean_title(
            "Daft Punk - Instant Crush (Official Video) [4K] (feat. Julian Casablancas)",
            fallback_artist="DaftPunkVEVO",
        )
        self.assertEqual(cleaned.title, "Instant Crush")
        self.assertEqual(cleaned.artist, "Daft Punk feat. Julian Casablancas")

    def test_bpm_and_musical_key_dsp_estimator(self) -> None:
        sr = 11025
        duration = 10
        t = np.linspace(0, duration, sr * duration, endpoint=False)
        # Gera tom Lá Maior / Lá Menor (440 Hz + pulsos de 120 BPM = 2 Hz)
        carrier = np.sin(2 * np.pi * 440.0 * t)
        pulses = (np.sin(2 * np.pi * 2.0 * t) > 0.7).astype(np.float32)
        signal = ((carrier * 0.5 + carrier * pulses) * 16000).astype(np.int16)

        res = estimate_bpm_and_key_from_pcm(signal, sample_rate=sr)
        self.assertTrue(60 <= res.bpm <= 200)
        self.assertIn("A", res.musical_key)

    def test_sqlite_watchlist_catalog_export_and_plex_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db = MediaHistoryDB(db_path=tmp_path / "test_history.db")

            f1 = tmp_path / "Artista" / "(2026) Album" / "01 - Faixa A.mp3"
            f1.parent.mkdir(parents=True, exist_ok=True)
            f1.write_bytes(b"dummy")

            db.record_download(
                video_id="vid_001",
                title="Faixa A",
                artist="Artista",
                album="Album",
                file_path=f1,
                media_format="mp3",
                isrc="BRABC2600001",
            )

            # Watchlist
            db.add_to_watchlist("https://www.youtube.com/playlist?list=PL1234567890", "Rock Classics", "playlist")
            subs = db.list_watchlist()
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0].title, "Rock Classics")

            # Exportação de Catálogo (CSV, JSON, HTML)
            exported = db.export_catalog(tmp_path)
            self.assertTrue(exported["csv"].exists())
            self.assertTrue(exported["json"].exists())
            self.assertTrue(exported["html"].exists())
            self.assertIn("Faixa A", exported["html"].read_text(encoding="utf-8"))

            # Geração de Assets para Plex / Jellyfin / Kodi (cover.jpg, folder.jpg, album.nfo)
            assets = write_media_server_assets(
                album_dir=f1.parent,
                album_title="Album",
                album_artist="Artista",
                year="2026",
                genre="Rock",
                cover_bytes=b"\xff\xd8\xff\xe0dummyjpeg",
            )
            self.assertTrue((f1.parent / "cover.jpg").exists())
            self.assertTrue((f1.parent / "folder.jpg").exists())
            self.assertTrue((f1.parent / "album.nfo").exists())
            self.assertIn("<title>Album</title>", (f1.parent / "album.nfo").read_text(encoding="utf-8"))

            # Persistência settings.json
            cfg = AppSettingsManager(settings_path=tmp_path / "settings.json")
            cfg.save({"quality": "FLAC Lossless", "parallel_workers": "3 Workers"})
            loaded = cfg.load()
            self.assertEqual(loaded["quality"], "FLAC Lossless")

    def test_id3v24_full_metadata_with_bpm_key_and_lrc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            mp3_path = Path(tmp_dir) / "01 - Reckoner.mp3"
            _create_dummy_mp3(mp3_path)

            img = Image.new("RGB", (900, 600), color=(20, 120, 220))
            buf = BytesIO()
            img.save(buf, format="JPEG")
            square_cover = process_and_crop_cover_art(buf.getvalue(), target_size=800)

            meta = MediaMetadata(
                title="Reckoner",
                artist="Radiohead",
                album_artist="Radiohead",
                album="In Rainbows",
                track_number=7,
                track_total=10,
                release_date="2007-10-10",
                original_year="2007",
                genre="Alternative Rock",
                isrc="GBSTK0700007",
                bpm=104,
                initial_key="Em",
                explicit=True,
                cover_bytes=square_cover,
                synced_lyrics_lrc="[00:12.50] Reckoner",
                chapters=[ChapterMarker(title="Intro", start_ms=0, end_ms=45000)],
            )

            write_metadata(mp3_path, meta, write_lrc_sidecar=True)

            report = read_metadata_inspector(mp3_path)
            tags = report["tags"]
            self.assertEqual(tags["TIT2 (Título)"], "Reckoner")
            self.assertEqual(tags["TBPM (BPM)"], "104")
            self.assertEqual(tags["TKEY (Tom Musical)"], "Em")
            self.assertIn("Presente", tags["APIC (Capa 1:1)"])

    def test_no_window_flag_and_external_cd_retagger_and_deduplicator(self) -> None:
        # 1. Garante flag CREATE_NO_WINDOW no Windows para execução 100% oculta
        self.assertTrue(get_no_window_creationflags() > 0)

        with tempfile.TemporaryDirectory() as tmp_dir:
            lib_root = Path(tmp_dir) / "Biblioteca"
            # 2. Simula usuário copiando faixas de um CD externo para dentro da pasta do artista
            artist_cd_folder = lib_root / "Radiohead" / "In Rainbows"
            artist_cd_folder.mkdir(parents=True, exist_ok=True)

            cd_track_1 = artist_cd_folder / "01 - 15 Step (Official Audio).mp3"
            _create_dummy_mp3(cd_track_1)

            organized = organize_and_retag_local_folder(
                source_folder=artist_cd_folder,
                target_library_root=lib_root,
                ffmpeg_path=None,
                use_online_catalog=False,
                fetch_lrc=False,
                write_plex_assets=True,
            )
            self.assertEqual(len(organized), 1)
            new_file = organized[0]
            self.assertTrue(new_file.exists())
            rep = read_metadata_inspector(new_file)
            self.assertEqual(rep["tags"]["TIT2 (Título)"], "15 Step")
            self.assertEqual(rep["tags"]["TPE1 (Artista da Faixa)"], "Radiohead")
            self.assertEqual(rep["tags"]["TALB (Álbum)"], "In Rainbows")

            # 3. Testa Detector de Duplicatas Acústicas / Hash / ISRC e limpeza segura
            dup_copy = artist_cd_folder / "Copia_Duplicada_15_Step.mp3"
            dup_copy.write_bytes(new_file.read_bytes())

            groups, reclaim_bytes = scan_library_for_duplicates(lib_root, remove_duplicates=False)
            self.assertEqual(len(groups), 1)
            self.assertTrue(reclaim_bytes > 0)

            # Executa limpeza automática mantendo o arquivo principal
            scan_library_for_duplicates(lib_root, remove_duplicates=True)
            groups_after, _ = scan_library_for_duplicates(lib_root, remove_duplicates=False)
            self.assertEqual(len(groups_after), 0)
            self.assertEqual(
                len([p for p in lib_root.rglob("*.mp3")]),
                1,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
