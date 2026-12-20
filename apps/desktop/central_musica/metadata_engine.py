"""
Motor Completo de Coleta, Gravação e Leitura de Metadados Multi-Padrão:
- ID3v2.4 (MP3)
- MP4 / iTunes Atoms (M4A / MP4)
- Vorbis Comments (FLAC / OGG / OPUS)

Cobre:
1. Identificação e Agrupamento:
   - Título (TIT2 / ©nam / TITLE)
   - Artista da Faixa (TPE1 / ©ART / ARTIST)
   - Artista do Álbum / Album Artist (TPE2 / aART / ALBUMARTIST)
   - Álbum (TALB / ©alb / ALBUM)
   - Número da Faixa / Total (TRCK / trkn / TRACKNUMBER + TRACKTOTAL)
   - Número do Disco / Total (TPOS / disk / DISCNUMBER + DISCTOTAL)
   - Flag de Coletânea / Compilation (TCMP / cpil / COMPILATION)
   - Tags de Ordenação / Sort (TSOT, TSOP, TSOA, TSOC / sonm, soar, soal, soco / *SORT)
2. Ficha Técnica:
   - Compositores (TCOM / ©wrt / COMPOSER)
   - Autores / Letristas (TEXT / ----:com.apple.iTunes:LYRICIST / LYRICIST)
   - Produtores (TIPL / ----:com.apple.iTunes:PRODUCER / PRODUCER)
   - Gravadora / Label (TPUB / ----:com.apple.iTunes:LABEL / LABEL)
   - Ano Original vs. Data de Lançamento (TDOR vs TDRC / ----:ORIGINALYEAR vs ©day / ORIGINALDATE vs DATE)
   - Gênero (TCON / ©gen / GENRE)
   - ISRC (TSRC / ----:com.apple.iTunes:ISRC / ISRC)
   - MusicBrainz Track ID (UFID + TXXX / ----:com.apple.iTunes:MusicBrainz Track Id / MUSICBRAINZ_TRACKID)
   - Flag Explicit (TXXX:ITUNESADVISORY / rtng / ITUNESADVISORY)
3. Recursos Ricos e Técnicos:
   - Capa Embutida 1:1 (APIC type=3 / covr / METADATA_BLOCK_PICTURE)
   - Letras Estáticas (USLT / ©lyr / LYRICS) e Sincronizadas .lrc / SYLT
   - Capítulos Embutidos (CHAP + CTOC em ID3v2.4)
   - Normalização de Volume ReplayGain / LUFS (TXXX:REPLAYGAIN_* / ----:replaygain_* / REPLAYGAIN_*)
"""

from __future__ import annotations

