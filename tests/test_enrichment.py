"""
Suíte de Testes Dedicada — Módulo de Enriquecimento (enrichment.py):
- Limpeza inteligente de títulos do YouTube (smart_clean_title) e nomes de álbuns (clean_album_name).
- Resolução de Compositores por banda/frontman (ex: Alex Turner para Arctic Monkeys e The Last Shadow Puppets).
- Remoção de timestamps .LRC (strip_lrc_timestamps) e formatação de letras bilíngues (Original + Tradução PT) para iPhone/iTunes.
- Busca no catálogo oficial (Deezer + iTunes) com capa 1000x1000 real do álbum ('Humbug' para 'Arctic Monkeys - Cornerstone').
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401

from enrichment import (
    clean_album_name,
    detect_instrumental_track,
    fetch_official_catalog_metadata,
    format_bilingual_lyrics,
    format_instrumental_title,
    normalize_artist_folder_name,
    resolve_composer_for_artist,
    resolve_primary_composer,
    smart_clean_title,
    strip_lrc_timestamps,
)


class EnrichmentTestSuite(unittest.TestCase):
    def test_smart_clean_title_and_album_cleaning(self) -> None:
        c1 = smart_clean_title(
            "Arctic Monkeys - Cornerstone (Official Video) [HD]",
            fallback_artist="ArcticMonkeysVEVO",
        )
        self.assertEqual(c1.artist, "Arctic Monkeys")
        self.assertEqual(c1.title, "Cornerstone")

        c2 = smart_clean_title(
            "Daft Punk - Instant Crush (Official Video) [4K] (feat. Julian Casablancas)",
            fallback_artist="DaftPunkVEVO",
        )
        self.assertEqual(c2.title, "Instant Crush")
        self.assertEqual(c2.artist, "Daft Punk feat. Julian Casablancas")

        # Preserva marcadores de versão (Ao Vivo / Live / Remaster) e remove sufixos de ripper
        c3 = smart_clean_title("Djavan - Sina (Ao Vivo)(MP3_128K)")
        self.assertEqual(c3.artist, "Djavan")
        self.assertEqual(c3.title, "Sina (Ao Vivo)")

        self.assertEqual(clean_album_name("Humbug (Bonus Track Version)"), "Humbug")
        self.assertEqual(clean_album_name("AM [Deluxe Edition]"), "AM")

    def test_resolve_composer_for_multi_band_frontmen(self) -> None:
        # Alex Turner deve aparecer em Arctic Monkeys, The Last Shadow Puppets e carreira solo
        comp_am = resolve_composer_for_artist("Arctic Monkeys")
        self.assertIn("Alex Turner", comp_am)
        self.assertIn("Arctic Monkeys", comp_am)

        comp_tlsp = resolve_composer_for_artist("The Last Shadow Puppets")
        self.assertIn("Alex Turner", comp_tlsp)
        self.assertIn("Miles Kane", comp_tlsp)

        comp_strokes = resolve_composer_for_artist("The Strokes")
        self.assertIn("Julian Casablancas", comp_strokes)

        comp_legiao = resolve_composer_for_artist("Legião Urbana")
        self.assertIn("Renato Russo", comp_legiao)

    def test_strip_lrc_timestamps_and_bilingual_lyrics_formatting(self) -> None:
        sample_lrc = (
            "[ar:Arctic Monkeys]\n"
            "[ti:Cornerstone]\n"
            "[00:12.40] I thought I saw you in the Battleship\n"
            "[00:16.80] But it was only a look alike"
        )
        plain = strip_lrc_timestamps(sample_lrc)
        self.assertEqual(
            plain,
            "I thought I saw you in the Battleship\nBut it was only a look alike",
        )

        with patch(
            "enrichment.translate_lyrics_to_pt",
            return_value="Eu pensei ter visto você no Battleship\nMas era apenas alguém parecida",
        ):
            bi_plain, bi_lrc = format_bilingual_lyrics(
                plain_lyrics="",
                synced_lrc=sample_lrc,
                is_international=True,
            )
            self.assertIn("I thought I saw you in the Battleship", bi_plain)
            self.assertIn("(Eu pensei ter visto você no Battleship)", bi_plain)
            self.assertIn(
                "[00:12.40] I thought I saw you in the Battleship  •  Eu pensei ter visto você no Battleship",
                bi_lrc,
            )

        # Música nacional não duplica tradução
        nac_plain, nac_lrc = format_bilingual_lyrics(
            plain_lyrics="É preciso amar as pessoas",
            synced_lrc="[00:10.00] É preciso amar as pessoas",
            is_international=False,
        )
        self.assertEqual(nac_plain, "É preciso amar as pessoas")
        self.assertEqual(nac_lrc, "[00:10.00] É preciso amar as pessoas")

    def test_fetch_official_catalog_metadata_prioritizes_studio_album_and_cover(self) -> None:
        fake_deezer_search = {
            "data": [
                {
                    "id": 4125365,
                    "title": "Cornerstone",
                    "title_short": "Cornerstone",
                    "explicit_lyrics": False,
                    "artist": {"name": "Arctic Monkeys"},
                    "album": {
                        "id": 389275,
                        "title": "Humbug",
                        "cover_xl": "https://cdn-images.dzcdn.net/images/cover/humbug_1000x1000.jpg",
                    },
                }
            ]
        }
        fake_deezer_track = {
            "id": 4125365,
            "isrc": "GBCEL0900448",
            "release_date": "2009-08-20",
            "track_position": 4,
            "disk_number": 1,
            "bpm": 169.4,
            "contributors": [{"name": "Alex Turner"}, {"name": "Arctic Monkeys"}],
        }
        fake_deezer_album = {
            "id": 389275,
            "nb_tracks": 10,
            "label": "Domino Recording Co",
            "release_date": "2009-08-20",
            "genres": {"data": [{"name": "Indie Rock"}]},
        }

        def _fake_json(url: str, timeout: int = 7):
            if "api.deezer.com/search" in url:
                return fake_deezer_search
            if "api.deezer.com/track/" in url:
                return fake_deezer_track
            if "api.deezer.com/album/" in url:
                return fake_deezer_album
            return {"results": []}

        with (
            patch("enrichment._http_get_json", side_effect=_fake_json),
            patch("enrichment._http_get_bytes", return_value=b"\xff\xd8\xff\xe0" + (b"x" * 2048)),
        ):
            match = fetch_official_catalog_metadata("Arctic Monkeys", "Cornerstone")
            self.assertIsNotNone(match)
            self.assertEqual(match.album, "Humbug")
            self.assertEqual(match.artist, "Arctic Monkeys")
            self.assertEqual(match.isrc, "GBCEL0900448")
            self.assertEqual(match.genre, "Indie Rock")
            self.assertIn("Alex Turner", match.composer)
            self.assertIsNotNone(match.artwork_bytes)
            self.assertGreater(len(match.artwork_bytes), 1000)

    def test_djavan_deezer_pop_overridden_by_itunes_br_mpb_and_studio_scoring(self) -> None:
        fake_dz_search = {
            "data": [
                {
                    "id": 9901,
                    "title": "Sina",
                    "title_short": "Sina",
                    "artist": {"name": "Djavan"},
                    "album": {"id": 8801, "title": "Grandes Sucessos", "cover_xl": ""},
                }
            ]
        }
        fake_dz_track = {"id": 9901, "isrc": "BRSME8200048", "release_date": "1982-08-10", "track_position": 2}
        fake_dz_album = {"id": 8801, "nb_tracks": 12, "label": "Sony", "genres": {"data": [{"name": "Pop"}]}}
        fake_itunes_br = {
            "results": [
                {
                    "artistName": "Djavan",
                    "trackName": "Sina",
                    "collectionName": "Grandes Sucessos",
                    "primaryGenreName": "MPB",
                },
                {
                    "artistName": "Djavan",
                    "trackName": "Sina",
                    "collectionName": "Luz",
                    "primaryGenreName": "MPB",
                },
            ]
        }

        def _fake_json(url: str, timeout: int = 7):
            if "api.deezer.com/search" in url:
                return fake_dz_search
            if "api.deezer.com/track/" in url:
                return fake_dz_track
            if "api.deezer.com/album/" in url:
                return fake_dz_album
            if "itunes.apple.com/search" in url:
                return fake_itunes_br
            return {}

        with patch("enrichment._http_get_json", side_effect=_fake_json):
            match = fetch_official_catalog_metadata("Djavan", "Sina", fetch_high_res_cover=False)
            self.assertIsNotNone(match)
            self.assertEqual(match.genre, "MPB")
            self.assertEqual(match.isrc, "BRSME8200048")

    def test_instrumental_detection_composer_prefix_and_artist_normalization(self) -> None:
        self.assertEqual(normalize_artist_folder_name("Arctic Monkeys feat. Josh Homme"), "Arctic Monkeys")
        self.assertEqual(normalize_artist_folder_name("Arctic Monkeys - Topic"), "Arctic Monkeys")

        # Detecta clássicos, trilhas instrumentais e marcadores de título
        self.assertTrue(detect_instrumental_track("Moonlight Sonata", artist="Ludwig van Beethoven", genre="Clássica"))
        self.assertTrue(detect_instrumental_track("One Summer's Day", artist="Joe Hisaishi", genre="Trilhas Sonoras"))
        self.assertTrue(detect_instrumental_track("Do I Wanna Know? (Instrumental)", artist="Arctic Monkeys"))
        self.assertFalse(detect_instrumental_track("Cornerstone", artist="Arctic Monkeys", genre="Indie Rock"))

        # Compositor principal limpo + prefixo Compositor - Música sem duplicação
        comp = resolve_primary_composer(composer="Ludwig van Beethoven", artist="Rousseau", album_artist="Various Artists")
        self.assertEqual(comp, "Ludwig van Beethoven")
        self.assertEqual(
            format_instrumental_title("Ludwig van Beethoven", "Moonlight Sonata"),
            "Ludwig van Beethoven - Moonlight Sonata",
        )
        self.assertEqual(
            format_instrumental_title("Ludwig van Beethoven", "Ludwig van Beethoven - Moonlight Sonata"),
            "Ludwig van Beethoven - Moonlight Sonata",
        )
        self.assertEqual(
            format_instrumental_title("Frédéric Chopin", "Chopin - Nocturne Op. 9 No. 2"),
            "Chopin - Nocturne Op. 9 No. 2",
        )

    def test_album_hint_prioritizes_exact_album_and_baseline_jpeg_cover(self) -> None:
        from io import BytesIO
        from PIL import Image
        from metadata_engine import _ensure_baseline_square_cover

        def _fake_json(url: str, timeout: int = 7):
            if "api.deezer.com/search" in url:
                return {
                    "data": [
                        {
                            "id": 1,
                            "title": "Singular",
                            "title_short": "Singular",
                            "artist": {"name": "ANAVITÓRIA"},
                            "album": {"id": 10, "title": "ANAVITÓRIA", "cover_xl": "https://cdn.example/2016.jpg"},
                        },
                        {
                            "id": 2,
                            "title": "Singular",
                            "title_short": "Singular",
                            "artist": {"name": "ANAVITÓRIA"},
                            "album": {"id": 20, "title": "claraboia", "cover_xl": "https://cdn.example/2025.jpg"},
                        },
                    ]
                }
            if "api.deezer.com/album/20" in url:
                return {"release_date": "2025-09-01", "nb_tracks": 13, "genres": {"data": [{"name": "MPB"}]}}
            return {}

        with patch("enrichment._http_get_json", side_effect=_fake_json), patch(
            "enrichment._http_get_bytes", return_value=b"cov2025"
        ):
            m = fetch_official_catalog_metadata("ANAVITÓRIA", "Singular", album_hint="claraboia")
        self.assertIsNotNone(m)
        assert m is not None
        self.assertEqual(m.album, "claraboia")
        self.assertEqual(m.artwork_1000_url, "https://cdn.example/2025.jpg")

        # Gera JPEG progressivo não-quadrado com EXIF e garante conversão para baseline RGB 800x800 sem EXIF/ICC
        buf = BytesIO()
        Image.new("RGBA", (1200, 675), (20, 80, 90, 255)).convert("RGB").save(buf, format="JPEG", progressive=True)
        out = _ensure_baseline_square_cover(buf.getvalue())
        with Image.open(BytesIO(out)) as check_im:
            self.assertEqual(check_im.format, "JPEG")
            self.assertEqual(check_im.mode, "RGB")
            self.assertEqual(check_im.size, (800, 800))
            self.assertFalse(bool(check_im.info.get("progressive")))
            self.assertNotIn("exif", check_im.info)
            self.assertNotIn("icc_profile", check_im.info)


if __name__ == "__main__":
    unittest.main(verbosity=2)
