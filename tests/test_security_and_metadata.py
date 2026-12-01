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
    camelot_from_musical_key,
    crop_cover_with_anchor,
    estimate_bpm_and_key_from_pcm,
    generate_cue_sheet,
    get_no_window_creationflags,
    organize_and_retag_local_folder,
    parse_timecode_to_seconds,
    scan_library_for_duplicates,
)
from diagnostics import run_system_diagnostics
from studio_backend import LocalStudioMediaServer, StudioCoreController
from enrichment import smart_clean_title
from library_db import (
    AppSettingsManager,
    M3UTrackEntry,
    MediaHistoryDB,
    export_m3u8_playlist,
    write_media_server_assets,
)
from library_organizer import (
    apply_staging_proposal,
    audit_library_curation_issues,
    build_custom_unified_album,
    detect_origin,
    extract_existing_file_metadata,
    normalize_primary_genre,
    scan_unorganized_files,
)
from metadata_engine import (
    ChapterMarker,
    MediaMetadata,
    read_metadata_inspector,
    write_metadata,
)
from mini_player import get_lyric_at_timestamp, load_lyrics_for_media, parse_lrc_content
from security import (
    RateLimiter,
    SecurityError,
    analyze_and_validate_url,
    build_safe_media_path,
    classify_extraction_error,
    process_and_crop_cover_art,
    sanitize_filename_component,
    validate_proxy_url,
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

    def test_mini_player_lrc_karaoke_and_light_themes(self) -> None:
        # 1. Valida parser .LRC e busca de verso sincronizado por milissegundos
        raw_lrc = "[00:05.00] Primeira linha\n[00:12.50] Segunda linha cantada\n[00:20.00] Terceira linha"
        parsed = parse_lrc_content(raw_lrc)
        self.assertEqual(len(parsed), 3)

        before = get_lyric_at_timestamp(parsed, [], position_ms=1000)
        self.assertTrue(before.is_synced)
        self.assertEqual(before.next_line, "Primeira linha")

        mid = get_lyric_at_timestamp(parsed, [], position_ms=14000)
        self.assertIn("Segunda linha cantada", mid.current_line)
        self.assertEqual(mid.previous_line, "Primeira linha")
        self.assertEqual(mid.next_line, "Terceira linha")

        # 3. Valida leitura automática de arquivo .lrc lateral
        with tempfile.TemporaryDirectory() as tmp_dir:
            mp3_p = Path(tmp_dir) / "Faixa.mp3"
            _create_dummy_mp3(mp3_p)
            mp3_p.with_suffix(".lrc").write_text(raw_lrc, encoding="utf-8")
            synced, plain = load_lyrics_for_media(mp3_p)
            self.assertEqual(len(synced), 3)
            self.assertEqual(len(plain), 0)

    def test_studio_pro_camelot_cue_analytics_integrity_and_streaming_server(self) -> None:
        import urllib.error
        import urllib.request

        # 1. Camelot Wheel & Clip Timecode Parser
        self.assertEqual(camelot_from_musical_key("Am"), "8A")
        self.assertEqual(camelot_from_musical_key("F#m"), "11A")
        self.assertEqual(camelot_from_musical_key("C"), "8B")
        self.assertEqual(parse_timecode_to_seconds("01:30"), 90.0)
        self.assertIsNone(parse_timecode_to_seconds("invalid"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            mp3_p = tmp_p / "Album_Completo.mp3"
            _create_dummy_mp3(mp3_p)

            # 2. Geração de .CUE Sheet para Gapless Playback
            meta = MediaMetadata(title="Live Set", artist="Daft Punk", album="Alive 2007", genre="Electronic", release_date="2007")
            cue_file = generate_cue_sheet(
                mp3_p,
                meta,
                [
                    ChapterMarker("Robot Rock", 0, 180000),
                    ChapterMarker("Around the World", 180000, 360000),
                ],
            )
            self.assertIsNotNone(cue_file)
            self.assertTrue(cue_file.exists())
            self.assertIn('TITLE "Around the World"', cue_file.read_text(encoding="utf-8"))

            # 3. SQLite WAL Persistent Queue, Analytics & SHA-256 Integrity Verification
            db = MediaHistoryDB(db_path=tmp_p / "pro.db")
            db.record_download("v100", "Robot Rock", "Daft Punk", "Alive 2007", mp3_p, "mp3", isrc="FRZ010700100")
            analytics = db.get_library_analytics()
            self.assertEqual(analytics["total_tracks"], 1)
            self.assertEqual(analytics["health_score"], 80)  # 60% arquivo presente + 20% ISRC

            integrity = db.verify_library_integrity()
            self.assertEqual(integrity["intact"], 1)
            self.assertEqual(len(integrity["corrupted"]), 0)

            db.save_persistent_queue([{"item_id": "q1", "title": "Track 1", "uploader": "Artist", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}])
            self.assertEqual(len(db.load_pending_queue()), 1)

            # 4. Diagnóstico do Sistema
            diag = run_system_diagnostics(ffmpeg_path=None, library_dir=tmp_p, db_path=db.db_path, check_network=False)
            self.assertGreaterEqual(len(diag["checks"]), 4)

            # 5. Servidor Local Seguro de Streaming HTTP 206 Byte-Range + Bloqueio sem Token
            ui_dir = Path(__file__).resolve().parent.parent / "ui"
            srv = LocalStudioMediaServer(ui_dir=ui_dir)
            index_url = srv.start()
            try:
                with urllib.request.urlopen(index_url, timeout=4) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
                    self.assertIn("script-src 'self'", resp.headers.get("Content-Security-Policy") or "")
                    self.assertIn(b"Central Studio", resp.read())

                stream_url = srv.register_media_file(mp3_p, is_audio_stream=True)
                # Registrar o mesmo caminho reutiliza o mesmo media_id sem inflar _allowed_files
                self.assertEqual(stream_url, srv.register_media_file(mp3_p, is_audio_stream=True))
                self.assertEqual(len(srv._allowed_files), 1)
                req = urllib.request.Request(stream_url, headers={"Range": "bytes=0-99"})
                with urllib.request.urlopen(req, timeout=4) as s_resp:
                    self.assertEqual(s_resp.status, 206)
                    self.assertEqual(len(s_resp.read()), 100)

                # Range fora do limite -> HTTP 416 Range Not Satisfiable
                bad_range_req = urllib.request.Request(stream_url, headers={"Range": "bytes=9999999-99999999"})
                with self.assertRaises(urllib.error.HTTPError) as ctx_416:
                    urllib.request.urlopen(bad_range_req, timeout=4)
                self.assertEqual(ctx_416.exception.code, 416)

                # Sem token válido -> HTTP 403 Forbidden
                bad_url = stream_url.split("?token=")[0] + "?token=INVALID_ATTACK_TOKEN"
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_url, timeout=4)
                self.assertEqual(ctx.exception.code, 403)
            finally:
                srv.shutdown()

    def test_nacional_internacional_genre_hierarchy_and_custom_album_builder(self) -> None:
        from dataclasses import asdict

        # 1. Classificador Nacional vs Internacional e Normalização de Gêneros
        self.assertEqual(detect_origin("Legião Urbana", "Tempo Perdido"), "Nacional")
        self.assertEqual(detect_origin("Artista X", "Faixa Y", isrc="BRSME2600001"), "Nacional")
        self.assertEqual(detect_origin("Daft Punk", "Veridis Quo", isrc="FRZ010100010"), "Internacional")
        self.assertEqual(detect_origin("Jorge & Mateus", "Amo Noite e Dia", genre="Sertanejo Universitário"), "Nacional")

        self.assertEqual(normalize_primary_genre("Alternative Rock"), "Alternative Rock")
        self.assertEqual(normalize_primary_genre("Indie Rock"), "Indie Rock")
        self.assertEqual(normalize_primary_genre("Sertanejo Universitário"), "Sertanejo")

        with tempfile.TemporaryDirectory() as tmp_dir:
            lib_root = Path(tmp_dir) / "Biblioteca"
            db = MediaHistoryDB(db_path=Path(tmp_dir) / "mgr.db")

            # 2. Música avulsa colocada fora do padrão -> Staging Antes/Depois -> Nacional/Gênero/Artista/(Ano) Álbum
            inbox_dir = lib_root / "_Para_Organizar"
            inbox_dir.mkdir(parents=True, exist_ok=True)
            loose_mp3 = inbox_dir / "Legião Urbana - Pais e Filhos.mp3"
            _create_dummy_mp3(loose_mp3)
            write_metadata(
                loose_mp3,
                MediaMetadata(
                    title="Pais e Filhos",
                    artist="Legião Urbana",
                    album_artist="Legião Urbana",
                    album="As Quatro Estações",
                    release_date="1989",
                    genre="Alternative Rock",
                ),
            )

            proposals = scan_unorganized_files(
                lib_root,
                lookup_online=False,
                normalize_genres=True,
                folder_template="nacional_genero_artista_album",
            )
            self.assertEqual(len(proposals), 1)
            prop = proposals[0]
            self.assertEqual(prop.origin, "Nacional")
            self.assertEqual(prop.genre, "Alternative Rock")

            organized_path = apply_staging_proposal(
                asdict(prop),
                library_root=lib_root,
                history_db=db,
                fetch_lrc=False,
                folder_template="nacional_genero_artista_album",
            )
            self.assertIsNotNone(organized_path)
            rel_parts = organized_path.relative_to(lib_root).parts
            self.assertEqual(rel_parts[0], "Nacional")
            self.assertEqual(rel_parts[1], "Alternative Rock")
            self.assertEqual(rel_parts[2], "Legião Urbana")
            self.assertEqual(rel_parts[3], "(1989) As Quatro Estações")

            # 3. Segunda música em outro álbum separado do mesmo artista
            second_mp3 = inbox_dir / "02 - Tempo Perdido.mp3"
            _create_dummy_mp3(second_mp3)
            write_metadata(
                second_mp3,
                MediaMetadata(
                    title="Tempo Perdido",
                    artist="Legião Urbana",
                    album_artist="Legião Urbana",
                    album="Dois",
                    release_date="1986",
                    genre="Rock",
                ),
            )

            # 4. Montador de Álbum Personalizado: junta as 2 faixas de álbuns diferentes,
            #    renomeia os títulos, aplica nova capa 1:1 a ambas e cria o novo álbum!
            new_cover_img = Image.new("RGB", (1000, 700), color=(220, 40, 60))
            cov_buf = BytesIO()
            new_cover_img.save(cov_buf, format="JPEG")

            album_tracks = build_custom_unified_album(
                library_root=lib_root,
                history_db=db,
                tracks_spec=[
                    {"file_path": str(second_mp3), "new_title": "Tempo Perdido (Clássico)", "artist": "Legião Urbana"},
                    {"file_path": str(organized_path), "new_title": "Pais e Filhos (Remaster)", "artist": "Legião Urbana"},
                ],
                album_name="Melhores da Legião",
                album_artist="Legião Urbana",
                origin="Nacional",
                genre="Rock",
                year="2026",
                custom_cover_bytes=cov_buf.getvalue(),
                folder_template="nacional_genero_artista_album",
            )
            self.assertEqual(len(album_tracks), 2)

            # Confirma estrutura exata: Nacional / Rock / Legião Urbana / (2026) Melhores da Legião / 01 - ...
            p1_parts = album_tracks[0].relative_to(lib_root).parts
            self.assertEqual(
                p1_parts[:4],
                ("Nacional", "Rock", "Legião Urbana", "(2026) Melhores da Legião"),
            )
            self.assertEqual(p1_parts[4], "01 - Tempo Perdido (Clássico).mp3")

            # Confirma que título renomeado, novo álbum, numeração 1/2 e nova capa 1:1 foram gravados nas tags!
            t1_tags = extract_existing_file_metadata(album_tracks[0])
            self.assertEqual(t1_tags.title, "Tempo Perdido (Clássico)")
            self.assertEqual(t1_tags.album, "Melhores da Legião")
            self.assertEqual(t1_tags.track_number, 1)
            self.assertEqual(t1_tags.track_total, 2)
            self.assertTrue(t1_tags.has_cover)
            self.assertFalse((album_tracks[0].parent / "cover.jpg").exists())

            # Confirma que a pasta antiga '(1989) As Quatro Estações' foi limpa automaticamente ao ficar vazia
            self.assertFalse(organized_path.parent.exists())

            # 5. Auditoria de Curadoria (deve ter 0 arquivos fora da estrutura padrão agora)
            audit = audit_library_curation_issues(lib_root, folder_template="nacional_genero_artista_album")
            self.assertEqual(audit["counts"]["outside_structure"], 0)

    def test_proxy_validation_and_csp_no_inline_handlers(self) -> None:
        import re

        self.assertEqual(validate_proxy_url(""), "")
        self.assertEqual(validate_proxy_url("http://127.0.0.1:8888"), "http://127.0.0.1:8888")
        self.assertEqual(validate_proxy_url("socks5://proxy.example.com:1080"), "socks5://proxy.example.com:1080")

        for bad_proxy in ("ftp://bad.host:21", "--proxy-flag", "http://127.0.0.1:99999", "http://"):
            with self.assertRaises(SecurityError):
                validate_proxy_url(bad_proxy)

        ui_root = Path(__file__).resolve().parent.parent / "ui"
        html_txt = (ui_root / "index.html").read_text(encoding="utf-8")
        js_txt = (ui_root / "app.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon(?:click|change|input|focus|keydown|contextmenu|load)\s*=", html_txt, re.I))
        self.assertNotIn('onclick="App.', js_txt)

    def test_mobile_first_responsive_invariants(self) -> None:
        ui_root = Path(__file__).resolve().parent.parent / "ui"
        html_txt = (ui_root / "index.html").read_text(encoding="utf-8")
        css_txt = (ui_root / "styles.css").read_text(encoding="utf-8")

        self.assertIn("viewport-fit=cover", html_txt)
        for token in (
            "@media (min-width: 376px)",
            "@media (min-width: 768px)",
            "@media (min-width: 1025px)",
            "@media (min-width: 1441px)",
            "clamp(",
            "env(safe-area-inset-bottom)",
        ):
            self.assertIn(token, css_txt, f"Missing responsive invariant token: {token}")

    def test_tridimensional_audit_hardening_and_a11y_invariants(self) -> None:
        import re
        from media_server import LocalStudioMediaServer as DirectMediaServer

        self.assertIs(LocalStudioMediaServer, DirectMediaServer)

        with tempfile.TemporaryDirectory() as tmp_dir:
            db = MediaHistoryDB(db_path=Path(tmp_dir) / "audit_idx.db")
            with db._connect() as conn:
                idx_names = {
                    r["name"]
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
                }
                for expected_idx in (
                    "idx_history_isrc",
                    "idx_history_file_path",
                    "idx_history_needs_review",
                    "idx_history_sha256",
                    "idx_history_downloaded_at",
                ):
                    self.assertIn(expected_idx, idx_names)

            f1 = Path(tmp_dir) / "a.mp3"
            f2 = Path(tmp_dir) / "b.mp3"
            _create_dummy_mp3(f1)
            _create_dummy_mp3(f2)
            db.record_download("v1", "A", "Art", "Alb", f1, "mp3", source_origin="external", needs_review=True)
            db.record_download("v2", "B", "Art", "Alb", f2, "mp3", source_origin="app", needs_review=False)
            self.assertEqual(db.get_snapshot_counts(), (2, 1))

            ctrl = StudioCoreController()
            ctrl._legacy_info_cache = {"has_legacy": True, "legacy_path": "X", "file_count": 7}
            ctrl._legacy_info_cache_ts = 1e18
            cached = ctrl.get_legacy_downloads_info()
            self.assertEqual(cached["file_count"], 7)
            fresh = ctrl.get_legacy_downloads_info(force=True)
            self.assertIn("has_legacy", fresh)

        ui_root = Path(__file__).resolve().parent.parent / "ui"
        html_txt = (ui_root / "index.html").read_text(encoding="utf-8")
        css_txt = (ui_root / "styles.css").read_text(encoding="utf-8")
        js_txt = (ui_root / "app.js").read_text(encoding="utf-8")
        a11y_txt = (ui_root / "a11y.js").read_text(encoding="utf-8")

        self.assertIn('class="skip-link"', html_txt)
        self.assertIn('aria-current="page"', html_txt)
        self.assertIn('id="meta-theme-color"', html_txt)
        self.assertIn('<script src="a11y.js"></script>', html_txt)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css_txt)
        self.assertIn("StudioA11y", a11y_txt)
        self.assertIn("trapFocus", js_txt)
        self.assertIn("clearScopeRefs", js_txt)
        self.assertIsNone(re.search(r"\bon(?:click|change|input|focus|keydown|contextmenu|load)\s*=", a11y_txt, re.I))


if __name__ == "__main__":
    unittest.main(verbosity=2)