import base64
import re
import struct
from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from mutagen.flac import FLAC, Picture
from mutagen.oggopus import OggOpus
from mutagen.id3 import (
    APIC,
    CHAP,
    CTOC,
    ID3,
    SYLT,
    TALB,
    TBPM,
    TCMP,
    TCOM,
    TCON,
    TDOR,
    TDRC,
    TEXT,
    TIPL,
    TIT2,
    TKEY,
    TPE1,
    TPE2,
    TPOS,
    TPUB,
    TRCK,
    TSOA,
    TSOC,
    TSOP,
    TSOT,
    TSRC,
    TXXX,
    UFID,
    USLT,
    CTOCFlags,
    Encoding,
    ID3NoHeaderError,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

from security import process_and_crop_cover_art


@dataclass
class ChapterMarker:
    title: str
    start_ms: int
    end_ms: int


@dataclass
class MediaMetadata:
    # 1. Identificação e Agrupamento
    title: str = "Faixa Desconhecida"
    artist: str = "Artista Desconhecido"
    album_artist: str = "Artista Desconhecido"
    album: str = "Singles"
    track_number: int = 1
    track_total: int = 1
    disc_number: int = 1
    disc_total: int = 1
    is_compilation: bool = False
    title_sort: str = ""
    artist_sort: str = ""
    album_artist_sort: str = ""
    album_sort: str = ""

    # 2. Ficha Técnica
    composer: str = ""
    lyricist: str = ""
    producer: str = ""
    record_label: str = ""
    release_date: str = ""      # Ex: 2026-11-26 ou 2026
    original_year: str = ""     # Ex: 1998 (para remasters/reissues)
    origin: str = ""            # 'Nacional' ou 'Internacional'
    genre: str = "Music"
    isrc: str = ""
    musicbrainz_track_id: str = ""
    explicit: bool = False      # True = Explicit (1), False = Clean/Not Explicit (0)
    bpm: int = 0                # TBPM / tmpo / BPM (Batidas por Minuto)
    initial_key: str = ""       # TKEY / ----:initialkey / INITIALKEY (Tom Musical, ex: Am, C)

    # 3. Recursos Ricos e Técnicos
    cover_bytes: bytes | None = None
    unsynced_lyrics: str = ""
    synced_lyrics_lrc: str = ""  # Conteúdo em formato [mm:ss.xx] Linha
    chapters: list[ChapterMarker] = field(default_factory=list)
    replaygain_track_gain: str = "-14.0 LUFS (-1.50 dB)"
    replaygain_track_peak: str = "0.988553"
    replaygain_album_gain: str = "-14.0 LUFS (-1.20 dB)"
    replaygain_album_peak: str = "0.995000"
    source_url: str = ""

    def ensure_defaults(self) -> None:
        if not self.album_artist:
            self.album_artist = "Various Artists" if self.is_compilation else self.artist
        if not self.title_sort:
            self.title_sort = _make_sort_name(self.title)
        if not self.artist_sort:
            self.artist_sort = _make_sort_name(self.artist)
        if not self.album_artist_sort:
            self.album_artist_sort = _make_sort_name(self.album_artist)
        if not self.album_sort:
            self.album_sort = _make_sort_name(self.album)
        if not self.original_year and self.release_date:
            self.original_year = self.release_date[:4]
        # Se houver letra sincronizada (.LRC) mas unsynced_lyrics estiver vazia,
        # preenche unsynced_lyrics sem timestamps para que o iPhone (iOS Music) e iTunes exibam a letra!
        if self.synced_lyrics_lrc and not self.unsynced_lyrics.strip():
            lines_clean: list[str] = []
            for raw_ln in self.synced_lyrics_lrc.splitlines():
                c_ln = re.sub(r"\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]", "", raw_ln).strip()
                if not re.match(r"^\[[a-z]{2,4}:.*\]$", c_ln, flags=re.IGNORECASE):
                    lines_clean.append(c_ln)
            self.unsynced_lyrics = "\n".join(lines_clean).strip()
        # Garante que o compositor inclua o autor/frontman + banda (ex: 'Alex Turner, Arctic Monkeys')
        try:
            from enrichment import resolve_composer_for_artist

            self.composer = resolve_composer_for_artist(
                artist=self.artist,
                album_artist=self.album_artist,
                existing_composer=self.composer,
            )
        except Exception:
            if not self.composer:
                self.composer = self.artist

    def to_summary_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["has_cover_1x1"] = self.cover_bytes is not None and len(self.cover_bytes) > 0
        d["cover_size_bytes"] = len(self.cover_bytes) if self.cover_bytes else 0
        del d["cover_bytes"]
        return d


def _make_sort_name(value: str) -> str:
    """Remove artigos iniciais ('The ', 'O ', 'A ', 'Os ', 'As ') para ordenação consistente nos players."""
    val = (value or "").strip()
    for prefix in ("The ", "A ", "An ", "O ", "Os "):
        if val.lower().startswith(prefix.lower()) and len(val) > len(prefix):
            return f"{val[len(prefix):]}, {val[:len(prefix)-1]}"
    return val


def parse_lrc_timestamps(lrc_text: str) -> list[tuple[str, int]]:
    """
    Converte texto LRC ([mm:ss.xx] Verso) na lista de tuplas (texto, timestamp_ms)
    compatível com o frame SYLT do ID3v2.4.
    """
    if not lrc_text:
        return []
    pattern = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\](.*)")
    synced: list[tuple[str, int]] = []
    for line in lrc_text.splitlines():
        m = pattern.match(line.strip())
        if m:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac = m.group(3) or "0"
            ms = int(frac.ljust(3, "0")[:3])
            total_ms = (mins * 60 + secs) * 1000 + ms
            lyric_line = m.group(4).strip() + "\n"
            synced.append((lyric_line, total_ms))
    return synced


