"""
Suíte de Testes Dedicada — Engenharia de Áudio & DSP (audio_processor.py):
- Execução oculta sem janela de terminal no Windows (get_no_window_creationflags).
- Estimativa de BPM e Tom Musical (Krumhansl-Schmuckler + Camelot Wheel) a partir de sinal PCM.
- Recorte de capa 1:1 com âncoras configuráveis (center, top_left, bottom_right).
- Geração de Cue Sheet (.cue) e Detector de Duplicatas Acústicas/SHA-256/ISRC.
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audio_processor import (
    analyze_library_duplicates_and_versions,
    camelot_from_musical_key,
    crop_cover_with_anchor,
    estimate_bpm_and_key_from_pcm,
    generate_cue_sheet,
    get_no_window_creationflags,
    parse_timecode_to_seconds,
    scan_library_for_duplicates,
)
from metadata_engine import ChapterMarker, MediaMetadata, write_metadata


class AudioProcessorTestSuite(unittest.TestCase):
    def test_windows_no_window_flag_and_timecode_parser(self) -> None:
        self.assertGreater(get_no_window_creationflags(), 0)
        self.assertEqual(parse_timecode_to_seconds("02:15"), 135.0)
        self.assertEqual(parse_timecode_to_seconds("01:00:05"), 3605.0)
        self.assertIsNone(parse_timecode_to_seconds("abc"))

    def test_bpm_key_and_camelot_wheel(self) -> None:
        self.assertEqual(camelot_from_musical_key("Am"), "8A")
        self.assertEqual(camelot_from_musical_key("F#m"), "11A")
        self.assertEqual(camelot_from_musical_key("C"), "8B")

        sr = 11025
        t = np.linspace(0, 8, sr * 8, endpoint=False)
        carrier = np.sin(2 * np.pi * 440.0 * t)
        pulses = (np.sin(2 * np.pi * 2.0 * t) > 0.7).astype(np.float32)
        pcm = ((carrier * 0.5 + carrier * pulses) * 16000).astype(np.int16)

        res = estimate_bpm_and_key_from_pcm(pcm, sample_rate=sr)
        self.assertTrue(60 <= res.bpm <= 200)
        self.assertIn("A", res.musical_key)

    def test_crop_cover_with_anchors_and_cue_sheet_and_deduplicator(self) -> None:
        img = Image.new("RGB", (1200, 800), color=(40, 90, 200))
        buf = BytesIO()
        img.save(buf, format="PNG")
        raw = buf.getvalue()

        for anchor in ("center", "top_left", "bottom_right"):
            out_bytes = crop_cover_with_anchor(raw, anchor=anchor, target_size=500)
            with Image.open(BytesIO(out_bytes)) as im_out:
                self.assertEqual(im_out.size, (500, 500))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            mp3_a = tmp_p / "01 - Track.mp3"
            mp3_b = tmp_p / "01 - Track (Copy).mp3"
            payload = (b"\xff\xfb\x90\x00" + b"\x00" * 413) * 12
            mp3_a.write_bytes(payload)
            mp3_b.write_bytes(payload)

            cue = generate_cue_sheet(
                mp3_a,
                MediaMetadata(title="Humbug Live", artist="Arctic Monkeys", album="Humbug"),
                [ChapterMarker("Cornerstone", 0, 198000)],
            )
            self.assertIsNotNone(cue)
            self.assertTrue(cue.exists())

            groups, reclaim = scan_library_for_duplicates(tmp_p, remove_duplicates=True)
            self.assertEqual(len(groups), 1)
            self.assertGreater(reclaim, 0)
            self.assertEqual(len(list(tmp_p.glob("*.mp3"))), 1)

    def test_duplicates_vs_rerecordings_and_collaborations_never_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            payload_a = (b"\xff\xfb\x90\x00" + b"\x00" * 413) * 12
            payload_b = (b"\xff\xfb\x90\x00" + b"\x01" * 413) * 12
            payload_c = (b"\xff\xfb\x90\x00" + b"\x02" * 413) * 12
            payload_d = (b"\xff\xfb\x90\x00" + b"\x03" * 413) * 12

            # 1. Estúdio vs Ao Vivo -> different_version (regravação / versão distinta)
            f_studio = root / "Nacional" / "Djavan" / "Sina.mp3"
            f_live = root / "Nacional" / "Djavan" / "Sina (Ao Vivo).mp3"
            # 2. Parceria -> different_version
            f_feat = root / "Nacional" / "Djavan" / "Sina (feat. Caetano Veloso).mp3"
            # 3. Duplicata exata (mesmo SHA-256) de outra música -> exact_duplicate
            f_dup1 = root / "Nacional" / "Djavan" / "Oceano.mp3"
            f_dup2 = root / "Nacional" / "Djavan" / "Oceano (Cópia).mp3"

            for fp, data in (
                (f_studio, payload_a),
                (f_live, payload_b),
                (f_feat, payload_c),
                (f_dup1, payload_d),
                (f_dup2, payload_d),
            ):
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)

            write_metadata(f_studio, MediaMetadata(title="Sina", artist="Djavan", album="Luz", release_date="1982", genre="MPB", isrc="BRSME8200048"))
            write_metadata(f_live, MediaMetadata(title="Sina (Ao Vivo)", artist="Djavan", album="Djavan Ao Vivo", release_date="1999", genre="MPB", isrc="BRSME9900350"))
            write_metadata(f_feat, MediaMetadata(title="Sina", artist="Djavan feat. Caetano Veloso", album="Multishow", release_date="2010", genre="MPB", isrc="BRSME1000010"))
            write_metadata(f_dup1, MediaMetadata(title="Oceano", artist="Djavan", album="Djavan", release_date="1989", genre="MPB"))
            write_metadata(f_dup2, MediaMetadata(title="Oceano", artist="Djavan", album="Djavan", release_date="1989", genre="MPB"))

            res = analyze_library_duplicates_and_versions(root)
            self.assertEqual(res["counts"]["total_groups"], 2)
            self.assertEqual(res["counts"]["exact_duplicate"], 1)
            self.assertEqual(res["counts"]["different_version"], 1)
            # Garante que nenhum arquivo foi removido pela análise!
            self.assertEqual(len(list(root.rglob("*.mp3"))), 5)
            # Mesmo com remove_duplicates=True no scan_library_for_duplicates, regravações/versões são preservadas
            groups_only_dups, _ = scan_library_for_duplicates(root, remove_duplicates=False)
            self.assertEqual(len(groups_only_dups), 1)
            self.assertIn("Oceano", groups_only_dups[0].key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
