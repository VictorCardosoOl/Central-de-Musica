from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401

from build_exe import build_pyinstaller_cmd
from central_musica.update_checker import check_github_release_update, is_newer_version, parse_semver
from studio_backend import StudioCoreController, StudioDesktopAPI


class _FakeHttpResp:
    def __init__(self, payload: dict):
        self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class StudioBackendAndPackagingTestSuite(unittest.TestCase):
    def test_controller_snapshot_settings_and_api_facade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch("studio_backend.AppSettingsManager.save"):
                ctrl = StudioCoreController()
                api = StudioDesktopAPI(ctrl)
                snap = api.get_snapshot()
                self.assertIn("settings", snap)
                self.assertIn("folder_templates", snap)
                self.assertIn("dsp_presets", snap)

                ctrl._legacy_info_cache = {"has_legacy": True, "legacy_path": "SENTINEL", "file_count": 999}
                ctrl._legacy_info_cache_ts = 1e18
                res_upd = api.update_settings({"download_folder": tmp_dir})
                self.assertEqual(res_upd["settings"]["download_folder"], tmp_dir)
                # update_settings invalida o cache antigo e get_snapshot() repopula com os dados atuais
                self.assertNotEqual((ctrl._legacy_info_cache or {}).get("legacy_path"), "SENTINEL")

                dash = api.get_dashboard(check_network=False)
                self.assertIn("diagnostics", dash)
                self.assertIn("app_version", dash["diagnostics"])
                self.assertGreaterEqual(dash["diagnostics"]["schema_version"], 2)

    def test_update_checker_semver_and_github_release_handling(self) -> None:
        self.assertEqual(parse_semver("v7.1.2"), (7, 1, 2))
        self.assertTrue(is_newer_version("v7.1.0", "7.0.0"))
        self.assertFalse(is_newer_version("7.0.0", "7.0.0"))

        fake = {
            "tag_name": "v7.2.0",
            "html_url": "https://github.com/VictorCardosoOl/Central-de-Musica/releases/tag/v7.2.0",
            "body": "Melhorias gerais",
        }
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(fake)):
            res = check_github_release_update(current_version="7.0.0")
            self.assertTrue(res["ok"])
            self.assertTrue(res["update_available"])
            self.assertEqual(res["latest_version"], "7.2.0")

        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            err_res = check_github_release_update(current_version="7.0.0")
            self.assertFalse(err_res["ok"])
            self.assertFalse(err_res["update_available"])

    def test_governance_installer_and_modular_frontend_csp_invariants(self) -> None:
        root = Path(__file__).resolve().parent.parent
        self.assertTrue((root / "pyproject.toml").is_file())
        self.assertTrue((root / ".editorconfig").is_file())
        self.assertTrue((root / "CHANGELOG.md").is_file())

        iss_txt = (root / "apps" / "desktop" / "installer" / "CentralDeMusica.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", iss_txt)
        self.assertIn("CentralDeMusica.exe", iss_txt)

        cmd = build_pyinstaller_cmd(
            project_dir=root,
            ui_dir=root / "packages" / "studio-ui",
            ffmpeg_local=root / "ffmpeg.exe",
            version_file=root / "_v.txt",
        )
        self.assertIn("--paths", cmd)
        self.assertIn(str(root / "apps" / "desktop"), cmd)
        self.assertIn(str(root / "apps" / "desktop" / "central_musica"), cmd)

        import inspect
        from central_musica.desktop_api import StudioDesktopAPI

        api_methods = {
            name
            for name, _ in inspect.getmembers(StudioDesktopAPI, predicate=inspect.isfunction)
            if not name.startswith("_")
        }
        ui_dir = root / "packages" / "studio-ui"
        self.assertTrue((ui_dir / "modules" / "manager-view.js").is_file())
        self.assertNotIn("@import url('https://fonts.googleapis.com", (ui_dir / "styles.css").read_text(encoding="utf-8"))
        for js_path in list(ui_dir.glob("*.js")) + list((ui_dir / "modules").glob("*.js")):
            txt = js_path.read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"\bon(?:click|change|input|focus|keydown|contextmenu|load)\s*=", txt, re.I),
                f"Inline handler forbidden by CSP found in {js_path.name}",
            )
            for m in re.finditer(r'\bthis\.api\(\s*["\']([a-zA-Z0-9_]+)["\']', txt):
                self.assertIn(
                    m.group(1),
                    api_methods,
                    f"Frontend {js_path.name} calls missing StudioDesktopAPI method: {m.group(1)}",
                )

    def test_prune_missing_files_resets_runtime_and_friendly_errors(self) -> None:
        from extractor import DetectedMediaItem, DetectionCollection
        from security import analyze_and_validate_url
        from studio_backend import StudioCoreController, format_short_error_reason

        self.assertIn("privado", format_short_error_reason("ERROR: [youtube] xyz: Private video").lower())
        self.assertIn("cookies.txt", format_short_error_reason("Sign in to confirm your age").lower())

        with tempfile.TemporaryDirectory() as tmp:
            ctrl = StudioCoreController(media_server=None)
            ctrl.settings["download_folder"] = tmp
            fake_missing = Path(tmp) / "deleted.mp3"
            ctrl.session_completed = [{"item_id": "v_gone", "title": "Gone", "file_path": str(fake_missing)}]
            analysis = analyze_and_validate_url("https://www.youtube.com/playlist?list=PL1234567890")
            ctrl.current_collection = DetectionCollection(
                url_analysis=analysis,
                header_title="Test PL",
                header_subtitle="",
                items=[DetectedMediaItem(item_id="v_gone", title="Gone", url="https://www.youtube.com/watch?v=v_gone12345")],
            )
            ctrl.queue_runtime["v_gone"] = {"state": "done", "saved_path": str(fake_missing), "progress": 1.0}

            removed = ctrl.prune_missing_files_from_runtime()
            self.assertGreaterEqual(removed, 2)
            self.assertEqual(ctrl.session_completed, [])
            self.assertIsNone(ctrl.current_collection)

            # Ao carregar nova coleção, session_completed anterior é limpo
            ctrl.session_completed = [{"item_id": "old", "title": "Old", "file_path": str(fake_missing)}]
            new_col = DetectionCollection(
                url_analysis=analysis,
                header_title="Nova PL",
                header_subtitle="",
                items=[DetectedMediaItem(item_id="new1", title="New", url="https://www.youtube.com/watch?v=new12345678")],
            )
            ctrl._finalize_collection_load(new_col)
            self.assertEqual(ctrl.session_completed, [])

    def test_no_sidebar_or_hamburger_and_multi_profile_retry_fallback(self) -> None:
        from extractor import DetectedMediaItem
        from studio_backend import _albums_roughly_match, _upgrade_ytm_thumbnail_url

        ui_html = (_bootstrap.UI_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('id="app-sidebar"', ui_html)
        self.assertNotIn('id="btn-mobile-menu"', ui_html)
        self.assertIn('id="bottom-player-dock"', ui_html)
        self.assertFalse((_bootstrap.UI_DIR / "modules" / "id3-sidebar.js").exists())

        self.assertTrue(_albums_roughly_match("Claraboia", "claraboia"))
        self.assertIn("=w1000-h1000-l90-rj", _upgrade_ytm_thumbnail_url("https://lh3.googleusercontent.com/xyz=w120-h120-l90-rj"))

        attempts: list[dict] = []

        class _FakeYDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=False):
                attempts.append({"url": url, "download": download, "opts": self.opts})
                # Falha no 1º perfil (android_vr/web_safari) com 403 e sucede no 2º (tv/ios/mweb)!
                if download and len(attempts) == 1:
                    raise RuntimeError("HTTP Error 403: Forbidden")
                outtmpl = self.opts.get("outtmpl", "")
                if download and outtmpl:
                    target = Path(outtmpl.replace("%(ext)s", "mp3"))
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"ID3" + b"\x00" * 2048)
                return {"id": "abc123def45", "title": "em voz alta", "uploader": "ANAVITÓRIA", "duration": 154}

        with tempfile.TemporaryDirectory() as tmp:
            ctrl = StudioCoreController(media_server=None)
            ctrl.settings["download_folder"] = tmp
            ctrl.settings["auto_catalog_tags"] = False
            ctrl.settings["detect_bpm_key"] = False
            ctrl.settings["measure_lufs"] = False
            ctrl.settings["download_mode"] = "musica"
            item = DetectedMediaItem(
                item_id="abc123def45",
                title="em voz alta",
                url="https://www.youtube.com/watch?v=abc123def45",
                uploader="ANAVITÓRIA",
                album_name="claraboia",
                release_year="2025",
                raw_info={"force_album_folder": True, "ytmusic_album": "claraboia", "ytmusic_artist": "ANAVITÓRIA"},
            )
            with patch("studio_backend.yt_dlp.YoutubeDL", side_effect=_FakeYDL), patch(
                "studio_backend.get_ffmpeg_path", return_value=None
            ), patch("studio_backend.fetch_official_catalog_metadata", return_value=None), patch(
                "studio_backend.fetch_lyrics_lrclib"
            ) as mock_lrc, patch("studio_backend.fetch_thumbnail_bytes", return_value=None), patch(
                "studio_backend.write_metadata"
            ), patch("studio_backend.time.sleep"):
                mock_lrc.return_value.synced_lrc = ""
                mock_lrc.return_value.plain_lyrics = ""
                ok, paths, meta, _err = ctrl._download_and_enrich_item(
                    item, 1, 1, tmp, ffmpeg_path=None, is_single_collection=False
                )
        self.assertTrue(ok)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(paths), 1)
        self.assertIsNotNone(meta)
        assert meta is not None
        self.assertEqual(meta.origin, "Nacional")
        self.assertIn("Nacional", str(paths[0]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
