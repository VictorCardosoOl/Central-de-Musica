"""Bootstrap compartilhado para localizar módulos do Monorepo durante os testes unittest."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DESKTOP_DIR = REPO_ROOT / "apps" / "desktop"
CORE_DIR = DESKTOP_DIR / "central_musica"
UI_DIR = REPO_ROOT / "packages" / "studio-ui"

for _entry in (str(DESKTOP_DIR), str(CORE_DIR), str(REPO_ROOT)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)
