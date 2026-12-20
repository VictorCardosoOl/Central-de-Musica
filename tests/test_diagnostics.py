from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import _bootstrap  # noqa: F401
from diagnostics import (
    APP_VERSION,
    export_diagnostic_bundle,
    log_event,
    read_recent_logs,
    run_system_diagnostics,
    sanitize_diagnostic_text,
)


class DiagnosticsTestSuite(unittest.TestCase):
    def test_logging_and_diagnostics_report_structure(self) -> None:
        log_event("INFO", "teste-unitario-info")
        log_event("WARNING", "teste-unitario-warn")
        log_event("DEBUG", "teste-unitario-debug")
        logs = read_recent_logs(200)
        joined = "\n".join(logs)
        self.assertIn("teste-unitario-info", joined)
        self.assertIn("teste-unitario-warn", joined)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            db_p = tmp_p / "diag_test.db"
            db_p.write_bytes(b"sqlite-placeholder")
            res = run_system_diagnostics(
                ffmpeg_path=None,
                library_dir=tmp_p,
                db_path=db_p,
                check_network=False,
            )
            self.assertIn("healthy", res)
            self.assertGreaterEqual(len(res["checks"]), 4)
            names = [c["name"] for c in res["checks"]]
            self.assertTrue(any("FFmpeg" in n for n in names))
            self.assertTrue(any("SQLite" in n for n in names))

    def test_sanitize_and_export_bundle_redacts_secrets(self) -> None:
        raw = r"C:\Users\joao.oliveira\AppData http://user:pass99@proxy.test:8080 /stream/a?token=TOK123"
        san = sanitize_diagnostic_text(raw)
        self.assertNotIn("joao.oliveira", san)
        self.assertNotIn("pass99", san)
        self.assertNotIn("TOK123", san)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            zip_p = export_diagnostic_bundle(
                output_dir=tmp_p,
                ffmpeg_path=None,
                library_dir=tmp_p,
                db_path=tmp_p / "missing.db",
                schema_version=2,
                extra_info={"proxy": "http://u:secret@127.0.0.1:9090"},
            )
            with zipfile.ZipFile(zip_p, "r") as zf:
                report = json.loads(zf.read("system_report.json").decode("utf-8"))
                self.assertEqual(report["app_version"], APP_VERSION)
                self.assertEqual(report["schema_version"], 2)
                self.assertNotIn("secret", json.dumps(report))


if __name__ == "__main__":
    unittest.main(verbosity=2)
