"""
Gerenciador de Detecção Inteligente de URLs e Extração de Mídia:
- Vídeo Único: extrai preview completo (capa 1:1, título, canal, duração, capítulos, ano) e processa apenas o item.
- Playlist / Álbum: lista todos os itens de forma rápida (extract_flat='in_playlist'), marca/ignora entradas indisponíveis ([Private video], [Deleted video]) sem travar a fila.
- Página de Artista / Canal: agrupa resultados por categoria ('Álbuns', 'Singles', 'Vídeos') e deduplica por video_id / playlist_id antes do processamento.
"""

from __future__ import annotations

import json
import re
import shutil
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yt_dlp


def _cookie_opts(cookies_file: str = "") -> dict[str, str]:
    c = (cookies_file or "").strip()
    if c and Path(c).is_file():
        return {"cookiefile": c}
    return {}


def _upgrade_google_thumb(url: str) -> str:
    """Atualiza miniaturas do YouTube Music (lh3/yt3.googleusercontent.com) para 1000×1000 quadrada."""
    u = str(url or "").strip()
    if not u:
        return ""
    if "googleusercontent.com" in u or "ggpht.com" in u:
        u = re.sub(r"=w\d+-h\d+[^?#]*", "=w1000-h1000-l90-rj", u)
        u = re.sub(r"=s\d+[^?#]*", "=s1000-l90-rj", u)
    return u


def _ytmusic_innertube_browse(browse_id: str, params: str = "", timeout: int = 10) -> dict[str, Any] | None:
    """Consulta o endpoint público InnerTube WEB_REMIX do YouTube Music para listar Álbuns, EPs e Singles."""
    if not browse_id:
        return None
    payload: dict[str, Any] = {
        "browseId": browse_id,
        "context": {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "2.20260101.00.00",
                "hl": "pt",
                "gl": "BR",
            }
        },
    }
    if params:
        payload["params"] = params
    try:
        req = urllib.request.Request(
            "https://music.youtube.com/youtubei/v1/browse?prettyPrint=false",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Origin": "https://music.youtube.com",
                "Referer": "https://music.youtube.com/",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _ytm_text(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    if "simpleText" in obj:
        return str(obj["simpleText"] or "")
    runs = obj.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict))
    return ""


def _extract_ytm_release_card(item: dict[str, Any], default_type: str = "Álbum") -> dict[str, Any] | None:
    card = item.get("musicTwoRowItemRenderer") if isinstance(item, dict) else None
    if not isinstance(card, dict):
        return None
    title = _ytm_text(card.get("title")).strip()
    if not title:
        return None
    subtitle = _ytm_text(card.get("subtitle")).strip()
    sub_low = subtitle.lower()
    rel_type = default_type
    if re.search(r"\bep\b", sub_low):
        rel_type = "EP"
    elif re.search(r"\bsingle\b", sub_low):
        rel_type = "Single"
    elif re.search(r"\b(?:album|álbum)\b", sub_low):
        rel_type = "Álbum"
    year_m = re.search(r"\b(19\d{2}|20\d{2})\b", subtitle)
    year = year_m.group(1) if year_m else ""

    nav_ep = card.get("navigationEndpoint") or {}
    browse_ep = nav_ep.get("browseEndpoint") or {}
    browse_id = str(browse_ep.get("browseId") or "")
    playlist_id = ""
    overlay = ((card.get("thumbnailOverlay") or {}).get("musicItemThumbnailOverlayRenderer") or {})
    play_ep = ((((overlay.get("content") or {}).get("musicPlayButtonRenderer") or {}).get("playNavigationEndpoint")) or {})
    wp_ep = play_ep.get("watchPlaylistEndpoint") or {}
    if wp_ep.get("playlistId"):
        playlist_id = str(wp_ep["playlistId"])

    thumbs = (((card.get("thumbnailRenderer") or {}).get("musicThumbnailRenderer") or {}).get("thumbnail") or {}).get("thumbnails") or []
    thumb_url = _upgrade_google_thumb(str(thumbs[-1].get("url") or "")) if thumbs else ""

    if not playlist_id and not browse_id:
        return None
    return {
        "title": title,
        "year": year,
        "release_type": rel_type,
        "playlist_id": playlist_id,
        "browse_id": browse_id,
        "thumbnail_url": thumb_url,
    }


