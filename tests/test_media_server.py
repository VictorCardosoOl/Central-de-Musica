from __future__ import annotations

import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import _bootstrap  # noqa: F401
from media_server import LocalStudioMediaServer


class MediaServerTestSuite(unittest.TestCase):
    def test_static_assets_security_headers_and_path_traversal_block(self) -> None:
        ui_dir = _bootstrap.UI_DIR
        srv = LocalStudioMediaServer(ui_dir=ui_dir)
        index_url = srv.start()
        try:
            with urllib.request.urlopen(index_url, timeout=4) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
                self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
                self.assertIn("script-src 'self'", resp.headers.get("Content-Security-Policy") or "")
                self.assertIn(b"Central Studio", resp.read())

            mod_url = index_url.replace("index.html", "modules/constants.js")
            with urllib.request.urlopen(mod_url, timeout=4) as js_resp:
                self.assertEqual(js_resp.status, 200)
                self.assertIn("application/javascript", js_resp.headers.get("Content-Type") or "")

            traversal_url = index_url.replace("index.html", "../apps/desktop/central_musica/studio_backend.py")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(traversal_url, timeout=4)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            srv.shutdown()

    def test_streaming_token_byte_range_suffix_416_and_protected_lru(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            audio = tmp_p / "sample.mp3"
            payload = bytes(range(256)) * 2  # 512 bytes
            audio.write_bytes(payload)

            ui_dir = _bootstrap.UI_DIR
            srv = LocalStudioMediaServer(ui_dir=ui_dir)
            srv.start()
            try:
                url = srv.register_media_file(audio, is_audio_stream=True)
                self.assertEqual(len(srv._protected_stream_ids), 1)

                # Sem token -> 403
                bad_tok = url.split("?token=")[0] + "?token=WRONG"
                with self.assertRaises(urllib.error.HTTPError) as ctx_403:
                    urllib.request.urlopen(bad_tok, timeout=4)
                self.assertEqual(ctx_403.exception.code, 403)

                # Byte-Range padrão -> 206
                req_part = urllib.request.Request(url, headers={"Range": "bytes=10-29"})
                with urllib.request.urlopen(req_part, timeout=4) as r_part:
                    self.assertEqual(r_part.status, 206)
                    self.assertEqual(r_part.headers.get("Content-Range"), "bytes 10-29/512")
                    self.assertEqual(r_part.read(), payload[10:30])

                # Suffix Range -> últimos 16 bytes
                req_suf = urllib.request.Request(url, headers={"Range": "bytes=-16"})
                with urllib.request.urlopen(req_suf, timeout=4) as r_suf:
                    self.assertEqual(r_suf.status, 206)
                    self.assertEqual(r_suf.read(), payload[-16:])

                # Range fora do arquivo -> 416
                req_416 = urllib.request.Request(url, headers={"Range": "bytes=9999-10010"})
                with self.assertRaises(urllib.error.HTTPError) as ctx_416:
                    urllib.request.urlopen(req_416, timeout=4)
                self.assertEqual(ctx_416.exception.code, 416)
            finally:
                srv.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
