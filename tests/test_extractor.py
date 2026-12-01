"""
Suíte de Testes Dedicada — Extrator de Mídia e Playlists (extractor.py):
- Isolamento estrito de playlists (normalização para https://www.youtube.com/playlist?list=...).
- Ignorar Mixes Automáticos de Rádio do YouTube (list=RD...) quando em URL de vídeo único (/watch?v=...).
- Filtragem de vídeos informativos/notícias fora de contexto musical (ex: 'gov parou de funcionar').
- Análise simultânea de múltiplas URLs (detect_multiple_urls) sem acumular sessões anteriores.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor import SmartMediaExtractor, _is_non_music_noise_entry, format_duration
from security import analyze_and_validate_url


class ExtractorTestSuite(unittest.TestCase):
    def test_youtube_mix_ignored_while_real_playlist_canonicalized(self) -> None:
        # 1. Link de vídeo com Mix automático do YouTube (RD...) deve ser tratado como VÍDEO ÚNICO
        mix_url = "https://www.youtube.com/watch?v=LIQz6zZi7R0&list=RDLIQz6zZi7R0&start_radio=1"
        res_mix = analyze_and_validate_url(mix_url)
        self.assertTrue(res_mix.is_valid)
        self.assertEqual(res_mix.kind, "video")
        self.assertEqual(res_mix.normalized_url, "https://www.youtube.com/watch?v=LIQz6zZi7R0")

        # 2. Link de vídeo dentro de uma playlist real (PL...) deve normalizar para a URL canônica da playlist
        pl_watch_url = "https://www.youtube.com/watch?v=LIQz6zZi7R0&list=PL1234567890ABCDEF"
        res_pl = analyze_and_validate_url(pl_watch_url)
        self.assertTrue(res_pl.is_valid)
        self.assertEqual(res_pl.kind, "playlist")
        self.assertEqual(res_pl.normalized_url, "https://www.youtube.com/playlist?list=PL1234567890ABCDEF")

    def test_non_music_noise_filter(self) -> None:
        self.assertTrue(_is_non_music_noise_entry("Gov parou de funcionar - Como resolver erro no aplicativo"))
        self.assertTrue(_is_non_music_noise_entry("Como resolver erro no app Caixa Tem passo a passo"))
        self.assertFalse(_is_non_music_noise_entry("Arctic Monkeys - Cornerstone"))
        self.assertFalse(_is_non_music_noise_entry("The Last Shadow Puppets - Aviation"))

    def test_playlist_extraction_filters_noise_and_duplicates(self) -> None:
        fake_yt_playlist = {
            "title": "Indie Rock Favorites",
            "uploader": "Victor",
            "entries": [
                {"id": "vid_am_1", "title": "Arctic Monkeys - Cornerstone", "uploader": "Arctic Monkeys - Topic", "duration": 198},
                {"id": "vid_noise", "title": "gov parou de funcionar como resolver no celular", "uploader": "Portal Dicas", "duration": 240},
                {"id": "vid_am_2", "title": "Arctic Monkeys - Crying Lightning", "uploader": "Arctic Monkeys", "duration": 223},
                {"id": "vid_am_1", "title": "Arctic Monkeys - Cornerstone", "uploader": "Arctic Monkeys", "duration": 198},  # duplicada
                {"id": "vid_priv", "title": "[Private video]", "duration": 0},
            ],
        }

        mock_ydl_instance = MagicMock()
        mock_ydl_instance.__enter__.return_value.extract_info.return_value = fake_yt_playlist

        with patch("yt_dlp.YoutubeDL", return_value=mock_ydl_instance):
            ext = SmartMediaExtractor()
            col = ext.detect_url("https://www.youtube.com/playlist?list=PL1234567890ABCDEF")
            self.assertEqual(len(col.items), 2)
            titles = [it.title for it in col.items]
            self.assertIn("Arctic Monkeys - Cornerstone", titles)
            self.assertIn("Arctic Monkeys - Crying Lightning", titles)
            self.assertNotIn("gov parou de funcionar como resolver no celular", titles)

    def test_detect_multiple_urls_combines_only_submitted_links(self) -> None:
        ext = SmartMediaExtractor()
        with patch.object(ext, "detect_url") as mock_detect:
            col1 = MagicMock()
            col1.url_analysis = analyze_and_validate_url("https://www.youtube.com/playlist?list=PL1111111111")
            col1.header_title = "Playlist 1"
            col1.thumbnail_bytes = None
            item1 = MagicMock(item_id="v1", title="Song 1")
            col1.items = [item1]

            col2 = MagicMock()
            col2.url_analysis = analyze_and_validate_url("https://www.youtube.com/playlist?list=PL2222222222")
            col2.header_title = "Playlist 2"
            col2.thumbnail_bytes = None
            item2 = MagicMock(item_id="v2", title="Song 2")
            col2.items = [item2]

            mock_detect.side_effect = [col1, col2]
            merged = ext.detect_multiple_urls(
                [
                    "https://www.youtube.com/playlist?list=PL1111111111",
                    "https://www.youtube.com/playlist?list=PL2222222222",
                ]
            )
            self.assertEqual(len(merged.items), 2)
            self.assertEqual(format_duration(195), "03:15")

    def test_rd_mix_playlist_url_uses_watch_seed_url(self) -> None:
        fake_mix = {
            "title": "Mix - Arctic Monkeys",
            "uploader": "YouTube",
            "entries": [
                {"id": "LIQz6zZi7R0", "title": "Arctic Monkeys - Cornerstone", "uploader": "Arctic Monkeys", "duration": 195},
                {"id": "fLsBJPlUNPg", "title": "Arctic Monkeys - Crying Lightning", "uploader": "Arctic Monkeys", "duration": 223},
            ],
        }
        called_urls: list[str] = []
        mock_ydl_instance = MagicMock()

        def _fake_extract(url: str, download: bool = False):
            called_urls.append(url)
            return fake_mix

        mock_ydl_instance.__enter__.return_value.extract_info.side_effect = _fake_extract

        with patch("yt_dlp.YoutubeDL", return_value=mock_ydl_instance):
            ext = SmartMediaExtractor()
            col = ext.detect_url("https://youtube.com/playlist?list=RDLIQz6zZi7R0&playnext=1&si=fULDyPTCL9YjtCxI")
            self.assertEqual(len(col.items), 2)
            self.assertEqual(called_urls[0], "https://www.youtube.com/watch?v=LIQz6zZi7R0&list=RDLIQz6zZi7R0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
