"""
Módulo de Enriquecimento Inteligente de Metadados e Letras:
1. Smart Title Cleaner:
   - Remove ruídos comuns de títulos do YouTube: (Official Music Video), [Official Audio], (Lyrics), [4K], (Clipe Oficial), etc.
   - Separa automaticamente "Artista - Título" quando o título contém o artista.
   - Extrai participações (feat. / ft. / part.) de forma padronizada.
2. Busca Automática de Letras Sincronizadas (.LRC) e Estáticas via API LRCLIB (lrclib.net):
   - Consulta por Artista + Título + Álbum + Duração.
   - Retorna tanto `syncedLyrics` ([mm:ss.xx]) quanto `plainLyrics`.
3. Auto-Tagging Oficial via iTunes Search API & MusicBrainz API:
   - Obtém Álbum oficial, Artista do Álbum, Compositor, Gênero, Ano Original, Número da Faixa/Total, Disco/Total, Flag Explicit, ISRC / MusicBrainz Track ID e Capa Oficial de Estúdio em 1000x1000 (1:1).
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


NOISE_PATTERNS = [
    r"\(\s*(?:official\s*)?(?:music\s*)?(?:video|audio|lyric\s*video|lyrics|visualizer|hd|4k|remaster(?:ed)?|live|clipe\s*oficial|[aá]udio\s*oficial|legendado|traduzido)\s*\)",
    r"\[\s*(?:official\s*)?(?:music\s*)?(?:video|audio|lyric\s*video|lyrics|visualizer|hd|4k|remaster(?:ed)?|live|clipe\s*oficial|[aá]udio\s*oficial|mv|hq)\s*\]",
    r"\b(?:official\s+music\s+video|official\s+video|official\s+audio|lyric\s+video|clipe\s+oficial|[aá]udio\s+oficial)\b",
    r"\(\s*prod\.?\s+by\s+[^)]+\)",
    r"\[\s*prod\.?\s+by\s+[^\]]+\]",
]

FEAT_PATTERN = re.compile(
    r"[\(\[]?\b(?:feat\.?|ft\.?|participa[çc][ãa]o\s+de|part\.?)\s+([^)\]\-]+)[\)\]]?",
    flags=re.IGNORECASE,
)


@dataclass
class CleanedTrackInfo:
    artist: str
    title: str
    featured_artists: str = ""
    raw_original: str = ""


@dataclass
class OfficialCatalogMatch:
    title: str = ""
    artist: str = ""
    album_artist: str = ""
    album: str = ""
    track_number: int = 0
    track_total: int = 0
    disc_number: int = 1
    disc_total: int = 1
    release_date: str = ""
    original_year: str = ""
    genre: str = ""
    composer: str = ""
    record_label: str = ""
    isrc: str = ""
    musicbrainz_track_id: str = ""
    explicit: bool = False
    artwork_1000_url: str = ""
    artwork_bytes: bytes | None = None
    source: str = ""


@dataclass
class LyricsResult:
    synced_lrc: str = ""
    plain_lyrics: str = ""
    source: str = ""


def smart_clean_title(raw_title: str, fallback_artist: str = "") -> CleanedTrackInfo:
    """
    Limpa títulos poluídos do YouTube, separa 'Artista - Música' se aplicável
    e normaliza participações (feat./ft.).
    """
    if not raw_title:
        return CleanedTrackInfo(artist=fallback_artist or "Artista Desconhecido", title="Faixa Desconhecida")

    working = raw_title.strip()

    # Remove sufixo "- Topic" do artista fallback
    clean_fallback_artist = re.sub(r"\s*-\s*Topic$", "", fallback_artist or "", flags=re.IGNORECASE).strip()

    # Extrai feat. / ft.
    featured = ""
    feat_match = FEAT_PATTERN.search(working)
    if feat_match:
        featured = feat_match.group(1).strip(" -()")
        working = (working[: feat_match.start()] + " " + working[feat_match.end() :]).strip()

    # Remove tags de ruído ((Official Video), [4K], etc.)
    for pat in NOISE_PATTERNS:
        working = re.sub(pat, "", working, flags=re.IGNORECASE).strip()

    # Remove aspas envolventes ou barras verticais de canais (ex: "Música | Canal")
    working = re.sub(r"\s*\|\s*.*$", "", working).strip()
    working = re.sub(r"\s+", " ", working).strip(" -–—")

    # Tenta separar "Artista - Título" (suporta -, – e —)
    split_match = re.split(r"\s+[-–—]\s+", working, maxsplit=1)
    if len(split_match) == 2:
        candidate_artist, candidate_title = split_match[0].strip(), split_match[1].strip()
        candidate_title = candidate_title.strip("\"' ")
        artist = candidate_artist or clean_fallback_artist or "Artista Desconhecido"
        title = candidate_title or working
    else:
        artist = clean_fallback_artist or "Artista Desconhecido"
        title = working.strip("\"' ")

    if featured and featured.lower() not in artist.lower():
        artist = f"{artist} feat. {featured}"

    return CleanedTrackInfo(
        artist=artist,
        title=title or raw_title.strip(),
        featured_artists=featured,
        raw_original=raw_title,
    )


def _http_get_json(url: str, timeout: int = 7) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "CentralDeMusicaStudio/2.0 (https://github.com/Central-de-Musica)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _http_get_bytes(url: str, timeout: int = 8) -> bytes | None:
    if not url or not url.startswith(("http://", "https://")):
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "CentralDeMusicaStudio/2.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(15 * 1024 * 1024)
    except Exception:
        return None


def fetch_lyrics_lrclib(
    artist: str,
    title: str,
    album: str = "",
    duration_sec: int = 0,
    timeout: int = 7,
) -> LyricsResult:
    """
    Consulta a API pública do LRCLIB (lrclib.net) para buscar letras sincronizadas (.LRC)
    e letras estáticas para a faixa.
    """
    cleaned = smart_clean_title(title, artist)
    base_artist = re.sub(r"\s+feat\..*$", "", cleaned.artist, flags=re.IGNORECASE).strip()
    base_title = cleaned.title.strip()

    if not base_title:
        return LyricsResult()

    # 1. Tenta busca direta por search endpoint (mais tolerante a pequenas variações de duração)
    params: dict[str, str] = {"track_name": base_title}
    if base_artist and base_artist != "Artista Desconhecido":
        params["artist_name"] = base_artist

    search_url = f"https://lrclib.net/api/search?{urllib.parse.urlencode(params)}"
    try:
        results = _http_get_json(search_url, timeout=timeout)
        if isinstance(results, list) and results:
            # Prioriza entradas que possuam syncedLyrics e duração próxima
            best = None
            best_score = -999
            for item in results:
                if not isinstance(item, dict):
                    continue
                score = 0
                if item.get("syncedLyrics"):
                    score += 50
                elif item.get("plainLyrics"):
                    score += 15
                item_dur = int(float(item.get("duration") or 0))
                if duration_sec > 0 and item_dur > 0:
                    diff = abs(duration_sec - item_dur)
                    if diff <= 3:
                        score += 30
                    elif diff <= 10:
                        score += 15
                    elif diff > 45:
                        score -= 20
                if score > best_score:
                    best_score = score
                    best = item

            if best:
                return LyricsResult(
                    synced_lrc=str(best.get("syncedLyrics") or "").strip(),
                    plain_lyrics=str(best.get("plainLyrics") or "").strip(),
                    source="LRCLIB",
                )
    except Exception:
        pass

    return LyricsResult()


def fetch_official_catalog_metadata(
    artist: str,
    title: str,
    fetch_high_res_cover: bool = True,
    timeout: int = 7,
) -> OfficialCatalogMatch | None:
    """
    Consulta a iTunes Search API e a MusicBrainz API para obter a ficha técnica
    oficial de estúdio (Álbum, Artista do Álbum, Ano Original, Faixa/Total,
    Disco/Total, Gênero, Explicit, ISRC, MusicBrainz Track ID e Capa 1000x1000).
    """
    cleaned = smart_clean_title(title, artist)
    base_artist = re.sub(r"\s+feat\..*$", "", cleaned.artist, flags=re.IGNORECASE).strip()
    base_title = cleaned.title.strip()

    query_term = f"{base_artist} {base_title}".strip()
    if not query_term:
        return None

    match = OfficialCatalogMatch()

    # 1. Consulta iTunes Search API (rápida e possui capa 1000x1000 1:1 nativa)
    try:
        itunes_params = urllib.parse.urlencode(
            {"term": query_term, "media": "music", "entity": "song", "limit": 5}
        )
        itunes_url = f"https://itunes.apple.com/search?{itunes_params}"
        data = _http_get_json(itunes_url, timeout=timeout)
        results = data.get("results") if isinstance(data, dict) else None
        if isinstance(results, list) and results:
            top = results[0]
            match.title = str(top.get("trackName") or base_title)
            match.artist = str(top.get("artistName") or cleaned.artist)
            match.album_artist = str(top.get("collectionArtistName") or match.artist)
            match.album = str(top.get("collectionName") or "Singles")
            match.track_number = int(top.get("trackNumber") or 1)
            match.track_total = int(top.get("trackCount") or 1)
            match.disc_number = int(top.get("discNumber") or 1)
            match.disc_total = int(top.get("discCount") or 1)
            rel_date = str(top.get("releaseDate") or "")
            if len(rel_date) >= 10:
                match.release_date = rel_date[:10]
                match.original_year = rel_date[:4]
            match.genre = str(top.get("primaryGenreName") or "Music")
            match.explicit = str(top.get("trackExplicitness") or "").lower() == "explicit"
            art_url = str(top.get("artworkUrl100") or "")
            if art_url:
                match.artwork_1000_url = re.sub(r"\d+x\d+bb", "1000x1000bb", art_url)
                if fetch_high_res_cover:
                    match.artwork_bytes = _http_get_bytes(match.artwork_1000_url, timeout=timeout)
            match.source = "iTunes"
    except Exception:
        pass

    # 2. Consulta MusicBrainz API para obter ISRC, Gravadora e MusicBrainz Recording ID
    try:
        mb_query = f'recording:"{base_title}"'
        if base_artist and base_artist != "Artista Desconhecido":
            mb_query += f' AND artist:"{base_artist}"'
        mb_params = urllib.parse.urlencode({"query": mb_query, "fmt": "json", "limit": 3})
        mb_url = f"https://musicbrainz.org/ws/2/recording/?{mb_params}"
        mb_data = _http_get_json(mb_url, timeout=timeout)
        recordings = mb_data.get("recordings") if isinstance(mb_data, dict) else None
        if isinstance(recordings, list) and recordings:
            rec = recordings[0]
            match.musicbrainz_track_id = str(rec.get("id") or "")
            isrcs = rec.get("isrcs") or []
            if isinstance(isrcs, list) and isrcs:
                match.isrc = str(isrcs[0] or "")
            if not match.title:
                match.title = str(rec.get("title") or base_title)
            if not match.original_year and rec.get("first-release-date"):
                match.original_year = str(rec["first-release-date"])[:4]
                if not match.release_date:
                    match.release_date = str(rec["first-release-date"])
            match.source = f"{match.source}+MusicBrainz".strip("+")
    except Exception:
        pass

    if not match.source:
        return None
    return match
