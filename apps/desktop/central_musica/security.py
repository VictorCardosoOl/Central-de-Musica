"""
Módulo de Segurança, Sanitização e Validação Estrita para Processamento de Mídia.

Cenários de Segurança Cobertos:
1. Prevenção contra Path Traversal (../, ..\\, caminhos absolutos, dispositivos reservados do Windows como CON, PRN, AUX, NUL, COM1-9, LPT1-9, bytes nulos e caracteres proibidos).
2. Validação Estrita de URLs (Whitelist de domínios do YouTube/YouTube Music, bloqueio de esquemas file://, javascript:, data:, ftp:// e SSRF em IPs privados/loopback).
3. Prevenção contra Command Injection (proibição de shell=True, validação de argumentos iniciados por '-' quando passados a binários externos e uso da API Python nativa do yt_dlp/mutagen).
4. Validação e Sanitização de Capas/Imagens Malformadas (limite de bytes, prevenção contra Decompression Bomb do Pillow, verificação de cabeçalho de imagem, conversão segura para RGB e recorte quadrado 1:1).
5. Controle de Rate Limiting / Backoff e Detecção de DRM / Conteúdo Restrito.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

# Proteção contra Decompression Bomb (Zip Bomb em imagens)
Image.MAX_IMAGE_PIXELS = 25_000_000  # Máx ~5000x5000 px
MAX_IMAGE_BYTES = 15 * 1024 * 1024   # Máx 15 MB por capa

ALLOWED_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

URLKind = Literal["video", "playlist", "artist", "search", "invalid"]


@dataclass(frozen=True)
class URLAnalysisResult:
    is_valid: bool
    kind: URLKind
    normalized_url: str
    reason: str
    video_id: str | None = None
    playlist_id: str | None = None
    channel_handle: str | None = None
    is_youtube_music: bool = False


class SecurityError(ValueError):
    """Exceção levantada quando uma verificação de segurança falha."""


def analyze_and_validate_url(raw_url: str, allow_search_query: bool = False) -> URLAnalysisResult:
    """
    Valida estritamente a URL contra SSRF, esquemas locais, injeção de flags CLI
    e classifica o tipo de URL:
    - 'video': Vídeo único (watch?v=..., youtu.be/..., shorts/...)
    - 'playlist': Playlist explícita (playlist?list=... ou watch?v=...&list=...)
    - 'artist': Página de canal / artista (@handle, /channel/..., /c/..., /user/...)
    - 'search': Termo de busca textual (apenas quando `allow_search_query=True`)
    """
    if not raw_url or not isinstance(raw_url, str):
        return URLAnalysisResult(False, "invalid", "", "URL vazia.")

    cleaned = raw_url.strip()

    # Bloqueia caracteres de controle, quebras de linha ou byte nulo
    if any(ord(c) < 32 or ord(c) == 127 for c in cleaned):
        return URLAnalysisResult(
            False, "invalid", "", "URL contém caracteres de controle inválidos."
        )

    # Previne Option/Argument Injection caso a string jamais chegue a um CLI
    if cleaned.startswith("-"):
        return URLAnalysisResult(
            False, "invalid", "", "URL inválida (iniciada com hífen/flag)."
        )

    # Se não parece uma URL (não tem '://' e não começa com 'javascript:'/'file:'/'data:')
    # e `allow_search_query=True`, valida como termo de busca seguro no YouTube
    if allow_search_query and "://" not in cleaned and not re.match(r"^[a-zA-Z0-9+.-]+:", cleaned):
        # Bloqueia se parecer tentativa de path traversal ou IP direto
        if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
            return URLAnalysisResult(
                False, "invalid", "", "Termo de busca contém caracteres de caminho inválidos."
            )
        safe_query = re.sub(r"[<>\"'|?*]+", " ", cleaned).strip()[:120]
        if len(safe_query) >= 2:
            return URLAnalysisResult(
                True,
                "search",
                f"ytsearch12:{safe_query}",
                f"Busca direta no YouTube por: '{safe_query}'",
            )

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        return URLAnalysisResult(
            False,
            "invalid",
            "",
            f"Esquema '{parsed.scheme or 'vazio'}' não permitido. Use https://.",
        )

    if parsed.username or parsed.password:
        return URLAnalysisResult(
            False, "invalid", "", "Credenciais embutidas na URL não são permitidas."
        )

    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        return URLAnalysisResult(False, "invalid", "", "Domínio ausente na URL.")

    # Bloqueia IPs literais (IPv4/IPv6) para evitar SSRF em rede local
    try:
        ip_obj = ipaddress.ip_address(host)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
        ):
            return URLAnalysisResult(
                False, "invalid", "", "Acesso a endereços IP locais/privados bloqueado (SSRF)."
            )
        return URLAnalysisResult(
            False, "invalid", "", "Endereços IP diretos não são permitidos."
        )
    except ValueError:
        pass

    if host not in ALLOWED_HOSTS:
        return URLAnalysisResult(
            False,
            "invalid",
            "",
            f"Domínio '{host}' fora da lista permitida (apenas YouTube / YouTube Music).",
        )

    path = parsed.path or "/"
    query = parse_qs(parsed.query)

    list_id = query.get("list", [None])[0]
    v_id = query.get("v", [None])[0]

    is_ytm = host == "music.youtube.com"

    # youtu.be/<video_id>
    if host in ("youtu.be", "www.youtu.be"):
        short_id = path.strip("/").split("/")[0]
        if not short_id or not re.match(r"^[A-Za-z0-9_-]{6,20}$", short_id):
            return URLAnalysisResult(False, "invalid", "", "ID de vídeo curto inválido.")
        # Ignora mixes automáticos de rádio do YouTube (RD...) em links curtos de vídeo único
        if list_id and re.match(r"^[A-Za-z0-9_-]{10,64}$", list_id) and not list_id.startswith("RD"):
            canonical_pl = f"https://www.youtube.com/playlist?list={list_id}"
            return URLAnalysisResult(
                True, "playlist", canonical_pl, "Playlist detectada via link curto.", video_id=short_id, playlist_id=list_id, is_youtube_music=is_ytm
            )
        return URLAnalysisResult(
            True, "video", f"https://www.youtube.com/watch?v={short_id}", "Vídeo único detectado.", video_id=short_id, is_youtube_music=is_ytm
        )

    # /playlist?list=...
    if path.startswith("/playlist"):
        if list_id and re.match(r"^[A-Za-z0-9_-]{2,64}$", list_id):
            canonical_pl = f"https://www.youtube.com/playlist?list={list_id}"
            return URLAnalysisResult(
                True, "playlist", canonical_pl, "Playlist completa detectada.", playlist_id=list_id, is_youtube_music=is_ytm
            )
        return URLAnalysisResult(False, "invalid", "", "ID de playlist ausente ou malformado.")

    # /watch?v=... (com ou sem list=...)
    if path.startswith("/watch"):
        if list_id and not v_id:
            canonical_pl = f"https://www.youtube.com/playlist?list={list_id}"
            return URLAnalysisResult(
                True, "playlist", canonical_pl, "Playlist detectada.", playlist_id=list_id, is_youtube_music=is_ytm
            )
        if v_id and re.match(r"^[A-Za-z0-9_-]{6,20}$", v_id):
            # Se tiver list= e NÃO for um Mix de Rádio automático do YouTube (RD... / UL...),
            # normaliza diretamente para a URL canônica da playlist para que o yt-dlp extraia
            # APENAS as músicas da playlist e nunca pegue vídeos aleatórios da página!
            if list_id and re.match(r"^[A-Za-z0-9_-]{2,64}$", list_id) and not list_id.startswith(("RD", "UL")):
                canonical_pl = f"https://www.youtube.com/playlist?list={list_id}"
                return URLAnalysisResult(
                    True,
                    "playlist",
                    canonical_pl,
                    "Playlist / Álbum detectado.",
                    video_id=v_id,
                    playlist_id=list_id,
                    is_youtube_music=is_ytm,
                )
            return URLAnalysisResult(
                True, "video", f"https://www.youtube.com/watch?v={v_id}", "Vídeo único detectado.", video_id=v_id, is_youtube_music=is_ytm
            )
        return URLAnalysisResult(False, "invalid", "", "Parâmetro 'v' do vídeo ausente ou inválido.")

    # /shorts/<id> ou /live/<id>
    shorts_match = re.match(r"^/(?:shorts|live|embed)/([A-Za-z0-9_-]{6,20})/?", path)
    if shorts_match:
        return URLAnalysisResult(
            True, "video", cleaned, "Vídeo único detectado.", video_id=shorts_match.group(1), is_youtube_music=is_ytm
        )

    # /channel/UC... (YouTube ou YouTube Music artista)
    channel_match = re.match(
        r"^/(?:@[\w.\-]+|channel/[A-Za-z0-9_-]+|c/[\w.\-]+|user/[\w.\-]+)(?:/.*)?$",
        path,
    )
    if channel_match:
        parts = [p for p in path.strip("/").split("/") if p]
        handle = parts[1] if len(parts) >= 2 and parts[0] in ("channel", "c", "user") else (parts[0] if parts else "")
        return URLAnalysisResult(
            True,
            "artist",
            cleaned,
            "Página de artista/canal detectada.",
            channel_handle=handle,
            is_youtube_music=is_ytm,
        )

    # YouTube Music /browse/MPAD... ou /browse/UC... (página de artista ou álbum)
    browse_match = re.match(r"^/browse/([A-Za-z0-9_-]+)$", path)
    if browse_match:
        b_id = browse_match.group(1)
        if b_id.startswith("MPREb_"):
            return URLAnalysisResult(
                True, "playlist", cleaned, "Álbum do YouTube Music detectado.", playlist_id=b_id, is_youtube_music=is_ytm
            )
        return URLAnalysisResult(
            True, "artist", cleaned, "Artista/Canal do YouTube Music detectado.", channel_handle=b_id, is_youtube_music=is_ytm
        )

    return URLAnalysisResult(
        False,
        "invalid",
        "",
        "Formato de caminho do YouTube não reconhecido. Insira um link de vídeo, playlist, álbum ou canal/@artista.",
    )


def sanitize_filename_component(name: str, fallback: str = "Desconhecido", max_length: int = 110) -> str:
    """
    Sanitiza um componente individual de nome de arquivo/pasta (ex: Nome do Artista, Álbum ou Faixa)
    prevenindo Path Traversal, nomes reservados do Windows, caracteres de controle e caracteres ilegais.
    """
    if not name or not isinstance(name, str):
        return fallback

    # Remove bytes nulos e caracteres de controle ASCII (0x00 - 0x1F, 0x7F)
    cleaned = "".join(ch for ch in name if ord(ch) >= 32 and ord(ch) != 127)

    # Substitui separadores de diretório e caracteres proibidos no Windows/macOS/Linux
    # Proibidos: < > : " / \ | ? *
    cleaned = re.sub(r'[<>:"/\\|?*]+', " - ", cleaned)

    # Remove sequências de pontos de traversal ("..")
    cleaned = re.sub(r"\.{2,}", ".", cleaned)

    # Normaliza espaços múltiplos
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Remove pontos e espaços nas extremidades (o Windows corrompe pastas terminadas em ponto/espaço)
    cleaned = cleaned.strip(". ")

    if not cleaned:
        cleaned = fallback

    # Verifica nomes de dispositivos reservados do Windows (mesmo com extensão, ex: CON.mp3)
    stem = cleaned.split(".")[0].upper().strip()
    if stem in WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    # Limita o tamanho para evitar MAX_PATH (260 chars no Windows)
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(". ")

    return cleaned or fallback


def build_safe_media_path(
    base_dir: str | Path,
    album_artist: str,
    year: str | int | None,
    album: str,
    track_number: int | None,
    title: str,
    ext: str,
    flat_single: bool = False,
    origin: str | None = None,
    genre: str | None = None,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    is_instrumental: bool = False,
    composer: str = "",
) -> Path:
    """
    Constrói o caminho padronizado de mídia suportando múltiplos templates seguros:
    - 'nacional_artista' (Padrão Agrupado por Artista):
      Nacional (ou Internacional) / Artista / Faixa.ext (instrumentais: Compositor - Faixa.ext)
    - 'artista':
      Artista / Faixa.ext (instrumentais: Compositor - Faixa.ext)
    - 'nacional_artista_album':
      Nacional (ou Internacional) / Artista do Álbum / (Ano) Álbum / 01 - Faixa.ext
    - 'nacional_genero_artista_album':
      Nacional (ou Internacional) / Gênero Musical / Artista do Álbum / (Ano) Álbum / 01 - Faixa.ext
    - 'genero_artista_album':
      Gênero Musical / Artista do Álbum / (Ano) Álbum / 01 - Faixa.ext
    - 'artista_album':
      Artista do Álbum / (Ano) Álbum / 01 - Faixa.ext
    - 'custom':
      Template livre sanitizado segmento a segmento ({origin}/{album_artist}/{album}/{track} - {title})
    Garante matematicamente via Path.resolve().is_relative_to() que nenhum Path Traversal escape de `base_dir`.
    """
    root = Path(base_dir).resolve()

    safe_origin = sanitize_filename_component(
        origin if origin in ("Nacional", "Internacional") else (origin or "Internacional"),
        fallback="Internacional",
        max_length=30,
    )
    safe_genre = sanitize_filename_component(genre or "Rock", fallback="Rock", max_length=50)
    safe_artist = sanitize_filename_component(album_artist, fallback="Artista Desconhecido", max_length=70)
    safe_album = sanitize_filename_component(album, fallback="Singles", max_length=80)
    safe_title = sanitize_filename_component(title, fallback="Faixa", max_length=100)
    safe_ext = re.sub(r"[^a-zA-Z0-9]", "", ext or "mp3").lower() or "mp3"

    folder_artist = safe_artist
    if is_instrumental and composer and composer.strip():
        safe_composer = sanitize_filename_component(composer.strip(), fallback=safe_artist, max_length=65)
        t_low = safe_title.lower()
        c_low = safe_composer.lower()
        already_prefixed = (
            t_low.startswith(c_low + " - ")
            or t_low.startswith(c_low + " – ")
            or t_low.startswith(c_low + ": ")
        )
        if not already_prefixed:
            last_name = safe_composer.split()[-1].strip(",.").lower()
            if len(last_name) >= 4 and any(t_low.startswith(last_name + sep) for sep in (" - ", " – ", ": ")):
                already_prefixed = True
        if not already_prefixed:
            safe_title = sanitize_filename_component(
                f"{safe_composer} - {safe_title}",
                fallback=safe_title,
                max_length=120,
            )
        folder_artist = safe_composer

    year_str = str(year).strip()[:4] if year else ""
    if year_str and re.match(r"^\d{4}$", year_str):
        album_folder = f"({year_str}) {safe_album}"
    else:
        album_folder = safe_album

    album_folder = sanitize_filename_component(album_folder, fallback="Singles", max_length=90)
    track_str = f"{int(track_number):02d}" if (track_number is not None and int(track_number) > 0) else ""

    if folder_template in ("nacional_artista", "artista"):
        file_name = sanitize_filename_component(f"{safe_title}.{safe_ext}", fallback=f"Faixa.{safe_ext}", max_length=130)
    elif track_str:
        file_name = sanitize_filename_component(f"{track_str} - {safe_title}.{safe_ext}", fallback=f"01 - Faixa.{safe_ext}", max_length=130)
    else:
        file_name = sanitize_filename_component(f"{safe_title}.{safe_ext}", fallback=f"Faixa.{safe_ext}", max_length=130)

    if flat_single:
        candidate = (root / file_name).resolve()
    elif folder_template == "nacional_artista":
        candidate = (root / safe_origin / folder_artist / file_name).resolve()
    elif folder_template == "artista":
        candidate = (root / folder_artist / file_name).resolve()
    elif folder_template == "nacional_artista_album" or (origin and folder_template == "artista_album"):
        candidate = (root / safe_origin / safe_artist / album_folder / file_name).resolve()
    elif folder_template == "nacional_genero_artista_album":
        candidate = (root / safe_origin / safe_genre / safe_artist / album_folder / file_name).resolve()
    elif folder_template == "genero_artista_album":
        candidate = (root / safe_genre / safe_artist / album_folder / file_name).resolve()
    elif folder_template == "genero_ano_album":
        year_album_artist = sanitize_filename_component(f"{album_folder} - {safe_artist}", fallback=album_folder, max_length=110)
        candidate = (root / safe_origin / safe_genre / year_album_artist / file_name).resolve()
    elif folder_template == "custom" and custom_template.strip():
        tokens = {
            "{origin}": safe_origin,
            "{genre}": safe_genre,
            "{album_artist}": folder_artist,
            "{artist}": folder_artist,
            "{year}": year_str or "0000",
            "{album}": album_folder,
            "{track}": track_str or "01",
            "{title}": safe_title,
        }
        raw_rel = custom_template.replace("\\", "/").strip("/")
        parts = [p for p in raw_rel.split("/") if p.strip()]
        built_segments: list[str] = []
        for idx_p, seg in enumerate(parts):
            for tk_k, tk_v in tokens.items():
                seg = seg.replace(tk_k, tk_v)
            if idx_p == len(parts) - 1 and not seg.lower().endswith(f".{safe_ext}"):
                seg = f"{seg}.{safe_ext}"
            built_segments.append(sanitize_filename_component(seg, fallback="Pasta", max_length=120))
        candidate = root.joinpath(*built_segments).resolve() if built_segments else (root / file_name).resolve()
    else:
        candidate = (root / safe_artist / album_folder / file_name).resolve()

    # Barreira criptográfica/estrutural contra Path Traversal
    if not candidate.is_relative_to(root):
        raise SecurityError(
            f"Tentativa de Path Traversal bloqueada: '{candidate}' escapa de '{root}'."
        )

    return candidate


def process_and_crop_cover_art(raw_bytes: bytes, target_size: int = 800) -> bytes:
    """
    Valida bytes de imagem contra arquivos malformados ou Decompression Bombs,
    converte para RGB puro (sem metadados EXIF maliciosos) e realiza o recorte
    central quadrado 1:1 (exigido por Apple Music, Spotify, Plex e Poweramp).
    Retorna JPEG otimizado em bytes.
    """
    if not raw_bytes or not isinstance(raw_bytes, (bytes, bytearray)):
        raise SecurityError("Dados de capa vazios.")

    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise SecurityError(
            f"Imagem de capa excede o limite de segurança ({len(raw_bytes)} bytes > {MAX_IMAGE_BYTES} bytes)."
        )

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()

        with Image.open(BytesIO(raw_bytes)) as img:
            img.load()
            width, height = img.size
            if width <= 0 or height <= 0:
                raise SecurityError("Dimensões de imagem inválidas.")
            if width * height > Image.MAX_IMAGE_PIXELS:
                raise SecurityError("Imagem excede o número máximo de pixels permitido.")

            rgb_img = img.convert("RGB")

            # Recorte quadrado 1:1 centralizado (center crop)
            min_side = min(width, height)
            left = (width - min_side) // 2
            top = (height - min_side) // 2
            right = left + min_side
            bottom = top + min_side
            square_img = rgb_img.crop((left, top, right, bottom))

            if min_side != target_size:
                square_img = square_img.resize(
                    (target_size, target_size), Image.Resampling.LANCZOS
                )

            out_buf = BytesIO()
            square_img.save(
                out_buf,
                format="JPEG",
                quality=92,
                optimize=True,
                progressive=False,
                subsampling=0,
            )
            return out_buf.getvalue()
    except SecurityError:
        raise
    except Exception as exc:
        raise SecurityError(f"Imagem de capa malformada ou corrompida: {exc}") from exc


def get_default_music_library_dir() -> Path:
    """
    Retorna a pasta padrão da biblioteca musical dentro da pasta 'Músicas' nativa do usuário
    (ex: C:\\Users\\<Usuario>\\Music\\CentralDeMusica no Windows).
    """
    music_root = Path.home() / "Music"
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                raw_val, _ = winreg.QueryValueEx(key, "My Music")
                if raw_val:
                    expanded = Path(os.path.expandvars(str(raw_val)))
                    if str(expanded).strip():
                        music_root = expanded
        except Exception:
            pass
    return (music_root / "CentralDeMusica").resolve()


def validate_proxy_url(proxy_url: str) -> str:
    """
    Valida estritamente URLs de proxy (HTTP/HTTPS/SOCKS5), bloqueando caracteres de controle,
    flags de linha de comando e formatos malformados. Retorna string vazia se `proxy_url` for vazio.
    """
    raw = (proxy_url or "").strip()
    if not raw:
        return ""
    if any(ord(c) < 32 or ord(c) == 127 for c in raw) or raw.startswith("-"):
        raise SecurityError("URL de proxy contém caracteres inválidos.")
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https", "socks5", "socks5h"):
        raise SecurityError("Esquema de proxy não suportado. Use http://, https:// ou socks5://.")
    host = (parsed.hostname or "").strip()
    if not host:
        raise SecurityError("Host do proxy ausente.")
    try:
        port = parsed.port
        if port is not None and not (1 <= port <= 65535):
            raise SecurityError("Porta do proxy fora do intervalo válido (1-65535).")
    except ValueError as exc:
        raise SecurityError("Porta do proxy inválida.") from exc
    return raw


def classify_extraction_error(error_message: str) -> str:
    """
    Analisa mensagens de erro do yt-dlp/rede e retorna uma mensagem amigável e
    precisa para conteúdos protegidos por DRM, restrição de idade, bloqueio geográfico,
    vídeo privado ou rate-limit (HTTP 429).
    """
    msg_lower = (error_message or "").lower()

    if "drm" in msg_lower or "widevine" in msg_lower or "encrypted" in msg_lower:
        return "Conteúdo protegido por DRM (Widevine/PlayReady). O download não é permitido."
    if "429" in msg_lower or "too many requests" in msg_lower or "rate limit" in msg_lower:
        return "Limite de requisições atingido (HTTP 429 - Rate Limit). O sistema aplicará pausa automática."
    if "private video" in msg_lower or "vídeo privado" in msg_lower:
        return "Este vídeo é privado e não pode ser acessado."
    if "sign in to confirm your age" in msg_lower or "age-restricted" in msg_lower:
        return "Conteúdo com restrição de idade (requer autenticação)."
    if "not available in your country" in msg_lower or "geo" in msg_lower:
        return "Conteúdo bloqueado geograficamente na sua região."
    if "video unavailable" in msg_lower or "has been removed" in msg_lower:
        return "Vídeo indisponível ou removido pelo autor."
    if "members-only" in msg_lower or "join this channel" in msg_lower:
        return "Conteúdo exclusivo para membros pagos do canal."

    return f"Erro ao processar mídia: {error_message[:180]}"


class RateLimiter:
    """
    Controlador de taxa de requisições com intervalo mínimo e Exponential Backoff
    para evitar bloqueios HTTP 429 ao processar playlists ou páginas de artistas.
    """

    def __init__(self, min_interval_sec: float = 1.0, max_retries: int = 3):
        self.min_interval_sec = max(0.1, float(min_interval_sec))
        self.max_retries = max(1, int(max_retries))
        self._last_call = 0.0

    def wait_next_slot(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < self.min_interval_sec:
            time.sleep(self.min_interval_sec - elapsed)
        self._last_call = time.monotonic()

    def compute_backoff(self, attempt: int) -> float:
        """Retorna o tempo de espera exponencial para a tentativa `attempt` (1-based)."""
        return min(30.0, self.min_interval_sec * (2 ** max(0, attempt - 1)))
