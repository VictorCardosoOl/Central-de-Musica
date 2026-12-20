from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import _bootstrap  # noqa: F401
ROOT = _bootstrap.REPO_ROOT

from central_musica.playlist_exporter import (
    generate_itunes_xml_content,
    generate_m3u8_content,
    generate_pls_content,
    save_playlist_file,
)


class PlaylistExporterTestSuite(unittest.TestCase):
    def test_m3u8_pls_and_apple_itunes_xml_generation(self) -> None:
        tracks = [
            {
                "file_path": str(ROOT / "musica_01.mp3"),
                "title": "Tempo Perdido",
                "artist": "Legião Urbana",
                "album_artist": "Legião Urbana",
                "album": "Dois",
                "genre": "Rock Nacional",
                "year": "1986",
                "duration_sec": 302,
            },
            {
                "file_path": str(ROOT / "musica_02.flac"),
                "title": "Instant Crush",
                "artist": "Daft Punk",
                "album": "Random Access Memories",
                "genre": "Electronic",
                "year": "2013",
                "duration_sec": 337,
            },
        ]

        m3u8 = generate_m3u8_content("Favoritas & Mix", tracks)
        self.assertTrue(m3u8.startswith("#EXTM3U\n"))
        self.assertIn("#PLAYLIST:Favoritas & Mix", m3u8)
        self.assertIn("#EXTINF:302,Legião Urbana - Tempo Perdido", m3u8)

        pls = generate_pls_content("Favoritas", tracks)
        self.assertIn("[playlist]", pls)
        self.assertIn("NumberOfEntries=2", pls)
        self.assertIn("Version=2", pls)

        xml_txt = generate_itunes_xml_content("Rock & Eletrônica", tracks)
        root_el = ET.fromstring(xml_txt)
        self.assertEqual(root_el.tag, "plist")
        self.assertIn("file://localhost/", xml_txt)
        self.assertIn("Rock &amp; Eletrônica", xml_txt)
        self.assertIn("<key>Playlists</key>", xml_txt)

    def test_save_playlist_file_sanitizes_filename_and_writes_under_playlists_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = save_playlist_file(
                library_root=tmp,
                playlist_name="Mix: Favoritas / 2026*",
                tracks=[{"file_path": str(Path(tmp) / "a.mp3"), "title": "A", "artist": "Artista", "duration_sec": 180}],
                fmt="xml",
                copy_to_itunes=False,
            )
            self.assertTrue(res["ok"])
            out_path = Path(res["file_path"])
            self.assertTrue(out_path.is_file())
            self.assertEqual(out_path.parent.name, "Playlists")
            self.assertEqual(out_path.suffix, ".xml")
            self.assertNotIn(":", out_path.name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
