"""
Gerenciador de Detecção Inteligente de URLs e Extração de Mídia:
- Vídeo Único: extrai preview completo (capa 1:1, título, canal, duração, capítulos, ano) e processa apenas o item.
- Playlist / Álbum: lista todos os itens de forma rápida (extract_flat='in_playlist'), marca/ignora entradas indisponíveis ([Private video], [Deleted video]) sem travar a fila.
- Página de Artista / Canal: agrupa resultados por categoria ('Álbuns', 'Singles', 'Vídeos') e deduplica por video_id / playlist_id antes do processamento.
"""

from __future__ import annotations

import re
import shutil
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Literal

import yt_dlp


def build_yt_runtime_opts() -> dict[str, Any]:
    """
    Configura automaticamente o runtime JavaScript local (Deno, Node.js ou Bun) caso esteja
    instalado no sistema, evitando avisos de depreciação de EJS e formatos ausentes no yt-dlp.
    """
    js_runtimes: dict[str, dict[str, str]] = {}
    for rt_name in ("deno", "node", "bun"):
        exe_path = shutil.which(rt_name)
        if exe_path:
            js_runtimes[rt_name] = {"path": exe_path}
            break
    if js_runtimes:
        return {"js_runtimes": js_runtimes}
    return {}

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

    def detect_url(self, raw_url: str, max_channel_items: int = 40, allow_search_query: bool = True) -> DetectionCollection:
        analysis = analyze_and_validate_url(raw_url, allow_search_query=allow_search_query)
        if not analysis.is_valid:
            raise ValueError(analysis.reason)

        self.rate_limiter.wait_next_slot()

        if analysis.kind == "video":
            return self._detect_single_video(analysis)
        if analysis.kind == "playlist":
            return self._detect_playlist(analysis)
        if analysis.kind == "artist":
            return self._detect_artist_channel(analysis, max_items=max_channel_items)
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
                col = self.detect_url(raw_u, allow_search_query=True)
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

    def _detect_single_video(self, analysis: URLAnalysisResult) -> DetectionCollection:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "extract_flat": False,
            "ignoreerrors": False,
            **build_yt_runtime_opts(),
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

    def _detect_playlist(self, analysis: URLAnalysisResult) -> DetectionCollection:
        # Sempre usa a URL canônica apropriada:
        # - Playlists normais (PL..., OLAK..., UU...): /playlist?list=<id>
        # - Mixes RD... (RD<video_id>, RDAMVM<video_id>): o YouTube rejeita /playlist?list=RD...,
        #   mas aceita /watch?v=<seed>&list=RD... retornando todas as faixas do mix!
        pid = analysis.playlist_id or ""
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

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "noplaylist": False,
            "playlistend": 250,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
        }
        info = None
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_playlist_url, download=False)
            if (not info or not info.get("entries")) and target_playlist_url != analysis.normalized_url:
                info = ydl.extract_info(analysis.normalized_url, download=False)

        if not info:
            raise ValueError("Não foi possível ler a playlist informada.")

        playlist_title = str(info.get("title") or "Playlist do YouTube")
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
            if v_id and not entry_url.startswith("http"):
                entry_url = f"https://www.youtube.com/watch?v={v_id}"

            duration = int(raw_entry.get("duration") or 0)
            thumbs = raw_entry.get("thumbnails") or []
            thumb_url = str(thumbs[-1].get("url")) if thumbs else ""

            items.append(
                DetectedMediaItem(
                    item_id=v_id or f"item_{track_idx}",
                    title=entry_title,
                    url=entry_url,
                    uploader=entry_uploader,
                    duration_seconds=duration,
                    category="Playlist",
                    album_name=playlist_title,
                    track_number=track_idx,
                    thumbnail_url=thumb_url,
                    is_available=True,
                    selected=True,
                    raw_info=raw_entry,
                )
            )

        is_compilation = len(distinct_uploaders) > 1
        header_thumb = ""
        if info.get("thumbnails"):
            header_thumb = str(info["thumbnails"][-1].get("url") or "")
        elif items and items[0].thumbnail_url:
            header_thumb = items[0].thumbnail_url

        thumb_bytes = fetch_thumbnail_bytes(header_thumb)
        subtitle = (
            f"Playlist • {len(items)} faixa(s) disponível(is)"
            + (f" • {skipped_unavailable} indisponível(is) ignorada(s)" if skipped_unavailable else "")
            + (" • Coletânea (Vários Artistas)" if is_compilation else f" • Artista: {playlist_uploader}")
        )

        return DetectionCollection(
            url_analysis=analysis,
            header_title=playlist_title,
            header_subtitle=subtitle,
            thumbnail_url=header_thumb,
            thumbnail_bytes=thumb_bytes,
            items=items,
            skipped_unavailable_count=skipped_unavailable,
            deduplicated_count=dedup_count,
            is_compilation=is_compilation,
        )

    def _detect_artist_channel(self, analysis: URLAnalysisResult, max_items: int = 40) -> DetectionCollection:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "playlistend": max_items,
            "ignoreerrors": True,
            **build_yt_runtime_opts(),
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