def build_metadata_from_yt_info(
    info: dict[str, Any],
    track_index: int = 1,
    track_total: int = 1,
    album_override: str | None = None,
    album_artist_override: str | None = None,
    is_compilation: bool = False,
    raw_cover_bytes: bytes | None = None,
) -> MediaMetadata:
    """
    Extrai e enriquece todos os campos de metadados a partir do dicionário do yt-dlp,
    normalizando ano original vs lançamento, capítulos, letras e artistas.
    """
    raw_title = info.get("track") or info.get("title") or "Faixa Desconhecida"
    artist = (
        info.get("artist")
        or info.get("creator")
        or info.get("uploader")
        or info.get("channel")
        or "Artista Desconhecido"
    )
    # Remove sufixo " - Topic" de canais autogerados do YouTube Music
    artist = re.sub(r"\s*-\s*Topic$", "", artist, flags=re.IGNORECASE).strip()

    album = (
        album_override
        or info.get("album")
        or info.get("playlist_title")
        or "Singles"
    )
    album_artist = (
        album_artist_override
        or info.get("album_artist")
        or ("Various Artists" if is_compilation else artist)
    )
    album_artist = re.sub(r"\s*-\s*Topic$", "", album_artist, flags=re.IGNORECASE).strip()

    upload_date = str(info.get("release_date") or info.get("upload_date") or "")
    if len(upload_date) == 8 and upload_date.isdigit():
        release_date = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
        year_str = upload_date[:4]
    elif info.get("release_year"):
        release_date = str(info.get("release_year"))
        year_str = release_date[:4]
    else:
        release_date = ""
        year_str = ""

    # Capítulos do YouTube -> ChapterMarker (em milissegundos)
    chapters: list[ChapterMarker] = []
    raw_chapters = info.get("chapters") or []
    for ch in raw_chapters:
        c_title = str(ch.get("title") or "Capítulo")
        start_ms = int(float(ch.get("start_time") or 0) * 1000)
        end_ms = int(float(ch.get("end_time") or 0) * 1000)
        if end_ms > start_ms:
            chapters.append(ChapterMarker(title=c_title, start_ms=start_ms, end_ms=end_ms))

    # Processa capa 1:1 com validação de segurança
    square_cover: bytes | None = None
    if raw_cover_bytes:
        try:
            square_cover = process_and_crop_cover_art(raw_cover_bytes, target_size=800)
        except Exception:
            square_cover = None

    raw_genre = str(info.get("genre") or (info.get("categories") or ["Music"])[0]).strip()

    meta = MediaMetadata(
        title=raw_title,
        artist=artist,
        album_artist=album_artist,
        album=album,
        track_number=int(info.get("track_number") or track_index or 1),
        track_total=int(track_total or 1),
        disc_number=int(info.get("disc_number") or 1),
        disc_total=1,
        is_compilation=is_compilation,
        composer=str(info.get("composer") or ""),
        lyricist=str(info.get("lyricist") or ""),
        producer=str(info.get("creator") or artist),
        record_label=str(info.get("publisher") or info.get("channel") or "YouTube Music"),
        release_date=release_date,
        original_year=year_str,
        genre=raw_genre,
        isrc=str(info.get("isrc") or ""),
        musicbrainz_track_id=str(info.get("musicbrainz_track_id") or ""),
        explicit=bool(info.get("age_limit", 0) >= 18),
        cover_bytes=square_cover,
        # IMPORTANTE: Nunca colocar a descrição do vídeo do YouTube em unsynced_lyrics,
        # pois o iPhone (iOS Music) exibe USLT/©lyr como a letra da música!
        unsynced_lyrics="",
        chapters=chapters,
        source_url=str(info.get("webpage_url") or ""),
    )
    meta.ensure_defaults()
    return meta


