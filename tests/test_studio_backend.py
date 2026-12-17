from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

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

        iss_txt = (root / "installer" / "CentralDeMusica.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", iss_txt)
        self.assertIn("CentralDeMusica.exe", iss_txt)

        cmd = build_pyinstaller_cmd(
            project_dir=root,
            ui_dir=root / "ui",
            ffmpeg_local=root / "ffmpeg.exe",
            version_file=root / "_v.txt",
        )
        self.assertIn("--paths", cmd)
        self.assertIn(str(root / "src"), cmd)

        import inspect
        from central_musica.desktop_api import StudioDesktopAPI

        api_methods = {
            name
            for name, _ in inspect.getmembers(StudioDesktopAPI, predicate=inspect.isfunction)
            if not name.startswith("_")
        }
        ui_dir = root / "ui"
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
