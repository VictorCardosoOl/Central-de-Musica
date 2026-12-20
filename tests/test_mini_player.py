from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
from mini_player import get_lyric_at_timestamp, load_lyrics_for_media, parse_lrc_content


class MiniPlayerTestSuite(unittest.TestCase):
    def test_parse_lrc_and_timestamp_lookup(self) -> None:
        raw = "[00:05.00] Primeira linha\n[00:12.50] Segunda linha\n[00:25.00] Terceira linha"
        lines = parse_lrc_content(raw)
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0].time_ms, 5000)
        self.assertEqual(lines[1].text, "Segunda linha")

        self.assertIn("Aguardando", get_lyric_at_timestamp(lines, [], 1000).current_line)
        self.assertEqual(get_lyric_at_timestamp(lines, [], 13000).current_line, "♪ Segunda linha")
        self.assertEqual(get_lyric_at_timestamp(lines, [], 99000).current_line, "♪ Terceira linha")
        self.assertEqual(get_lyric_at_timestamp([], ["Linha simples"], 3000, duration_ms=10000).current_line, "Linha simples")

    def test_load_lyrics_for_media_reads_sidecar_lrc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            media = Path(tmp_dir) / "faixa.mp3"
            media.write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x00")
            lrc = media.with_suffix(".lrc")
            lrc.write_text("[00:01.00] Verso A\n[00:04.00] Verso B", encoding="utf-8")

            synced, plain = load_lyrics_for_media(media)
            self.assertEqual(len(synced), 2)
            self.assertEqual(synced[0].text, "Verso A")
            self.assertEqual(plain, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
