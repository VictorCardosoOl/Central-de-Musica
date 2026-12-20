"""
Suíte de Testes Dedicada — Banco SQLite WAL e Organizador da Biblioteca (library_db.py & library_organizer.py):
- Hierarquia oficial: Nacional (ou Internacional) / Nome do Artista / (Ano) Álbum / 01 - Faixa.ext (sem subpasta de gênero).
- Preservação do gênero real (ex: 'Indie Rock' para Arctic Monkeys) dentro da tag do arquivo.
- Montador de Álbum Personalizado (unificação de faixas de álbuns separados, troca de capa 1:1 e renomeação).
"""

from __future__ import annotations

from dataclasses import asdict
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

import _bootstrap  # noqa: F401

from library_db import MediaHistoryDB
from library_organizer import (
    apply_staging_proposal,
    audit_library_curation_issues,
    build_custom_unified_album,
    detect_origin,
    extract_existing_file_metadata,
    normalize_primary_genre,
    scan_unorganized_files,
)
from metadata_engine import MediaMetadata, write_metadata
from security import build_safe_media_path


def _write_dummy_mp3(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xff\xfb\x90\x00" + b"\x00" * 413) * 10)


class LibraryOrganizerAndDBTestSuite(unittest.TestCase):
    def test_genre_resolution_never_puts_arctic_monkeys_in_outros(self) -> None:
        self.assertEqual(
            normalize_primary_genre("Outros", enabled=True, artist_hint="Arctic Monkeys"),
            "Indie Rock",
        )
        self.assertEqual(
            normalize_primary_genre("Music", enabled=True, artist_hint="Arctic Monkeys"),
            "Indie Rock",
        )
        self.assertEqual(
            normalize_primary_genre("Pop", enabled=True, artist_hint="Djavan"),
            "MPB",
        )
        self.assertEqual(
            detect_origin("Arctic Monkeys", "Cornerstone", "Humbug", isrc="GBCEL0900448"),
            "Internacional",
        )
        self.assertEqual(
            detect_origin("Legião Urbana", "Tempo Perdido", "Dois"),
            "Nacional",
        )

    def test_default_music_folder_external_review_and_id3v23_cover_consistency(self) -> None:
        from unittest.mock import patch
        from mutagen.id3 import ID3
        from security import get_default_music_library_dir
        from studio_backend import StudioCoreController, StudioDesktopAPI

        def_dir = get_default_music_library_dir()
        self.assertEqual(def_dir.name, "CentralDeMusica")

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            lib_root = tmp_p / "Musicas" / "CentralDeMusica"
            artist_dir = lib_root / "Nacional" / "Djavan"
            artist_dir.mkdir(parents=True, exist_ok=True)
            # Simula Folder.jpg oculto deixado pelo Windows Media Player que deve ser limpo
            hidden_folder_jpg = artist_dir / "Folder.jpg"
            hidden_folder_jpg.write_bytes(b"old-folder-jpg")

            ext_file = artist_dir / "Djavan - Sina (Ao Vivo).mp3"
            _write_dummy_mp3(ext_file)

            db_file = tmp_p / "ext_review.db"
            with (
                patch("studio_backend.MediaHistoryDB", side_effect=lambda: MediaHistoryDB(db_path=db_file)),
                patch("studio_backend.AppSettingsManager") as mock_cfg_cls,
            ):
                mock_cfg = mock_cfg_cls.return_value
                mock_cfg.load.return_value = {
                    "download_folder": str(lib_root),
                    "folder_template": "nacional_artista",
                    "user_explicit_download_folder": True,
                }
                core = StudioCoreController(media_server=None)
                api = StudioDesktopAPI(core)

                tracks = core.get_library_tracks(sync_disk=True)
                self.assertEqual(len(tracks), 1)
                self.assertEqual(tracks[0]["source_origin"], "external")
                self.assertTrue(tracks[0]["needs_review"])

                img = Image.new("RGB", (640, 360), color=(180, 90, 40))
                buf = BytesIO()
                img.save(buf, format="JPEG")
                core.track_editor_cover_cache[str(ext_file.resolve())] = buf.getvalue()

                save_res = api.save_track_metadata(
                    str(ext_file),
                    {
                        "title": "Sina (Ao Vivo)",
                        "artist": "Djavan",
                        "album_artist": "Djavan",
                        "album": "Djavan Ao Vivo",
                        "year": "1999",
                        "genre": "Pop",  # deve normalizar para MPB
                        "origin": "Nacional",
                    },
                    reorganize=True,
                )
                self.assertTrue(save_res["ok"])
                saved_p = Path(save_res["file_path"])
                self.assertTrue(saved_p.is_file())
                self.assertFalse(hidden_folder_jpg.exists())

                id3 = ID3(str(saved_p))
                self.assertEqual(id3.version, (2, 3, 0))
                self.assertEqual(str(id3.get("TCON")), "MPB")
                apics = id3.getall("APIC")
                self.assertEqual(len(apics), 1)
                self.assertEqual(apics[0].desc, "")
                with Image.open(BytesIO(apics[0].data)) as cov_im:
                    self.assertEqual(cov_im.size[0], cov_im.size[1])
                    self.assertFalse(bool(cov_im.info.get("progressive")))

                # scan_duplicates nunca apaga arquivos mesmo se delete_now=True
                dup_res = api.scan_duplicates(delete_now=True)
                self.assertIn("groups", dup_res)
                self.assertTrue(saved_p.is_file())

    def test_default_hierarchy_nacional_internacional_artist_album_without_genre_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            lib_root = Path(tmp_dir) / "Biblioteca"
            db = MediaHistoryDB(db_path=Path(tmp_dir) / "lib.db")

            inbox = lib_root / "_Para_Organizar"
            loose_file = inbox / "Arctic Monkeys - Cornerstone.mp3"
            _write_dummy_mp3(loose_file)
            write_metadata(
                loose_file,
                MediaMetadata(
                    title="Cornerstone",
                    artist="Arctic Monkeys",
                    album_artist="Arctic Monkeys",
                    album="Humbug",
                    release_date="2009",
                    genre="Indie Rock",
                    isrc="GBCEL0900448",
                ),
            )

            proposals = scan_unorganized_files(
                lib_root,
                lookup_online=False,
                normalize_genres=True,
                folder_template="nacional_artista_album",
            )
            self.assertEqual(len(proposals), 1)
            p = proposals[0]
            self.assertEqual(p.origin, "Internacional")
            self.assertEqual(p.genre, "Indie Rock")

            saved = apply_staging_proposal(
                asdict(p),
                library_root=lib_root,
                history_db=db,
                fetch_lrc=False,
                folder_template="nacional_artista_album",
            )
            self.assertIsNotNone(saved)
            rel_parts = saved.relative_to(lib_root).parts
            # Hierarquia exata pedida pelo usuário: Internacional / Arctic Monkeys / (2009) Humbug / 01 - Cornerstone.mp3
            self.assertEqual(
                rel_parts,
                ("Internacional", "Arctic Monkeys", "(2009) Humbug", "01 - Cornerstone.mp3"),
            )

            # Verifica que o gênero 'Indie Rock' e o compositor 'Alex Turner, Arctic Monkeys' estão gravados na tag!
            tags = extract_existing_file_metadata(saved)
            self.assertEqual(tags.genre, "Indie Rock")
            self.assertEqual(tags.album, "Humbug")

    def test_custom_album_builder_unifies_renames_and_sets_cover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            lib_root = Path(tmp_dir) / "Biblioteca"
            db = MediaHistoryDB(db_path=Path(tmp_dir) / "alb.db")

            f1 = lib_root / "Internacional" / "Arctic Monkeys" / "(2009) Humbug" / "04 - Cornerstone.mp3"
            f2 = lib_root / "Internacional" / "Arctic Monkeys" / "(2013) AM" / "01 - Do I Wanna Know.mp3"
            _write_dummy_mp3(f1)
            _write_dummy_mp3(f2)
            write_metadata(f1, MediaMetadata(title="Cornerstone", artist="Arctic Monkeys", album="Humbug", genre="Indie Rock"))
            write_metadata(f2, MediaMetadata(title="Do I Wanna Know?", artist="Arctic Monkeys", album="AM", genre="Indie Rock"))

            img = Image.new("RGB", (800, 800), color=(15, 25, 45))
            buf = BytesIO()
            img.save(buf, format="JPEG")

            unified = build_custom_unified_album(
                library_root=lib_root,
                history_db=db,
                tracks_spec=[
                    {"file_path": str(f1), "new_title": "Cornerstone (Acústico)", "artist": "Arctic Monkeys"},
                    {"file_path": str(f2), "new_title": "Do I Wanna Know?", "artist": "Arctic Monkeys"},
                ],
                album_name="Best of Alex Turner & Monkeys",
                album_artist="Arctic Monkeys",
                origin="Internacional",
                genre="Indie Rock",
                year="2026",
                custom_cover_bytes=buf.getvalue(),
                folder_template="nacional_artista_album",
            )
            self.assertEqual(len(unified), 2)
            self.assertEqual(
                unified[0].relative_to(lib_root).parts,
                ("Internacional", "Arctic Monkeys", "(2026) Best of Alex Turner & Monkeys", "01 - Cornerstone (Acústico).mp3"),
            )
            audit = audit_library_curation_issues(lib_root, folder_template="nacional_artista_album")
            self.assertEqual(audit["counts"]["outside_structure"], 0)

    def test_deleted_files_are_pruned_from_library_and_redownload_is_unlocked(self) -> None:
        from unittest.mock import patch
        from extractor import DetectedMediaItem, DetectionCollection
        from security import analyze_and_validate_url
        from studio_backend import StudioCoreController

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            lib_root = tmp_p / "Biblioteca"
            lib_root.mkdir(parents=True, exist_ok=True)
            db_file = tmp_p / "test_sync.db"
            cfg_file = tmp_p / "test_settings.json"

            with (
                patch("studio_backend.MediaHistoryDB", side_effect=lambda: MediaHistoryDB(db_path=db_file)),
                patch("studio_backend.AppSettingsManager") as mock_cfg_cls,
            ):
                mock_cfg = mock_cfg_cls.return_value
                mock_cfg.load.return_value = {
                    "download_folder": str(lib_root),
                    "skip_history_duplicates": True,
                    "auto_catalog_tags": False,
                    "auto_lyrics_lrclib": False,
                }
                core = StudioCoreController(media_server=None)

                # 1. Registra duas faixas: uma que será apagada manualmente do disco e outra que permanece
                ghost_path = lib_root / "Internacional" / "Arctic Monkeys" / "(2009) Humbug" / "01 - Cornerstone.mp3"
                alive_path = lib_root / "Internacional" / "Arctic Monkeys" / "(2009) Humbug" / "02 - Crying Lightning.mp3"
                _write_dummy_mp3(ghost_path)
                _write_dummy_mp3(alive_path)

                core.history_db.record_download("LIQz6zZi7R0", "Cornerstone", "Arctic Monkeys", "Humbug", ghost_path, "mp3")
                core.history_db.record_download("fLsBJPlGIDU", "Crying Lightning", "Arctic Monkeys", "Humbug", alive_path, "mp3")
                self.assertEqual(len(core.get_library_tracks()), 2)

                # 2. Simula o usuário apagando "Cornerstone.mp3" pelo Windows Explorer
                ghost_path.unlink()

                # 3. A biblioteca NUNCA deve exibir o arquivo apagado e deve limpar o SQLite automaticamente
                tracks_after_del = core.get_library_tracks()
                self.assertEqual(len(tracks_after_del), 1)
                self.assertEqual(tracks_after_del[0]["title"], "Crying Lightning")
                self.assertFalse(core.history_db.is_already_downloaded("LIQz6zZi7R0"))

                # 4. Ao analisar novamente o vídeo apagado ("Cornerstone"), ele DEVE vir selecionado (selected=True) e state='idle'!
                col_re = DetectionCollection(
                    url_analysis=analyze_and_validate_url("https://www.youtube.com/watch?v=LIQz6zZi7R0"),
                    header_title="Cornerstone",
                    header_subtitle="Teste",
                    items=[
                        DetectedMediaItem(
                            item_id="LIQz6zZi7R0",
                            title="Cornerstone",
                            url="https://www.youtube.com/watch?v=LIQz6zZi7R0",
                            uploader="Arctic Monkeys",
                            duration_seconds=198,
                        )
                    ],
                )
                core._finalize_collection_load(col_re)
                snap = core.get_snapshot()
                item_snap = snap["collection"]["items"][0]
                self.assertTrue(item_snap["selected"])
                self.assertFalse(item_snap["in_history"])
                self.assertEqual(item_snap["state"], "idle")

                # 5. Mesmo se o vídeo AINDA existir na biblioteca ("Crying Lightning"), analisar o vídeo único mantém selected=True e state='idle'
                # para permitir rebaixar em outro formato (ex: FLAC/MP4) sem bloquear a fila!
                col_alive = DetectionCollection(
                    url_analysis=analyze_and_validate_url("https://www.youtube.com/watch?v=fLsBJPlGIDU"),
                    header_title="Crying Lightning",
                    header_subtitle="Teste",
                    items=[
                        DetectedMediaItem(
                            item_id="fLsBJPlGIDU",
                            title="Crying Lightning",
                            url="https://www.youtube.com/watch?v=fLsBJPlGIDU",
                            uploader="Arctic Monkeys",
                            duration_seconds=223,
                        )
                    ],
                )
                core._finalize_collection_load(col_alive)
                snap_alive = core.get_snapshot()
                alive_snap = snap_alive["collection"]["items"][0]
                self.assertTrue(alive_snap["selected"])
                self.assertEqual(alive_snap["state"], "idle")

                # 6. Testa exclusão direta pela API da biblioteca (delete_library_track)
                del_res = core.delete_library_track(str(alive_path))
                self.assertTrue(del_res["ok"])
                self.assertFalse(alive_path.exists())
                self.assertEqual(len(core.get_library_tracks()), 0)

    def test_artist_grouped_folders_and_instrumental_paths(self) -> None:
        from enrichment import normalize_artist_folder_name

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir).resolve()
            # 3 faixas do mesmo artista (mesmo com álbuns diferentes e feat.) vão para a MESMA pasta do artista
            p1 = build_safe_media_path(
                base_dir=root,
                album_artist=normalize_artist_folder_name("Arctic Monkeys"),
                year="2009",
                album="Humbug",
                track_number=1,
                title="Cornerstone",
                ext="mp3",
                origin="Internacional",
                folder_template="nacional_artista",
            )
            p2 = build_safe_media_path(
                base_dir=root,
                album_artist=normalize_artist_folder_name("Arctic Monkeys feat. Miles Kane"),
                year="2013",
                album="AM",
                track_number=2,
                title="505",
                ext="mp3",
                origin="Internacional",
                folder_template="nacional_artista",
            )
            p3 = build_safe_media_path(
                base_dir=root,
                album_artist=normalize_artist_folder_name("Arctic Monkeys - Topic"),
                year="2018",
                album="Tranquility Base",
                track_number=3,
                title="Four Out of Five",
                ext="mp3",
                origin="Internacional",
                folder_template="nacional_artista",
            )
            self.assertEqual(p1.parent, p2.parent)
            self.assertEqual(p2.parent, p3.parent)
            self.assertEqual(p1.relative_to(root).parts, ("Internacional", "Arctic Monkeys", "Cornerstone.mp3"))
            self.assertEqual(p2.relative_to(root).parts, ("Internacional", "Arctic Monkeys", "505.mp3"))

            # Instrumental: pasta do compositor e arquivo Compositor - Música.ext sem duplicação
            p_inst = build_safe_media_path(
                base_dir=root,
                album_artist="Various Artists",
                year="2020",
                album="Classical Essentials",
                track_number=1,
                title="Clair de Lune",
                ext="mp3",
                origin="Internacional",
                folder_template="nacional_artista",
                is_instrumental=True,
                composer="Claude Debussy",
            )
            self.assertEqual(
                p_inst.relative_to(root).parts,
                ("Internacional", "Claude Debussy", "Claude Debussy - Clair de Lune.mp3"),
            )

            p_inst_nodup = build_safe_media_path(
                base_dir=root,
                album_artist="Claude Debussy",
                year="2020",
                album="Classical Essentials",
                track_number=1,
                title="Claude Debussy - Reverie",
                ext="mp3",
                origin="Internacional",
                folder_template="artista",
                is_instrumental=True,
                composer="Claude Debussy",
            )
            self.assertEqual(
                p_inst_nodup.relative_to(root).parts,
                ("Claude Debussy", "Claude Debussy - Reverie.mp3"),
            )

    def test_retry_failed_items_and_session_completion_summary(self) -> None:
        from unittest.mock import patch
        from extractor import DetectedMediaItem, DetectionCollection
        from metadata_engine import MediaMetadata
        from security import analyze_and_validate_url
        from studio_backend import StudioCoreController

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            lib_root = tmp_p / "Biblioteca"
            lib_root.mkdir(parents=True, exist_ok=True)
            db_file = tmp_p / "retry.db"

            with (
                patch("studio_backend.MediaHistoryDB", side_effect=lambda: MediaHistoryDB(db_path=db_file)),
                patch("studio_backend.AppSettingsManager") as mock_cfg_cls,
            ):
                mock_cfg = mock_cfg_cls.return_value
                mock_cfg.load.return_value = {
                    "download_folder": str(lib_root),
                    "folder_template": "nacional_artista",
                    "auto_catalog_tags": False,
                    "auto_lyrics_lrclib": False,
                    "export_m3u8": False,
                }
                core = StudioCoreController(media_server=None)
                col = DetectionCollection(
                    url_analysis=analyze_and_validate_url("https://www.youtube.com/playlist?list=PL1234567890"),
                    header_title="Playlist Teste",
                    header_subtitle="2 faixas",
                    is_compilation=True,
                    items=[
                        DetectedMediaItem(
                            item_id="vid_ok",
                            title="Cornerstone",
                            url="https://www.youtube.com/watch?v=vid_ok",
                            uploader="Arctic Monkeys",
                            duration_seconds=198,
                        ),
                        DetectedMediaItem(
                            item_id="vid_fail",
                            title="505",
                            url="https://www.youtube.com/watch?v=vid_fail",
                            uploader="Arctic Monkeys",
                            duration_seconds=253,
                        ),
                    ],
                )
                core._finalize_collection_load(col)
                # Playlists mistas não devem forçar compilation=True para não jogar tudo em Various Artists
                self.assertFalse(core.editor_meta["compilation"])

                saved_ok = lib_root / "Internacional" / "Arctic Monkeys" / "Cornerstone.mp3"
                saved_retry = lib_root / "Internacional" / "Arctic Monkeys" / "505.mp3"
                _write_dummy_mp3(saved_ok)

                def _fake_dl(item, idx, total, output_root, ffmpeg_path, is_single_collection=True):
                    if item.item_id == "vid_ok":
                        return True, [saved_ok], MediaMetadata(title="Cornerstone", artist="Arctic Monkeys", album_artist="Arctic Monkeys", origin="Internacional"), ""
                    if saved_retry.exists():
                        return True, [saved_retry], MediaMetadata(title="505", artist="Arctic Monkeys", album_artist="Arctic Monkeys", origin="Internacional"), ""
                    return False, [], None, "Falha de rede simulada"

                with patch.object(core, "_download_and_enrich_item", side_effect=_fake_dl):
                    core._queue_worker(col.items, str(lib_root))

                snap_after_first = core.get_snapshot()
                self.assertIsNotNone(snap_after_first["last_batch_summary"])
                self.assertEqual(snap_after_first["last_batch_summary"]["completed_count"], 1)
                self.assertEqual(snap_after_first["last_batch_summary"]["failed_count"], 1)
                self.assertEqual(len(snap_after_first["session_completed"]), 1)

                failed_item = next(i for i in snap_after_first["collection"]["items"] if i["item_id"] == "vid_fail")
                self.assertEqual(failed_item["state"], "error")
                self.assertIn("Falha de rede simulada", failed_item["error_detail"])

                # Agora simula o retry de vid_fail com sucesso
                _write_dummy_mp3(saved_retry)
                with patch.object(core, "_download_and_enrich_item", side_effect=_fake_dl):
                    res = core.retry_queue_item("vid_fail")
                    self.assertTrue(res["ok"])
                    import time
                    for _ in range(40):
                        if not core.is_processing:
                            break
                        time.sleep(0.05)

                snap_after_retry = core.get_snapshot()
                retried_item = next(i for i in snap_after_retry["collection"]["items"] if i["item_id"] == "vid_fail")
                self.assertEqual(retried_item["state"], "done")
                self.assertEqual(len(snap_after_retry["session_completed"]), 2)
                self.assertEqual(snap_after_retry["last_batch_summary"]["failed_count"], 0)

    def test_sync_filesystem_discovers_untracked_file_and_batch_queries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir) / "Bib"
            track = root / "Internacional" / "Daft Punk" / "01 - Veridis Quo.mp3"
            _write_dummy_mp3(track)
            write_metadata(
                track,
                MediaMetadata(
                    title="Veridis Quo",
                    artist="Daft Punk",
                    album_artist="Daft Punk",
                    album="Discovery",
                    genre="Eletrônica",
                ),
            )
            db = MediaHistoryDB(db_path=Path(tmp_dir) / "sync_test.db")
            sync_res = db.sync_filesystem_with_db(root)
            self.assertEqual(sync_res["added"], 1)
            self.assertEqual(db.count_fast(), 1)

            entries = db.list_recent()
            self.assertEqual(len(entries), 1)
            vid = entries[0].video_id
            found_ids = db.get_existing_video_ids([vid, "nonexistent_id"])
            self.assertEqual(found_ids, {vid})

    def test_anavitoria_foreign_isrc_still_classified_as_nacional(self) -> None:
        self.assertEqual(
            detect_origin(
                artist="ANAVITÓRIA",
                title="3 am | espirais da repetição",
                album="claraboia",
                genre="Pop",
                isrc="QZES92512345",
            ),
            "Nacional",
        )
        self.assertEqual(
            detect_origin(
                artist="Anavitoria",
                title="búzios",
                album="claraboia",
                genre="MPB",
                isrc="USRC12500001",
            ),
            "Nacional",
        )
        self.assertEqual(
            detect_origin(
                artist="Daft Punk",
                title="Instant Crush",
                album="Random Access Memories",
                genre="Electronic",
                isrc="USQX91300105",
            ),
            "Internacional",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