def _fetch_ytmusic_artist_releases_innertube(channel_id: str, max_releases: int = 100) -> tuple[str, list[dict[str, Any]]]:
    data = _ytmusic_innertube_browse(channel_id)
    if not data:
        return "", []
    hdr = ((data.get("header") or {}).get("musicImmersiveHeaderRenderer") or (data.get("header") or {}).get("musicHeaderRenderer") or {})
    artist_name = _ytm_text(hdr.get("title")).strip()

    tabs = (((data.get("contents") or {}).get("singleColumnBrowseResultsRenderer") or {}).get("tabs")) or []
    sections: list[dict[str, Any]] = []
    for tab in tabs:
        sec_list = (((tab.get("tabRenderer") or {}).get("content") or {}).get("sectionListRenderer") or {}).get("contents") or []
        if sec_list:
            sections.extend(sec_list)

    releases: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add_rel(r: dict[str, Any] | None) -> None:
        if not r or len(releases) >= max_releases:
            return
        key = (r.get("playlist_id") or r.get("browse_id") or r.get("title", "")).lower().strip()
        if not key or key in seen_keys:
            return
        seen_keys.add(key)
        releases.append(r)

    for sec in sections:
        carousel = sec.get("musicCarouselShelfRenderer")
        if not isinstance(carousel, dict):
            continue
        header = ((carousel.get("header") or {}).get("musicCarouselShelfBasicHeaderRenderer") or {})
        hdr_title = _ytm_text(header.get("title")).strip().lower()
        is_albums = any(k in hdr_title for k in ("album", "álbun", "álbum", "albuns"))
        is_singles = any(k in hdr_title for k in ("single", "ep"))
        if not (is_albums or is_singles):
            continue
        default_type = "Single" if is_singles else "Álbum"

        # Verifica se há página completa ("Ver tudo" / "See all") para trazer TODOS os Álbuns e TODOS os Singles & EPs
        more_btn = ((header.get("moreContentButton") or {}).get("buttonRenderer") or {})
        more_ep = (more_btn.get("navigationEndpoint") or {}).get("browseEndpoint") or {}
        if not more_ep:
            title_runs = ((header.get("title") or {}).get("runs")) or []
            if title_runs and isinstance(title_runs[0], dict):
                more_ep = (title_runs[0].get("navigationEndpoint") or {}).get("browseEndpoint") or {}

        collected_from_more = False
        if more_ep.get("browseId"):
            more_data = _ytmusic_innertube_browse(str(more_ep["browseId"]), str(more_ep.get("params") or ""))
            if more_data:
                m_tabs = (((more_data.get("contents") or {}).get("singleColumnBrowseResultsRenderer") or {}).get("tabs")) or []
                for mt in m_tabs:
                    m_secs = (((mt.get("tabRenderer") or {}).get("content") or {}).get("sectionListRenderer") or {}).get("contents") or []
                    for ms in m_secs:
                        grid_items = ((ms.get("gridRenderer") or {}).get("items")) or []
                        for gi in grid_items:
                            card = _extract_ytm_release_card(gi, default_type=default_type)
                            if card:
                                _add_rel(card)
                                collected_from_more = True

        if not collected_from_more:
            for ci in carousel.get("contents") or []:
                _add_rel(_extract_ytm_release_card(ci, default_type=default_type))

    # Resolve playlist_id para itens que só trouxeram browse_id MPREb_
    for r in releases:
        if not r.get("playlist_id") and str(r.get("browse_id") or "").startswith("MPREb_"):
            bdata = _ytmusic_innertube_browse(r["browse_id"])
            if bdata:
                hdr_b = ((bdata.get("header") or {}).get("musicDetailHeaderRenderer") or (bdata.get("header") or {}).get("musicResponsiveHeaderRenderer") or {})
                menu_items = (((hdr_b.get("menu") or {}).get("menuRenderer") or {}).get("items")) or []
                for mi in menu_items:
                    pl_id = ((((mi.get("menuNavigationItemRenderer") or {}).get("navigationEndpoint") or {}).get("watchPlaylistEndpoint")) or {}).get("playlistId")
                    if pl_id:
                        r["playlist_id"] = str(pl_id)
                        break
                if not r["playlist_id"]:
                    m_str = json.dumps(bdata)[:80000]
                    ol_m = re.search(r"(OLAK5uy_[A-Za-z0-9_-]{20,})", m_str)
                    if ol_m:
                        r["playlist_id"] = ol_m.group(1)

    return artist_name, releases


def build_yt_runtime_opts() -> dict[str, Any]:
    """
    Configura runtime JS local (Deno/Node/Bun), EJS remoto e parâmetros resilientes de rede/retry
    para maximizar a taxa de sucesso no yt-dlp.
    """
    opts: dict[str, Any] = {
        "remote_components": ["ejs:github"],
        "socket_timeout": 25,
        "retries": 5,
        "fragment_retries": 6,
        "extractor_retries": 4,
        "file_access_retries": 3,
        "geo_bypass": True,
        "concurrent_fragment_downloads": 1,
    }
    js_runtimes: dict[str, dict[str, str]] = {}
    for rt_name in ("deno", "node", "bun"):
        exe_path = shutil.which(rt_name)
        if exe_path:
            js_runtimes[rt_name] = {"path": exe_path}
            break
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
    return opts

from security import (
    RateLimiter,
    URLAnalysisResult,
    analyze_and_validate_url,
    classify_extraction_error,
)

ItemCategory = Literal["Vídeo", "Faixa de Playlist", "Álbum", "Single", "Vídeo de Canal"]


@dataclass
class DetectedMediaItem:
    item_id: str
    title: str
    url: str
    uploader: str = "Desconhecido"
    duration_seconds: int = 0
    category: str = "Vídeo"
    album_name: str = "Singles"
    track_number: int = 1
    release_year: str = ""
    thumbnail_url: str = ""
    is_available: bool = True
    unavailable_reason: str = ""
    selected: bool = True
    raw_info: dict[str, Any] = field(default_factory=dict)


@dataclass
class DetectionCollection:
    url_analysis: URLAnalysisResult
    header_title: str
    header_subtitle: str
    thumbnail_url: str = ""
    thumbnail_bytes: bytes | None = None
    items: list[DetectedMediaItem] = field(default_factory=list)
    skipped_unavailable_count: int = 0
    deduplicated_count: int = 0
    is_compilation: bool = False
    is_mix: bool = False
    mix_notice: str = ""
    group_by_album: bool = False


