"""Verificador assíncrono de atualizações via GitHub Releases (SemVer)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from central_musica.version import APP_VERSION, GITHUB_REPO


def parse_semver(tag: str) -> tuple[int, int, int]:
    """Converte tags como 'v7.1.0' ou '7.0.2-beta' em tupla numérica `(7, 1, 0)`."""
    cleaned = (tag or "").strip().lstrip("vV")
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    nums: list[int] = []
    for part in core.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Retorna True se `latest` for estritamente maior que `current`."""
    return parse_semver(latest) > parse_semver(current)


def check_github_release_update(
    current_version: str = APP_VERSION,
    repo: str = GITHUB_REPO,
    timeout: float = 4.0,
) -> dict[str, Any]:
    """Consulta o último release público no GitHub de forma resiliente e sem lançar exceções."""
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    fallback_url = f"https://github.com/{repo}/releases"
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": f"CentralStudioPro/{current_version}",
            "Accept": "application/vnd.github+json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "current_version": current_version,
                "latest_version": current_version,
                "update_available": False,
                "release_url": fallback_url,
                "release_notes": "Nenhum release publicado ainda neste repositório.",
                "error": "",
            }
        return {
            "ok": False,
            "current_version": current_version,
            "latest_version": current_version,
            "update_available": False,
            "release_url": fallback_url,
            "release_notes": "",
            "error": f"Erro HTTP {exc.code} ao consultar releases.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "current_version": current_version,
            "latest_version": current_version,
            "update_available": False,
            "release_url": fallback_url,
            "release_notes": "",
            "error": f"Sem conexão para verificar atualizações: {exc}",
        }

    latest_tag = str(payload.get("tag_name") or payload.get("name") or current_version).strip()
    latest_clean = latest_tag.lstrip("vV") or current_version
    release_url = str(payload.get("html_url") or fallback_url)
    notes = str(payload.get("body") or "")[:1200]
    return {
        "ok": True,
        "current_version": current_version,
        "latest_version": latest_clean,
        "update_available": is_newer_version(latest_clean, current_version),
        "release_url": release_url,
        "release_notes": notes,
        "error": "",
    }