def write_metadata(file_path: str | Path, meta: MediaMetadata, write_lrc_sidecar: bool = True) -> None:
    """
    Grava todos os metadados no arquivo de mídia de acordo com seu formato:
    - .mp3 -> ID3v2.4
    - .m4a / .mp4 -> MP4 Atoms (iTunes compatible)
    - .flac -> Vorbis Comments + Picture Block
    Além disso, se `meta.synced_lyrics_lrc` estiver preenchido e `write_lrc_sidecar=True`,
    gera o arquivo `.lrc` ao lado da mídia para players como Plex, Jellyfin e Poweramp.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de mídia não encontrado: {path}")

    meta.ensure_defaults()
    ext = path.suffix.lower()

    if ext == ".mp3":
        _write_id3v24(path, meta)
    elif ext in (".mp4", ".m4a"):
        _write_mp4_atoms(path, meta)
    elif ext == ".flac":
        _write_flac_vorbis(path, meta)
    elif ext == ".opus":
        _write_opus_vorbis(path, meta)

    if write_lrc_sidecar and meta.synced_lyrics_lrc.strip():
        lrc_path = path.with_suffix(".lrc")
        lrc_path.write_text(meta.synced_lyrics_lrc, encoding="utf-8")


def _ensure_baseline_square_cover(raw_bytes: bytes) -> bytes:
    """Garante capa JPEG baseline JFIF quadrada 1:1 (RGB 800×800, sem EXIF/ICC/APP14) compatível com Windows Explorer, WMP e iOS."""
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            if w != h:
                side = min(w, h)
                left = (w - side) // 2
                top = (h - side) // 2
                rgb = rgb.crop((left, top, left + side, top + side))
            if rgb.size[0] != 800:
                rgb = rgb.resize((800, 800), Image.Resampling.LANCZOS)
            out = BytesIO()
            rgb.save(
                out,
                format="JPEG",
                quality=92,
                progressive=False,
                optimize=False,
                subsampling=0,
            )
            return out.getvalue()
    except Exception:
        pass
    try:
        return process_and_crop_cover_art(raw_bytes, target_size=800)
    except Exception:
        return raw_bytes


def _write_id3v24(path: Path, meta: MediaMetadata) -> None:
    try:
        tags = ID3(str(path))
    except ID3NoHeaderError:
        tags = ID3()

    tags.clear()
    tags.delall("APIC")

    # 1. Identificação e Agrupamento
    # Nota para iPhone (iOS Music) / iTunes: quando uma faixa avulsa fica com TALB genérico "Singles",
    # o iOS pode agrupar capas de singles distintos no cache de álbum do aparelho.
    # Se o álbum ainda for genérico "Singles", grava como "{Título} - Single" (padrão oficial Apple Music / iTunes)
    # quando não fizer parte de uma coletânea multi-faixas, evitando colisão de capas no iPhone!
    effective_album = (
        f"{meta.title} - Single"
        if (meta.album.strip().lower() == "singles" and meta.track_total <= 1 and not meta.is_compilation)
        else meta.album
    )
    tags.add(TIT2(encoding=Encoding.UTF16, text=[meta.title]))
    tags.add(TPE1(encoding=Encoding.UTF16, text=[meta.artist]))
    tags.add(TPE2(encoding=Encoding.UTF16, text=[meta.album_artist]))
    tags.add(TALB(encoding=Encoding.UTF16, text=[effective_album]))
    tags.add(TRCK(encoding=Encoding.UTF16, text=[f"{meta.track_number}/{meta.track_total}"]))
    tags.add(TPOS(encoding=Encoding.UTF16, text=[f"{meta.disc_number}/{meta.disc_total}"]))
    tags.add(TCMP(encoding=Encoding.UTF16, text=["1" if meta.is_compilation else "0"]))

    # Tags de Ordenação (Sort)
    tags.add(TSOT(encoding=Encoding.UTF16, text=[meta.title_sort]))
    tags.add(TSOP(encoding=Encoding.UTF16, text=[meta.artist_sort]))
    tags.add(TSOA(encoding=Encoding.UTF16, text=[meta.album_sort]))
    tags.add(TSOC(encoding=Encoding.UTF16, text=[meta.album_artist_sort]))
    tags.add(TXXX(encoding=Encoding.UTF16, desc="ALBUMARTISTSORT", text=[meta.album_artist_sort]))

    # 2. Ficha Técnica
    if meta.composer:
        tags.add(TCOM(encoding=Encoding.UTF16, text=[meta.composer]))
    if meta.lyricist:
        tags.add(TEXT(encoding=Encoding.UTF16, text=[meta.lyricist]))
    if meta.producer:
        tags.add(TIPL(encoding=Encoding.UTF16, people=[["producer", meta.producer]]))
    if meta.record_label:
        tags.add(TPUB(encoding=Encoding.UTF16, text=[meta.record_label]))
    if meta.release_date:
        tags.add(TDRC(encoding=Encoding.UTF16, text=[meta.release_date]))
    if meta.original_year:
        tags.add(TDOR(encoding=Encoding.UTF16, text=[meta.original_year]))
    if meta.genre:
        tags.add(TCON(encoding=Encoding.UTF16, text=[meta.genre]))
    if meta.origin:
        tags.add(TXXX(encoding=Encoding.UTF16, desc="ORIGIN", text=[meta.origin]))
    if meta.isrc:
        tags.add(TSRC(encoding=Encoding.UTF16, text=[meta.isrc]))
    if meta.bpm and meta.bpm > 0:
        tags.add(TBPM(encoding=Encoding.UTF16, text=[str(int(meta.bpm))]))
    if meta.initial_key:
        tags.add(TKEY(encoding=Encoding.UTF16, text=[meta.initial_key]))
    if meta.musicbrainz_track_id:
        tags.add(
            UFID(owner="http://musicbrainz.org", data=meta.musicbrainz_track_id.encode("utf-8"))
        )
        tags.add(
            TXXX(
                encoding=Encoding.UTF16,
                desc="MusicBrainz Release Track Id",
                text=[meta.musicbrainz_track_id],
            )
        )

    # Flag Explicit (1 = Explicit, 0 = Clean)
    tags.add(
        TXXX(
            encoding=Encoding.UTF16,
            desc="ITUNESADVISORY",
            text=["1" if meta.explicit else "0"],
        )
    )

    # 3. Recursos Ricos e Técnicos
    # Capa 1:1 JPEG baseline única (desc="" + ID3v2.3 garante leitura idêntica no Windows Explorer e WMP/iTunes)
    if meta.cover_bytes:
        safe_cover = _ensure_baseline_square_cover(meta.cover_bytes)
        tags.add(
            APIC(
                encoding=Encoding.LATIN1,
                mime="image/jpeg",
                type=3,  # Front Cover
                desc="",
                data=safe_cover,
            )
        )

    # Letras Estáticas (USLT — desc="" e lang="eng" garantem exibição nativa no app Música do iPhone / iOS)
    if meta.unsynced_lyrics:
        tags.add(
            USLT(
                encoding=Encoding.UTF16,
                lang="eng",
                desc="",
                text=meta.unsynced_lyrics,
            )
        )

    # Letras Sincronizadas (SYLT)
    if meta.synced_lyrics_lrc:
        sylt_entries = parse_lrc_timestamps(meta.synced_lyrics_lrc)
        if sylt_entries:
            tags.add(
                SYLT(
                    encoding=Encoding.UTF16,
                    lang="por",
                    format=2,  # milissegundos
                    type=1,    # letras
                    desc="SyncedLyrics",
                    text=sylt_entries,
                )
            )

    # Capítulos ID3v2 (CHAP + CTOC)
    if meta.chapters:
        child_ids: list[str] = []
        for idx, ch in enumerate(meta.chapters, start=1):
            elem_id = f"chp{idx}"
            child_ids.append(elem_id)
            tags.add(
                CHAP(
                    element_id=elem_id,
                    start_time=ch.start_ms,
                    end_time=ch.end_ms,
                    sub_frames=[TIT2(encoding=Encoding.UTF16, text=[ch.title])],
                )
            )
        tags.add(
            CTOC(
                element_id="toc1",
                flags=CTOCFlags.TOP_LEVEL | CTOCFlags.ORDERED,
                child_element_ids=child_ids,
                sub_frames=[TIT2(encoding=Encoding.UTF16, text=["Índice de Capítulos"])],
            )
        )

    # Normalização de Volume (ReplayGain / LUFS)
    tags.add(
        TXXX(encoding=Encoding.UTF16, desc="REPLAYGAIN_TRACK_GAIN", text=[meta.replaygain_track_gain])
    )
    tags.add(
        TXXX(encoding=Encoding.UTF16, desc="REPLAYGAIN_TRACK_PEAK", text=[meta.replaygain_track_peak])
    )
    tags.add(
        TXXX(encoding=Encoding.UTF16, desc="REPLAYGAIN_ALBUM_GAIN", text=[meta.replaygain_album_gain])
    )
    tags.add(
        TXXX(encoding=Encoding.UTF16, desc="REPLAYGAIN_ALBUM_PEAK", text=[meta.replaygain_album_peak])
    )

    tags.update_to_v23()
    tags.save(str(path), v2_version=3, v1=0)


def _write_mp4_atoms(path: Path, meta: MediaMetadata) -> None:
    mp4 = MP4(str(path))
    if mp4.tags is None:
        mp4.add_tags()

    t = mp4.tags
    effective_album = (
        f"{meta.title} - Single"
        if (meta.album.strip().lower() == "singles" and meta.track_total <= 1 and not meta.is_compilation)
        else meta.album
    )
    t["\xa9nam"] = [meta.title]
    t["\xa9ART"] = [meta.artist]
    t["aART"] = [meta.album_artist]
    t["\xa9alb"] = [effective_album]
    t["trkn"] = [(meta.track_number, meta.track_total)]
    t["disk"] = [(meta.disc_number, meta.disc_total)]
    t["cpil"] = bool(meta.is_compilation)

    # Tags de Ordenação (Sort Atoms)
    t["sonm"] = [meta.title_sort]
    t["soar"] = [meta.artist_sort]
    t["soaa"] = [meta.album_artist_sort]
    t["soal"] = [meta.album_sort]

    # Ficha Técnica
    if meta.composer:
        t["\xa9wrt"] = [meta.composer]
    if meta.release_date:
        t["\xa9day"] = [meta.release_date]
    if meta.genre:
        t["\xa9gen"] = [meta.genre]
    if meta.unsynced_lyrics:
        t["\xa9lyr"] = [meta.unsynced_lyrics]

    # Explicit advisory: 1 = Explicit, 0 = None
    t["rtng"] = [1 if meta.explicit else 0]
    if meta.bpm and meta.bpm > 0:
        t["tmpo"] = [int(meta.bpm)]

    # Freeform iTunes Atoms (----:com.apple.iTunes:*)
    def _set_freeform(key: str, val: str) -> None:
        if val:
            t[f"----:com.apple.iTunes:{key}"] = [MP4FreeForm(val.encode("utf-8"))]

    _set_freeform("LYRICIST", meta.lyricist)
    _set_freeform("PRODUCER", meta.producer)
    _set_freeform("LABEL", meta.record_label)
    _set_freeform("ORIGINALYEAR", meta.original_year)
    _set_freeform("ORIGIN", meta.origin)
    _set_freeform("ISRC", meta.isrc)
    _set_freeform("initialkey", meta.initial_key)
    _set_freeform("MusicBrainz Track Id", meta.musicbrainz_track_id)
    _set_freeform("replaygain_track_gain", meta.replaygain_track_gain)
    _set_freeform("replaygain_track_peak", meta.replaygain_track_peak)

    if meta.cover_bytes:
        t["covr"] = [MP4Cover(meta.cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]

    mp4.save()


def _write_flac_vorbis(path: Path, meta: MediaMetadata) -> None:
    flac = FLAC(str(path))
    flac["TITLE"] = meta.title
    flac["ARTIST"] = meta.artist
    flac["ALBUMARTIST"] = meta.album_artist
    flac["ALBUM"] = meta.album
    flac["TRACKNUMBER"] = str(meta.track_number)
    flac["TRACKTOTAL"] = str(meta.track_total)
    flac["DISCNUMBER"] = str(meta.disc_number)
    flac["DISCTOTAL"] = str(meta.disc_total)
    flac["COMPILATION"] = "1" if meta.is_compilation else "0"

    flac["TITLESORT"] = meta.title_sort
    flac["ARTISTSORT"] = meta.artist_sort
    flac["ALBUMARTISTSORT"] = meta.album_artist_sort
    flac["ALBUMSORT"] = meta.album_sort

    if meta.composer:
        flac["COMPOSER"] = meta.composer
    if meta.lyricist:
        flac["LYRICIST"] = meta.lyricist
    if meta.producer:
        flac["PRODUCER"] = meta.producer
    if meta.record_label:
        flac["LABEL"] = meta.record_label
    if meta.release_date:
        flac["DATE"] = meta.release_date
    if meta.original_year:
        flac["ORIGINALYEAR"] = meta.original_year
    if meta.genre:
        flac["GENRE"] = meta.genre
    if meta.origin:
        flac["ORIGIN"] = meta.origin
    if meta.isrc:
        flac["ISRC"] = meta.isrc
    if meta.bpm and meta.bpm > 0:
        flac["BPM"] = str(int(meta.bpm))
    if meta.initial_key:
        flac["INITIALKEY"] = meta.initial_key
    if meta.musicbrainz_track_id:
        flac["MUSICBRAINZ_TRACKID"] = meta.musicbrainz_track_id
    flac["ITUNESADVISORY"] = "1" if meta.explicit else "0"
    if meta.unsynced_lyrics:
        flac["LYRICS"] = meta.unsynced_lyrics

    flac["REPLAYGAIN_TRACK_GAIN"] = meta.replaygain_track_gain
    flac["REPLAYGAIN_TRACK_PEAK"] = meta.replaygain_track_peak

    if meta.cover_bytes:
        pic = Picture()
        pic.type = 3
        pic.mime = "image/jpeg"
        pic.desc = "Cover (1:1)"
        pic.width = 800
        pic.height = 800
        pic.depth = 24
        pic.data = meta.cover_bytes
        flac.clear_pictures()
        flac.add_picture(pic)

    flac.save()


def _write_opus_vorbis(path: Path, meta: MediaMetadata) -> None:
    opus = OggOpus(str(path))
    opus["TITLE"] = meta.title
    opus["ARTIST"] = meta.artist
    opus["ALBUMARTIST"] = meta.album_artist
    opus["ALBUM"] = meta.album
    opus["TRACKNUMBER"] = str(meta.track_number)
    opus["TRACKTOTAL"] = str(meta.track_total)
    opus["DISCNUMBER"] = str(meta.disc_number)
    opus["DISCTOTAL"] = str(meta.disc_total)
    opus["COMPILATION"] = "1" if meta.is_compilation else "0"
    opus["TITLESORT"] = meta.title_sort
    opus["ARTISTSORT"] = meta.artist_sort
    opus["ALBUMARTISTSORT"] = meta.album_artist_sort
    opus["ALBUMSORT"] = meta.album_sort
    if meta.composer:
        opus["COMPOSER"] = meta.composer
    if meta.record_label:
        opus["LABEL"] = meta.record_label
    if meta.release_date:
        opus["DATE"] = meta.release_date
    if meta.original_year:
        opus["ORIGINALYEAR"] = meta.original_year
    if meta.genre:
        opus["GENRE"] = meta.genre
    if meta.origin:
        opus["ORIGIN"] = meta.origin
    if meta.isrc:
        opus["ISRC"] = meta.isrc
    if meta.bpm and meta.bpm > 0:
        opus["BPM"] = str(int(meta.bpm))
    if meta.initial_key:
        opus["INITIALKEY"] = meta.initial_key
    if meta.musicbrainz_track_id:
        opus["MUSICBRAINZ_TRACKID"] = meta.musicbrainz_track_id
    opus["ITUNESADVISORY"] = "1" if meta.explicit else "0"
    if meta.unsynced_lyrics:
        opus["LYRICS"] = meta.unsynced_lyrics
    opus["REPLAYGAIN_TRACK_GAIN"] = meta.replaygain_track_gain
    opus["REPLAYGAIN_TRACK_PEAK"] = meta.replaygain_track_peak

    if meta.cover_bytes:
        pic = Picture()
        pic.type = 3
        pic.mime = "image/jpeg"
        pic.desc = "Cover (1:1)"
        pic.width = 800
        pic.height = 800
        pic.depth = 24
        pic.data = meta.cover_bytes
        opus["METADATA_BLOCK_PICTURE"] = [base64.b64encode(pic.write()).decode("ascii")]

    opus.save()


def read_metadata_inspector(file_path: str | Path) -> dict[str, Any]:
    """
    Lê e inspeciona todos os metadados embutidos em um arquivo .mp3, .mp4/.m4a ou .flac,
    retornando um dicionário estruturado para exibição na interface e auditoria.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")

    ext = path.suffix.lower()
    result: dict[str, Any] = {"format": ext, "file_name": path.name, "tags": {}}

    if ext == ".mp3":
        tags = ID3(str(path))
        ver = getattr(tags, "version", (2, 3, 0))
        result["standard"] = f"ID3v{ver[0]}.{ver[1]}"
        t_map = result["tags"]
        t_map["TIT2 (Título)"] = str(tags.get("TIT2", ""))
        t_map["TPE1 (Artista da Faixa)"] = str(tags.get("TPE1", ""))
        t_map["TPE2 (Artista do Álbum)"] = str(tags.get("TPE2", ""))
        t_map["TALB (Álbum)"] = str(tags.get("TALB", ""))
        t_map["TRCK (Faixa/Total)"] = str(tags.get("TRCK", ""))
        t_map["TPOS (Disco/Total)"] = str(tags.get("TPOS", ""))
        t_map["TCMP (Coletânea)"] = str(tags.get("TCMP", ""))
        t_map["TSOT / TSOP / TSOA (Sort)"] = (
            f"{tags.get('TSOT', '')} | {tags.get('TSOP', '')} | {tags.get('TSOA', '')}"
        )
        t_map["TCOM (Compositor)"] = str(tags.get("TCOM", ""))
        t_map["TEXT (Letrista)"] = str(tags.get("TEXT", ""))
        t_map["TPUB (Gravadora)"] = str(tags.get("TPUB", ""))
        t_map["TDRC (Data Lançamento)"] = str(tags.get("TDRC") or tags.get("TYER") or "")
        t_map["TDOR (Ano Original)"] = str(tags.get("TDOR") or tags.get("TORY") or "")
        t_map["TCON (Gênero)"] = str(tags.get("TCON", ""))
        t_map["TSRC (ISRC)"] = str(tags.get("TSRC", ""))
        t_map["TBPM (BPM)"] = str(tags.get("TBPM", ""))
        t_map["TKEY (Tom Musical)"] = str(tags.get("TKEY", ""))
        apics = tags.getall("APIC")
        if apics:
            cov_detail = f"{len(apics[0].data)} bytes"
            try:
                with Image.open(BytesIO(apics[0].data)) as c_im:
                    cw, ch = c_im.size
                    ratio_warn = " [Não 1:1]" if abs(cw - ch) > max(cw, ch) * 0.08 else " [1:1]"
                    cov_detail = f"{cw}×{ch}px{ratio_warn}, {len(apics[0].data)} bytes, {apics[0].mime}"
            except Exception:
                pass
            extra = f" (+{len(apics) - 1} extra)" if len(apics) > 1 else ""
            t_map["APIC (Capa 1:1)"] = f"Presente ({cov_detail}){extra}"
        else:
            t_map["APIC (Capa 1:1)"] = "Ausente"
        chaps = tags.getall("CHAP")
        t_map["CHAP (Capítulos)"] = f"{len(chaps)} capítulo(s)"
        for txxx in tags.getall("TXXX"):
            t_map[f"TXXX:{txxx.desc}"] = ", ".join(txxx.text)

    elif ext in (".mp4", ".m4a"):
        mp4 = MP4(str(path))
        result["standard"] = "MP4 / iTunes Atoms"
        t = mp4.tags or {}
        t_map = result["tags"]
        t_map["©nam (Título)"] = str(t.get("\xa9nam", [""])[0])
        t_map["©ART (Artista da Faixa)"] = str(t.get("\xa9ART", [""])[0])
        t_map["aART (Artista do Álbum)"] = str(t.get("aART", [""])[0])
        t_map["©alb (Álbum)"] = str(t.get("\xa9alb", [""])[0])
        t_map["trkn (Faixa/Total)"] = str(t.get("trkn", [(0, 0)])[0])
        t_map["disk (Disco/Total)"] = str(t.get("disk", [(0, 0)])[0])
        t_map["cpil (Coletânea)"] = str(t.get("cpil", False))
        t_map["©day (Lançamento)"] = str(t.get("\xa9day", [""])[0])
        t_map["©gen (Gênero)"] = str(t.get("\xa9gen", [""])[0])
        t_map["rtng (Explicit)"] = str(t.get("rtng", [0])[0])
        covr = t.get("covr", [])
        t_map["covr (Capa 1:1)"] = f"Presente ({len(covr[0])} bytes)" if covr else "Ausente"

    elif ext in (".flac", ".opus"):
        obj = FLAC(str(path)) if ext == ".flac" else OggOpus(str(path))
        result["standard"] = f"Vorbis Comments ({ext.upper()})"
        t_map = result["tags"]
        for key in (
            "TITLE", "ARTIST", "ALBUMARTIST", "ALBUM", "TRACKNUMBER", "TRACKTOTAL",
            "DISCNUMBER", "COMPILATION", "DATE", "ORIGINALYEAR", "GENRE", "ISRC",
            "REPLAYGAIN_TRACK_GAIN", "REPLAYGAIN_TRACK_PEAK",
        ):
            if key in obj:
                t_map[key] = ", ".join(obj[key])

    return result