def format_duration(seconds: int | float | None) -> str:
    if not seconds or seconds <= 0:
        return "--:--"
    seconds = int(seconds)
    hrs, rem = divmod(seconds, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def fetch_thumbnail_bytes(thumb_url: str, timeout: int = 8) -> bytes | None:
    if not thumb_url or not thumb_url.startswith(("http://", "https://")):
        return None
    try:
        req = urllib.request.Request(
            thumb_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(15 * 1024 * 1024)
    except Exception:
        return None


def _is_entry_unavailable(entry: dict[str, Any] | None) -> tuple[bool, str]:
    if not entry:
        return True, "Entrada vazia ou removida"
    title = str(entry.get("title") or "").strip()
    availability = str(entry.get("availability") or "").lower()

    if title in ("[Private video]", "[Deleted video]", "[Unavailable video]"):
        return True, f"Indisponível ({title})"
    if "private" in title.lower() and title.startswith("["):
        return True, "Vídeo privado"
    if "deleted" in title.lower() and title.startswith("["):
        return True, "Vídeo removido"
    if availability in ("private", "needs_auth", "subscriber_only", "premium_only"):
        return True, f"Restrito ({availability})"
    return False, ""


def _is_non_music_noise_entry(title: str, uploader: str = "", duration_sec: int = 0) -> bool:
    """
    Detecta vídeos claramente informativos, tutoriais de sistemas/governo, telejornais ou
    erros de aplicativos (ex: 'gov parou de funcionar', 'como resolver erro no app...')
    para que nunca entrem como faixas musicais em playlists.
    """
    t_low = (title or "").strip().lower()
    if not t_low:
        return True

    noise_patterns = (
        r"\bgov(?:\.br)?\s+parou\b",
        r"\bparou\s+de\s+funcionar\b",
        r"\bcomo\s+(?:resolver|corrigir|consertar|fazer\s+login|recuperar\s+senha|desbloquear)\b",
        r"\b(?:erro|bug|falha)\s+(?:no\s+aplicativo|no\s+app|no\s+sistema|do\s+gov|no\s+caixa\s+tem|no\s+inss)\b",
        r"\b(?:plantão|telejornal|boletim\s+informativo|notícias\s+de\s+hoje|pronunciamento\s+oficial)\b",
    )
    for pat in noise_patterns:
        if re.search(pat, t_low):
            return True
    return False


def _classify_artist_entry(entry: dict[str, Any]) -> str:
    """
    Classifica um item retornado de uma página de artista/canal em:
    - 'Álbuns' (playlists/álbuns completos ou vídeos de álbum longo > 20 min)
    - 'Singles' (faixas musicais curtas <= 7 min)
    - 'Vídeos' (videoclipes, lives ou conteúdos gerais)
    """
    ie_key = str(entry.get("ie_key") or entry.get("_type") or "").lower()
    url = str(entry.get("url") or entry.get("webpage_url") or "")
    title = str(entry.get("title") or "")
    duration = int(entry.get("duration") or 0)

    if "playlist" in ie_key or "list=" in url or duration >= 1200:
        return "Álbuns"

    video_keywords = ("official video", "clipe oficial", "videoclipe", "music video", "live", "ao vivo", "making of")
    if any(k in title.lower() for k in video_keywords):
        return "Vídeos"

    if 60 <= duration <= 450:
        return "Singles"

    return "Vídeos"


class SmartMediaExtractor:
    def __init__(self, rate_limiter: RateLimiter | None = None):
        self.rate_limiter = rate_limiter or RateLimiter(min_interval_sec=0.8, max_retries=3)

    def detect_url(
        self,
        raw_url: str,
        max_channel_items: int = 40,
        allow_search_query: bool = True,
        cookies_file: str = "",
    ) -> DetectionCollection:
        analysis = analyze_and_validate_url(raw_url, allow_search_query=allow_search_query)
        if not analysis.is_valid:
            raise ValueError(analysis.reason)

        self.rate_limiter.wait_next_slot()

        if analysis.kind == "video":
            return self._detect_single_video(analysis, cookies_file=cookies_file)
        if analysis.kind == "playlist":
            return self._detect_playlist(analysis, cookies_file=cookies_file)
        if analysis.kind == "artist":
            return self._detect_artist_channel(analysis, max_items=max_channel_items, cookies_file=cookies_file)
        if analysis.kind == "search":
            return self._detect_search_results(analysis)

        raise ValueError("Tipo de URL não suportado.")

    def _detect_search_results(self, analysis: URLAnalysisResult) -> DetectionCollection:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(analysis.normalized_url, download=False)

        if not info:
            raise ValueError("Nenhum resultado retornado para a busca.")

        raw_entries = info.get("entries") or []
        items: list[DetectedMediaItem] = []
        seen_ids: set[str] = set()

        for idx, entry in enumerate(raw_entries, start=1):
            unavail, _ = _is_entry_unavailable(entry)
            if unavail:
                continue
            v_id = str(entry.get("id") or "")
            if v_id and v_id in seen_ids:
                continue
            if v_id:
                seen_ids.add(v_id)

            title = str(entry.get("title") or f"Resultado {idx}")
            uploader = str(entry.get("uploader") or entry.get("channel") or "YouTube")
            uploader = re.sub(r"\s*-\s*Topic$", "", uploader, flags=re.IGNORECASE).strip()
            entry_url = str(entry.get("url") or entry.get("webpage_url") or "")
            if v_id and not entry_url.startswith("http"):
                entry_url = f"https://www.youtube.com/watch?v={v_id}"

            duration = int(entry.get("duration") or 0)
            thumbs = entry.get("thumbnails") or []
            thumb_url = str(thumbs[-1].get("url")) if thumbs else ""

            items.append(
                DetectedMediaItem(
                    item_id=v_id or f"search_{idx}",
                    title=title,
                    url=entry_url,
                    uploader=uploader,
                    duration_seconds=duration,
                    category="Singles" if 60 <= duration <= 450 else "Vídeos",
                    album_name="Singles",
                    track_number=len(items) + 1,
                    thumbnail_url=thumb_url,
                    is_available=True,
                    selected=(len(items) == 0),  # Marca o 1º resultado por padrão
                    raw_info=entry,
                )
            )

        header_thumb = items[0].thumbnail_url if items else ""
        thumb_bytes = fetch_thumbnail_bytes(header_thumb)
        query_label = analysis.normalized_url.replace("ytsearch12:", "")

        return DetectionCollection(
            url_analysis=analysis,
            header_title=f"Busca: {query_label}",
            header_subtitle=f"{len(items)} resultado(s) encontrado(s) no YouTube • O 1º resultado já vem marcado",
            thumbnail_url=header_thumb,
            thumbnail_bytes=thumb_bytes,
            items=items,
        )

    def detect_multiple_urls(
        self,
        raw_urls: list[str],
        progress_callback: Any = None,
        cookies_file: str = "",
    ) -> DetectionCollection:
        """
        Analisa múltiplos links (ex: 2, 3, 4 ou 5 URLs de vídeos ou playlists enviados juntos
        na barra expansível de multi-URL) e combina todos os itens válidos em uma única fila limpa,
        sem misturar com análises antigas.
        """
        clean_inputs = [u.strip() for u in raw_urls if u and u.strip()]
        if not clean_inputs:
            raise ValueError("Nenhuma URL informada.")
        if len(clean_inputs) == 1:
            return self.detect_url(clean_inputs[0], allow_search_query=True)

        combined_items: list[DetectedMediaItem] = []
        seen_ids: set[str] = set()
        first_thumb: bytes | None = None
        first_analysis: URLAnalysisResult | None = None
        source_titles: list[str] = []

        total = len(clean_inputs)
        for idx, raw_u in enumerate(clean_inputs, start=1):
            if progress_callback:
                progress_callback(idx, total, f"Analisando link [{idx}/{total}]: {raw_u[:65]}...")
            try:
                col = self.detect_url(raw_u, allow_search_query=True, cookies_file=cookies_file)
                if first_analysis is None:
                    first_analysis = col.url_analysis
                if first_thumb is None and col.thumbnail_bytes:
                    first_thumb = col.thumbnail_bytes
                source_titles.append(col.header_title)
                for it in col.items:
                    if it.item_id not in seen_ids:
                        seen_ids.add(it.item_id)
                        combined_items.append(it)
            except Exception:
                continue

        if not combined_items:
            raise ValueError("Não foi possível extrair faixas dos links informados.")

        dummy_analysis = first_analysis or analyze_and_validate_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        return DetectionCollection(
            url_analysis=dummy_analysis,
            header_title=f"Múltiplos Links ({len(clean_inputs)} URLs • {len(combined_items)} faixas)",
            header_subtitle=" + ".join(source_titles[:3]) + (f" (+{len(source_titles) - 3})" if len(source_titles) > 3 else ""),
            thumbnail_bytes=first_thumb,
            is_compilation=True,
            items=combined_items,
        )

    def resolve_batch_list(
        self,
        raw_lines: list[str],
        progress_callback: Any = None,
    ) -> DetectionCollection:
        """
        Importador de Listas em Lote (.TXT / .CSV / Texto Colado):
        Recebe uma lista de linhas (que podem ser URLs do YouTube ou nomes de músicas como
        'Artista - Música'), resolve cada linha para o melhor vídeo/faixa correspondente
        e monta uma DetectionCollection pronta para a fila.
        """
        clean_lines: list[str] = []
        for line in raw_lines:
            s = (line or "").strip()
            if not s or s.startswith("#"):
                continue
            # Se vier de um CSV ("Artista","Título" ou Artista;Título), junta com " - "
            if ("," in s or ";" in s) and not s.startswith(("http://", "https://")):
                sep = ";" if ";" in s else ","
                parts = [p.strip(" \"'") for p in s.split(sep) if p.strip(" \"'")]
                if parts and parts[0].lower() in ("title", "titulo", "título", "track", "artist", "artista"):
                    continue
                s = " - ".join(parts[:2])
            clean_lines.append(s)

        items: list[DetectedMediaItem] = []
        seen_ids: set[str] = set()
        total = len(clean_lines)

        for idx, query_or_url in enumerate(clean_lines, start=1):
            if progress_callback:
                progress_callback(idx, total, f"Resolvendo lote [{idx}/{total}]: {query_or_url[:50]}...")

            analysis = analyze_and_validate_url(query_or_url, allow_search_query=True)
            if not analysis.is_valid:
                continue

            self.rate_limiter.wait_next_slot()
            target = (
                f"ytsearch1:{query_or_url}"
                if analysis.kind == "search"
                else analysis.normalized_url
            )

            ydl_opts = {
                "quiet": True,
                "no_warnings": True,
                "extract_flat": True,
                "playlistend": 1 if analysis.kind == "search" else 50,
                "ignoreerrors": True,
                **build_yt_runtime_opts(),
            }
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(target, download=False)
                if not info:
                    continue

                entries = info.get("entries") if "entries" in info else [info]
                for entry in entries or []:
                    unavail, _ = _is_entry_unavailable(entry)
                    if unavail:
                        continue
                    v_id = str(entry.get("id") or "")
                    if v_id and v_id in seen_ids:
                        continue
                    if v_id:
                        seen_ids.add(v_id)

                    title = str(entry.get("title") or query_or_url)
                    uploader = str(entry.get("uploader") or entry.get("channel") or "YouTube")
                    uploader = re.sub(r"\s*-\s*Topic$", "", uploader, flags=re.IGNORECASE).strip()
                    entry_url = str(entry.get("url") or entry.get("webpage_url") or "")
                    if v_id and not entry_url.startswith("http"):
                        entry_url = f"https://www.youtube.com/watch?v={v_id}"

                    duration = int(entry.get("duration") or 0)
                    thumbs = entry.get("thumbnails") or []
                    thumb_url = str(thumbs[-1].get("url")) if thumbs else str(entry.get("thumbnail") or "")

                    items.append(
                        DetectedMediaItem(
                            item_id=v_id or f"batch_{len(items)+1}",
                            title=title,
                            url=entry_url,
                            uploader=uploader,
                            duration_seconds=duration,
                            category="Singles",
                            album_name="Lista Importada",
                            track_number=len(items) + 1,
                            thumbnail_url=thumb_url,
                            is_available=True,
                            selected=True,
                            raw_info=entry,
                        )
                    )
                    if analysis.kind == "search":
                        break
            except Exception:
                continue

        header_thumb = items[0].thumbnail_url if items else ""
        thumb_bytes = fetch_thumbnail_bytes(header_thumb)
        dummy_analysis = URLAnalysisResult(
            is_valid=True,
            kind="playlist",
            normalized_url="batch://imported-list",
            reason=f"Lista em lote com {len(items)} item(ns) resolvido(s).",
        )

        return DetectionCollection(
            url_analysis=dummy_analysis,
            header_title=f"Lista em Lote ({len(items)} faixas)",
            header_subtitle=f"{len(items)} de {total} linha(s) resolvida(s) com sucesso",
            thumbnail_url=header_thumb,
            thumbnail_bytes=thumb_bytes,
            items=items,
        )

    def _detect_single_video(self, analysis: URLAnalysisResult, cookies_file: str = "") -> DetectionCollection:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "extract_flat": False,
            "ignoreerrors": False,
            **build_yt_runtime_opts(),
            **_cookie_opts(cookies_file),
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(analysis.normalized_url, download=False)

        if not info:
            raise ValueError("Não foi possível obter os metadados do vídeo.")

        v_id = str(info.get("id") or analysis.video_id or "video_1")
        title = str(info.get("track") or info.get("title") or "Vídeo sem título")
        uploader = str(info.get("artist") or info.get("uploader") or info.get("channel") or "Desconhecido")
        uploader = re.sub(r"\s*-\s*Topic$", "", uploader, flags=re.IGNORECASE).strip()
        duration = int(info.get("duration") or 0)
        album = str(info.get("album") or "Singles")
        thumb_url = str(info.get("thumbnail") or "")
        upload_date = str(info.get("release_date") or info.get("upload_date") or "")
        year = upload_date[:4] if len(upload_date) >= 4 else ""

        thumb_bytes = fetch_thumbnail_bytes(thumb_url)

        item = DetectedMediaItem(
            item_id=v_id,
            title=title,
            url=str(info.get("webpage_url") or analysis.normalized_url),
            uploader=uploader,
            duration_seconds=duration,
            category="Vídeo Único",
            album_name=album,
            track_number=1,
            release_year=year,
            thumbnail_url=thumb_url,
            is_available=True,
            selected=True,
            raw_info=info,
        )

        subtitle = f"Canal/Artista: {uploader}   •   Duração: {format_duration(duration)}"
        if album and album != "Singles":
            subtitle += f"   •   Álbum: {album}"

        return DetectionCollection(
            url_analysis=analysis,
            header_title=title,
            header_subtitle=subtitle,
            thumbnail_url=thumb_url,
            thumbnail_bytes=thumb_bytes,
            items=[item],
        )

    def _detect_playlist(self, analysis: URLAnalysisResult, cookies_file: str = "") -> DetectionCollection:
        # Sempre usa a URL canônica apropriada:
        # - Playlists normais (PL..., OLAK..., UU...): /playlist?list=<id>
        # - Mixes RD... (RD<video_id>, RDAMVM<video_id>, RDK-...): o YouTube rejeita /playlist?list=RD...,
        #   mas aceita /watch?v=<seed>&list=RD... retornando faixas do mix.
        #   Mixes são infinitos/dinâmicos: limitamos em 25 faixas e removemos &list= dos itens individuais.
        pid = analysis.playlist_id or ""
        is_mix = pid.startswith(("RD", "UL"))
        if pid.startswith("RD"):
            seed_vid = analysis.video_id or ""
            if not seed_vid and len(pid) == 13:
                seed_vid = pid[2:]
            elif not seed_vid and pid.startswith("RDAMVM") and len(pid) == 17:
                seed_vid = pid[6:]
            target_playlist_url = (
                f"https://www.youtube.com/watch?v={seed_vid}&list={pid}"
                if seed_vid
                else analysis.normalized_url
            )
        elif pid and not pid.startswith("MPREb_"):
            target_playlist_url = f"https://www.youtube.com/playlist?list={pid}"
        else:
            target_playlist_url = analysis.normalized_url

        is_ytm_album = bool(analysis.is_youtube_music or pid.startswith(("OLAK5uy_", "MPREb_")))

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "noplaylist": False,
            "playlistend": 25 if is_mix else 250,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
            **_cookie_opts(cookies_file),
        }
        info = None
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_playlist_url, download=False)
            if (not info or not info.get("entries")) and target_playlist_url != analysis.normalized_url:
                info = ydl.extract_info(analysis.normalized_url, download=False)

        if not info:
            raise ValueError("Não foi possível ler a playlist informada.")

        playlist_title = str(info.get("title") or "Playlist do YouTube")
        clean_album_title = re.sub(r"^(?:Album|EP|Single)\s*-\s*", "", playlist_title, flags=re.IGNORECASE).strip() or playlist_title
        playlist_uploader = str(info.get("uploader") or info.get("channel") or "Vários Artistas")
        playlist_uploader = re.sub(r"\s*-\s*Topic$", "", playlist_uploader, flags=re.IGNORECASE).strip()

        raw_entries = list(info.get("entries") or [])
        items: list[DetectedMediaItem] = []
        seen_ids: set[str] = set()
        skipped_unavailable = 0
        dedup_count = 0
        distinct_uploaders: set[str] = set()

        track_idx = 0
        for raw_entry in raw_entries:
            unavail, reason = _is_entry_unavailable(raw_entry)
            if unavail:
                skipped_unavailable += 1
                continue

            entry_title_raw = str(raw_entry.get("title") or "").strip()
            entry_uploader_raw = str(raw_entry.get("uploader") or raw_entry.get("channel") or playlist_uploader)
            duration_raw = int(raw_entry.get("duration") or 0)
            if _is_non_music_noise_entry(entry_title_raw, entry_uploader_raw, duration_raw):
                skipped_unavailable += 1
                continue

            v_id = str(raw_entry.get("id") or "")
            if v_id and v_id in seen_ids:
                dedup_count += 1
                continue
            if v_id:
                seen_ids.add(v_id)

            track_idx += 1
            entry_title = entry_title_raw or f"Faixa {track_idx}"
            entry_uploader = str(raw_entry.get("uploader") or raw_entry.get("channel") or playlist_uploader)
            entry_uploader = re.sub(r"\s*-\s*Topic$", "", entry_uploader, flags=re.IGNORECASE).strip()
            distinct_uploaders.add(entry_uploader.lower())

            entry_url = str(raw_entry.get("url") or raw_entry.get("webpage_url") or "")
            # Sempre usa URL canônica limpa watch?v=<id> para nunca expandir Mix RD... no download individual
            if v_id and re.match(r"^[A-Za-z0-9_-]{11}$", v_id):
                entry_url = f"https://www.youtube.com/watch?v={v_id}"
            elif v_id and not entry_url.startswith("http"):
                entry_url = f"https://www.youtube.com/watch?v={v_id}"

            duration = int(raw_entry.get("duration") or 0)
            thumbs = raw_entry.get("thumbnails") or []
            thumb_url = str(thumbs[-1].get("url")) if thumbs else ""

            item_raw = dict(raw_entry)
            if is_ytm_album:
                item_raw["force_album_folder"] = True
                item_raw["ytmusic_album"] = clean_album_title

            items.append(
                DetectedMediaItem(
                    item_id=v_id or f"item_{track_idx}",
                    title=entry_title,
                    url=entry_url,
                    uploader=entry_uploader,
                    duration_seconds=duration,
                    category="Álbuns" if is_ytm_album else "Playlist",
                    album_name=clean_album_title if is_ytm_album else playlist_title,
                    track_number=track_idx,
                    thumbnail_url=thumb_url,
                    is_available=True,
                    selected=True,
                    raw_info=item_raw,
                )
            )

        is_compilation = len(distinct_uploaders) > 1
        header_thumb = ""
        if info.get("thumbnails"):
            header_thumb = str(info["thumbnails"][-1].get("url") or "")
        elif items and items[0].thumbnail_url:
            header_thumb = items[0].thumbnail_url

        thumb_bytes = fetch_thumbnail_bytes(header_thumb)
        mix_notice = (
            "Mix dinâmico do YouTube limitado às 25 faixas iniciais. "
            "Marque apenas as músicas desejadas ou configure cookies.txt em Ajustes para puxar seu Mix personalizado."
            if is_mix
            else ""
        )
        prefix = "Mix do YouTube" if is_mix else ("Álbum YouTube Music" if is_ytm_album else "Playlist")
        subtitle = (
            f"{prefix} • {len(items)} faixa(s) disponível(is)"
            + (f" • {skipped_unavailable} indisponível(is) ignorada(s)" if skipped_unavailable else "")
            + (" • Coletânea (Vários Artistas)" if is_compilation else f" • Artista: {playlist_uploader}")
        )

        return DetectionCollection(
            url_analysis=analysis,
            header_title=clean_album_title if is_ytm_album else playlist_title,
            header_subtitle=subtitle,
            thumbnail_url=header_thumb,
            thumbnail_bytes=thumb_bytes,
            items=items,
            skipped_unavailable_count=skipped_unavailable,
            deduplicated_count=dedup_count,
            is_compilation=is_compilation,
            is_mix=is_mix,
            mix_notice=mix_notice,
            group_by_album=is_ytm_album,
        )

    def _detect_ytmusic_artist_discography(
        self,
        analysis: URLAnalysisResult,
        max_albums: int = 100,
        cookies_file: str = "",
    ) -> DetectionCollection | None:
        handle = str(analysis.channel_handle or "").strip()
        channel_id = handle if handle.startswith("UC") else ""
        base_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
            **_cookie_opts(cookies_file),
        }

        if not channel_id:
            try:
                with yt_dlp.YoutubeDL({**base_opts, "playlistend": 1}) as ydl:
                    meta_info = ydl.extract_info(analysis.normalized_url, download=False)
                cid = str((meta_info or {}).get("channel_id") or "")
                if cid.startswith("UC"):
                    channel_id = cid
            except Exception:
                return None

        if not channel_id:
            return None

        # 1. Busca completa via InnerTube WEB_REMIX (captura TODOS os Álbuns + EPs + Singles + capas 1000x1000)
        it_artist_name, it_releases = _fetch_ytmusic_artist_releases_innertube(channel_id, max_releases=max_albums)

        # 2. Suplemento/fallback via yt-dlp (/channel/<UC>/releases) deduplicando por playlist_id
        merged_releases: list[dict[str, Any]] = []
        seen_rel_ids: set[str] = set()
        seen_rel_titles: set[str] = set()

        for r in it_releases:
            pid = str(r.get("playlist_id") or "").strip()
            t_norm = re.sub(r"[^a-z0-9]+", "", str(r.get("title") or "").lower())
            if not pid:
                continue
            if pid in seen_rel_ids:
                continue
            seen_rel_ids.add(pid)
            if t_norm:
                seen_rel_titles.add(t_norm)
            merged_releases.append(r)

        rel_info = None
        releases_url = f"https://www.youtube.com/channel/{channel_id}/releases"
        try:
            with yt_dlp.YoutubeDL({**base_opts, "playlistend": max_albums}) as ydl:
                rel_info = ydl.extract_info(releases_url, download=False)
        except Exception:
            rel_info = None

        if rel_info:
            for entry in (rel_info.get("entries") or []):
                if not entry:
                    continue
                e_url = str(entry.get("url") or entry.get("webpage_url") or "")
                e_id = str(entry.get("id") or "")
                ie_key = str(entry.get("ie_key") or entry.get("_type") or "").lower()
                if not ("playlist" in ie_key or "list=" in e_url or e_id.startswith(("OLAK5uy_", "PL", "MPREb_"))):
                    continue
                pid = e_id
                if "list=" in e_url:
                    m_list = re.search(r"[?&]list=([A-Za-z0-9_-]+)", e_url)
                    if m_list:
                        pid = m_list.group(1)
                raw_t = str(entry.get("title") or "Álbum")
                clean_t = re.sub(r"^(?:Album|EP|Single)\s*-\s*", "", raw_t, flags=re.IGNORECASE).strip() or raw_t
                t_norm = re.sub(r"[^a-z0-9]+", "", clean_t.lower())
                if pid in seen_rel_ids or (t_norm and t_norm in seen_rel_titles):
                    continue
                seen_rel_ids.add(pid)
                if t_norm:
                    seen_rel_titles.add(t_norm)
                thumbs = entry.get("thumbnails") or []
                thumb_u = _upgrade_google_thumb(str(thumbs[-1].get("url") or "")) if thumbs else ""
                rel_type = "EP" if re.match(r"^EP\s*-\s*", raw_t, re.IGNORECASE) else ("Single" if re.match(r"^Single\s*-\s*", raw_t, re.IGNORECASE) else "Álbum")
                merged_releases.append(
                    {
                        "title": clean_t,
                        "year": str(entry.get("release_date") or entry.get("upload_date") or "")[:4],
                        "release_type": rel_type,
                        "playlist_id": pid,
                        "url": e_url if e_url.startswith("http") else f"https://www.youtube.com/playlist?list={pid}",
                        "thumbnail_url": thumb_u,
                    }
                )

        if not merged_releases:
            return None

        artist_name = (
            it_artist_name
            or str((rel_info or {}).get("uploader") or (rel_info or {}).get("channel") or (rel_info or {}).get("title") or "Artista")
        )
        artist_name = re.sub(r"\s*-\s*(?:Topic|Releases)$", "", artist_name, flags=re.IGNORECASE).strip()

        items: list[DetectedMediaItem] = []
        seen_ids: set[str] = set()
        album_count = 0
        ep_single_count = 0
        skipped_unavailable = 0
        dedup_count = 0
        pl_opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "noplaylist": False,
            "playlistend": 80,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
            **_cookie_opts(cookies_file),
        }

        for rel in merged_releases[:max_albums]:
            alb_id = str(rel.get("playlist_id") or "")
            alb_url = str(rel.get("url") or "")
            if alb_id and not alb_url.startswith("http"):
                alb_url = f"https://www.youtube.com/playlist?list={alb_id}"
            if not alb_url:
                continue

            try:
                with yt_dlp.YoutubeDL(pl_opts) as ydl:
                    alb_info = ydl.extract_info(alb_url, download=False)
            except Exception:
                continue

            if not alb_info:
                continue

            raw_title = str(rel.get("title") or alb_info.get("title") or "Álbum")
            alb_title = re.sub(r"^(?:Album|EP|Single)\s*-\s*", "", raw_title, flags=re.IGNORECASE).strip() or raw_title
            alb_date = str(rel.get("year") or alb_info.get("release_date") or alb_info.get("upload_date") or "")
            alb_year = alb_date[:4] if len(alb_date) >= 4 else ""
            alb_tracks = [t for t in (alb_info.get("entries") or []) if t]
            if not alb_tracks:
                continue

            rel_type = str(rel.get("release_type") or "")
            if rel_type == "EP" or (not rel_type and 3 <= len(alb_tracks) <= 6):
                cat_label = "EPs"
                ep_single_count += 1
            elif rel_type == "Single" or (not rel_type and len(alb_tracks) <= 2):
                cat_label = "Singles"
                ep_single_count += 1
            else:
                cat_label = "Álbuns"
                album_count += 1

            alb_thumbs = alb_info.get("thumbnails") or []
            alb_thumb_url = _upgrade_google_thumb(str(rel.get("thumbnail_url") or (alb_thumbs[-1].get("url") if alb_thumbs else "")))

            for t_idx, tr in enumerate(alb_tracks, start=1):
                unavail, _ = _is_entry_unavailable(tr)
                if unavail:
                    skipped_unavailable += 1
                    continue
                v_id = str(tr.get("id") or "")
                if v_id and v_id in seen_ids:
                    dedup_count += 1
                    continue
                if v_id:
                    seen_ids.add(v_id)

                t_title = str(tr.get("title") or f"Faixa {t_idx}").strip()
                t_url = (
                    f"https://www.youtube.com/watch?v={v_id}"
                    if v_id and re.match(r"^[A-Za-z0-9_-]{11}$", v_id)
                    else str(tr.get("url") or tr.get("webpage_url") or "")
                )
                tr_thumbs = tr.get("thumbnails") or []
                tr_thumb = alb_thumb_url or (_upgrade_google_thumb(str(tr_thumbs[-1].get("url"))) if tr_thumbs else "")
                item_raw = dict(tr)
                item_raw["force_album_folder"] = True
                item_raw["ytmusic_album"] = alb_title
                item_raw["ytmusic_artist"] = artist_name
                item_raw["ytmusic_release_type"] = rel_type or ("Single" if cat_label == "Singles" else ("EP" if cat_label == "EPs" else "Álbum"))
                item_raw["ytmusic_album_cover_url"] = alb_thumb_url

                items.append(
                    DetectedMediaItem(
                        item_id=v_id or f"ytm_{album_count + ep_single_count}_{t_idx}",
                        title=t_title,
                        url=t_url,
                        uploader=artist_name,
                        duration_seconds=int(tr.get("duration") or 0),
                        category=cat_label,
                        album_name=alb_title,
                        track_number=t_idx,
                        release_year=alb_year,
                        thumbnail_url=tr_thumb,
                        is_available=True,
                        selected=True,
                        raw_info=item_raw,
                    )
                )

        if not items:
            return None

        header_thumb = ""
        if rel_info and rel_info.get("thumbnails"):
            header_thumb = _upgrade_google_thumb(str(rel_info["thumbnails"][-1].get("url") or ""))
        elif items and items[0].thumbnail_url:
            header_thumb = items[0].thumbnail_url

        return DetectionCollection(
            url_analysis=analysis,
            header_title=f"{artist_name} — Discografia",
            header_subtitle=f"YouTube Music • {album_count} álbum(ns), {ep_single_count} EP(s)/single(s) • {len(items)} faixa(s) agrupadas por lançamento",
            thumbnail_url=header_thumb,
            thumbnail_bytes=fetch_thumbnail_bytes(header_thumb),
            items=items,
            skipped_unavailable_count=skipped_unavailable,
            deduplicated_count=dedup_count,
            is_compilation=False,
            group_by_album=True,
        )

    def _detect_artist_channel(
        self,
        analysis: URLAnalysisResult,
        max_items: int = 40,
        cookies_file: str = "",
    ) -> DetectionCollection:
        handle = str(analysis.channel_handle or "").strip()
        if analysis.is_youtube_music or handle.startswith("UC"):
            discog = self._detect_ytmusic_artist_discography(analysis, max_albums=60, cookies_file=cookies_file)
            if discog and discog.items:
                return discog

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "playlistend": max_items,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
            **_cookie_opts(cookies_file),
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(analysis.normalized_url, download=False)

        if not info:
            raise ValueError("Não foi possível carregar a página do artista/canal.")

        artist_name = str(info.get("uploader") or info.get("channel") or info.get("title") or "Artista")
        artist_name = re.sub(r"\s*-\s*Topic$", "", artist_name, flags=re.IGNORECASE).strip()

        # Achata entradas caso o canal retorne abas aninhadas (Videos, Releases, Shorts)
        raw_entries = info.get("entries") or []
        flattened: list[dict[str, Any]] = []
        for entry in raw_entries:
            if not entry:
                continue
            if entry.get("entries"):
                for sub in entry.get("entries") or []:
                    if sub:
                        flattened.append(sub)
            else:
                flattened.append(entry)

        seen_keys: set[str] = set()
        items: list[DetectedMediaItem] = []
        skipped_unavailable = 0
        dedup_count = 0

        for entry in flattened:
            unavail, _ = _is_entry_unavailable(entry)
            if unavail:
                skipped_unavailable += 1
                continue

            v_id = str(entry.get("id") or "")
            title = str(entry.get("title") or "").strip()
            norm_title_key = re.sub(r"\W+", "", title.lower())
            dedup_key = v_id or norm_title_key

            if not dedup_key or dedup_key in seen_keys or norm_title_key in seen_keys:
                dedup_count += 1
                continue

            seen_keys.add(dedup_key)
            if norm_title_key:
                seen_keys.add(norm_title_key)

            category = _classify_artist_entry(entry)
            entry_url = str(entry.get("url") or entry.get("webpage_url") or "")
            if v_id and not entry_url.startswith("http"):
                entry_url = f"https://www.youtube.com/watch?v={v_id}"

            duration = int(entry.get("duration") or 0)
            thumbs = entry.get("thumbnails") or []
            thumb_url = str(thumbs[-1].get("url")) if thumbs else ""

            items.append(
                DetectedMediaItem(
                    item_id=v_id or f"artist_{len(items)+1}",
                    title=title or f"Item {len(items)+1}",
                    url=entry_url,
                    uploader=artist_name,
                    duration_seconds=duration,
                    category=category,
                    album_name=title if category == "Álbuns" else "Singles",
                    track_number=len(items) + 1,
                    thumbnail_url=thumb_url,
                    is_available=True,
                    selected=True,
                    raw_info=entry,
                )
            )

        # Ordena agrupando por categoria: Álbuns -> Singles -> Vídeos
        cat_order = {"Álbuns": 0, "Singles": 1, "Vídeos": 2}
        items.sort(key=lambda x: (cat_order.get(x.category, 9), x.track_number))

        counts = {"Álbuns": 0, "Singles": 0, "Vídeos": 0}
        for it in items:
            counts[it.category] = counts.get(it.category, 0) + 1

        header_thumb = ""
        if info.get("thumbnails"):
            header_thumb = str(info["thumbnails"][-1].get("url") or "")
        elif items and items[0].thumbnail_url:
            header_thumb = items[0].thumbnail_url

        thumb_bytes = fetch_thumbnail_bytes(header_thumb)
        subtitle = (
            f"Página de Artista • Álbuns: {counts['Álbuns']} | Singles: {counts['Singles']} | Vídeos: {counts['Vídeos']}"
            + (f" • {dedup_count} duplicata(s) removida(s)" if dedup_count else "")
        )

        return DetectionCollection(
            url_analysis=analysis,
            header_title=artist_name,
            header_subtitle=subtitle,
            thumbnail_url=header_thumb,
            thumbnail_bytes=thumb_bytes,
            items=items,
            skipped_unavailable_count=skipped_unavailable,
            deduplicated_count=dedup_count,
            is_compilation=False,
        )
