from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import _bootstrap  # noqa: F401
from app import SingleInstanceGuard, install_global_crash_hooks
from build_exe import build_pyinstaller_cmd, render_windows_version_info
from diagnostics import APP_VERSION, export_diagnostic_bundle, sanitize_diagnostic_text
from library_db import MediaHistoryDB, SCHEMA_VERSION


class Phase1HardeningTestSuite(unittest.TestCase):
    def test_sqlite_schema_versioning_and_automatic_backup_before_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "library_history.db"
            # Cria banco legado com user_version = 0 contendo tabela e dados reais
            with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
                conn.execute(
                    """
                    CREATE TABLE download_history (
                        video_id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        artist TEXT NOT NULL,
                        album TEXT NOT NULL,
                        isrc TEXT DEFAULT '',
                        file_path TEXT NOT NULL,
                        media_format TEXT NOT NULL,
                        downloaded_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "INSERT INTO download_history VALUES ('vid1', 'Sina', 'Djavan', 'Luz', '', 'C:/tmp/sina.mp3', 'mp3', '2026-01-01')"
                )
                conn.execute("PRAGMA user_version = 0")
                conn.commit()

            db = MediaHistoryDB(db_path=db_path)
            self.assertEqual(db.get_schema_version(), SCHEMA_VERSION)
            backups = list((Path(tmp_dir) / "backups").glob("library_history_v0_*.db"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(db.count_fast(), 1)

            # Segunda abertura na mesma versão não deve gerar novo backup duplicado
            db2 = MediaHistoryDB(db_path=db_path)
            self.assertEqual(db2.get_schema_version(), SCHEMA_VERSION)
            backups_after = list((Path(tmp_dir) / "backups").glob("library_history_v0_*.db"))
            self.assertEqual(len(backups_after), 1)

    def test_diagnostic_sanitization_and_zip_bundle_export(self) -> None:
        home_sample = str(Path.home())
        raw = (
            f"Pasta {home_sample}\\Músicas\\faixa.mp3 | "
            f"Usuario C:\\Users\\victor.silva\\Music | "
            f"Proxy http://admin:segredo123@proxy.local:8888 | "
            f"Stream http://127.0.0.1:5000/stream/1?token=SUPER_SECRET_TOKEN"
        )
        cleaned = sanitize_diagnostic_text(raw)
        self.assertNotIn("segredo123", cleaned)
        self.assertNotIn("SUPER_SECRET_TOKEN", cleaned)
        self.assertNotIn("victor.silva", cleaned)
        self.assertIn("<USER_HOME>", cleaned)
        self.assertIn("<REDACTED>", cleaned)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = Path(tmp_dir)
            db = MediaHistoryDB(db_path=tmp_p / "diag.db")
            zip_path = export_diagnostic_bundle(
                output_dir=tmp_p,
                ffmpeg_path=None,
                library_dir=tmp_p,
                db_path=db.db_path,
                schema_version=db.get_schema_version(),
                extra_info={"sample_path": str(Path.home() / "Musica"), "token_url": "http://127.0.0.1:1/x?token=ABC"},
            )
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertEqual(names, {"system_report.json", "recent_logs.txt"})
                report = json.loads(zf.read("system_report.json").decode("utf-8"))
                self.assertEqual(report["app_version"], APP_VERSION)
                self.assertEqual(report["schema_version"], SCHEMA_VERSION)
                self.assertNotIn("ABC", json.dumps(report))

    def test_single_instance_mutex_blocks_second_instance_until_release(self) -> None:
        mutex_name = f"Local\\CentralDeMusica_TestMutex_{os.getpid()}"
        g1 = SingleInstanceGuard(mutex_name=mutex_name)
        g2 = SingleInstanceGuard(mutex_name=mutex_name)
        try:
            self.assertTrue(g1.acquire())
            if os.name == "nt":
                self.assertFalse(g2.acquire())
            g1.release()
            self.assertTrue(g2.acquire())
        finally:
            g1.release()
            g2.release()

    def test_global_crash_hook_logs_unhandled_exception(self) -> None:
        import threading

        orig_sys_hook = sys.excepthook
        orig_thr_hook = threading.excepthook
        try:
            install_global_crash_hooks(show_dialog=False)
            with patch("app.log_event") as mocked_log:
                try:
                    raise RuntimeError("falha simulada sem console")
                except RuntimeError as exc:
                    sys.excepthook(type(exc), exc, exc.__traceback__)
                mocked_log.assert_called_once()
                lvl, msg = mocked_log.call_args[0]
                self.assertEqual(lvl, "ERROR")
                self.assertIn("falha simulada sem console", msg)
        finally:
            sys.excepthook = orig_sys_hook
            threading.excepthook = orig_thr_hook

    def test_build_exe_flags_noupx_version_info_and_exclusions(self) -> None:
        root = Path(__file__).resolve().parent.parent
        cmd = build_pyinstaller_cmd(
            project_dir=root,
            ui_dir=root / "packages" / "studio-ui",
            ffmpeg_local=root / "ffmpeg.exe",
            version_file=root / "_version_info.tmp.txt",
        )
        for required in ("--onedir", "--windowed", "--noupx", "--version-file", "tkinter", "pytest"):
            self.assertIn(required, cmd)

        v_info = render_windows_version_info("7.2.1")
        self.assertIn("Central Studio Pro", v_info)
        self.assertIn("(7, 2, 1, 0)", v_info)
        self.assertIn("CentralDeMusica.exe", v_info)

    def test_app_icon_assets_chrome_palette_and_installer_wiring(self) -> None:
        from PIL import Image
        from central_musica.window_chrome import THEME_CHROME_PALETTES, hex_to_colorref

        root = Path(__file__).resolve().parent.parent
        ico_path = root / "assets" / "central_studio.ico"
        svg_path = root / "packages" / "studio-ui" / "assets" / "favicon.svg"
        png_path = root / "packages" / "studio-ui" / "assets" / "app_icon.png"

        self.assertTrue(ico_path.is_file())
        self.assertTrue(svg_path.is_file())
        self.assertTrue(png_path.is_file())

        with Image.open(ico_path) as ico:
            sizes = set(ico.info.get("sizes") or [])
            self.assertGreaterEqual(len(sizes), 5)
            self.assertIn((16, 16), sizes)
            self.assertIn((256, 256), sizes)

        self.assertEqual(hex_to_colorref("#0F1F18"), 0x00181F0F)
        for theme_key in ("alabaster", "crystal", "editorial"):
            self.assertIn(theme_key, THEME_CHROME_PALETTES)

        cmd = build_pyinstaller_cmd(
            project_dir=root,
            ui_dir=root / "packages" / "studio-ui",
            ffmpeg_local=root / "ffmpeg.exe",
            version_file=root / "_version_info.tmp.txt",
        )
        self.assertIn("--icon", cmd)
        self.assertIn(str(ico_path), cmd)
        self.assertIn(f"{root / 'assets'};assets/", cmd)

        iss_txt = (root / "apps" / "desktop" / "installer" / "CentralDeMusica.iss").read_text(encoding="utf-8")
        self.assertIn(r"SetupIconFile=..\..\..\assets\central_studio.ico", iss_txt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
