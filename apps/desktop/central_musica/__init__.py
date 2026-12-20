"""Pacote modular `central_musica` (infraestrutura, curadoria, API desktop e atualizações)."""

from central_musica.runtime_utils import (
    QueueCancelledError,
    get_ffmpeg_path,
    get_resource_base_dir,
    open_in_windows_explorer,
)
from central_musica.update_checker import check_github_release_update, is_newer_version, parse_semver
from central_musica.version import APP_VERSION, GITHUB_REPO

__all__ = [
    "APP_VERSION",
    "GITHUB_REPO",
    "QueueCancelledError",
    "check_github_release_update",
    "get_ffmpeg_path",
    "get_resource_base_dir",
    "is_newer_version",
    "open_in_windows_explorer",
    "parse_semver",
]
