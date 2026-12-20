"""
Motor Completo de Gestão, Curadoria e Organização Inteligente da Biblioteca Musical:
1. Classificação Automática `Nacional` vs `Internacional` (por código ISO do ISRC `BR...`,
   país do catálogo iTunes/MusicBrainz, gêneros brasileiros e heurística linguística/artistas).
2. Normalização Inteligente de Gêneros Principais (evita pulverizar pastas em 50 subgêneros).
3. Caixa de Entrada (`_Para_Organizar`) & Staging ("Antes -> Depois"):
   - Lê tags embutidas existentes (`ID3v2` / `MP4` / `FLAC` / `OPUS`) + limpa nome do arquivo;
   - Busca na internet (iTunes + MusicBrainz + LRCLIB) para preencher ou corrigir metadados;
   - Gera propostas editáveis de revisão ou aplica em Piloto Automático ("Drop & Forget").
4. Auditoria de Pendências da Coleção (Filtros de Curadoria):
   - Sem Capa 1:1, Sem Letra .LRC, Sem Gênero/Ano, ou Fora da Estrutura Oficial
     (`Nacional|Internacional / Gênero / Artista / (Ano) Álbum / 01 - Faixa.ext`), com Correção em Lote.
5. Reorganizador em Massa da Biblioteca Atual (migra arquivos existentes para o template ativo e limpa pastas vazias).
6. Montador / Unificador de Álbum Personalizado (`build_custom_unified_album`):
   - Permite juntar músicas espalhadas de álbuns separados de um artista (ou coletânea) em um novo álbum,
     renomear cada música individualmente, definir a ordem das faixas e gravar uma nova capa 1:1 em todas elas.
"""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
from typing import Any, Literal
import unicodedata

import mutagen
from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from PIL import Image

from audio_processor import (
    analyze_ebur128_loudness,
    camelot_from_musical_key,
    crop_cover_with_anchor,
    detect_audio_bpm_and_key,
)
from enrichment import (
    detect_instrumental_track,
    fetch_lyrics_lrclib,
    fetch_official_catalog_metadata,
    format_bilingual_lyrics,
    format_instrumental_title,
    normalize_artist_folder_name,
    resolve_composer_for_artist,
    resolve_primary_composer,
    smart_clean_title,
)
from library_db import (
    M3UTrackEntry,
    MediaHistoryDB,
    export_m3u8_playlist,
    write_media_server_assets,
)
from metadata_engine import MediaMetadata, write_metadata
from security import build_safe_media_path

OriginType = Literal["Nacional", "Internacional"]

INBOX_FOLDER_NAME = "_Para_Organizar"

FOLDER_TEMPLATES: dict[str, str] = {
    "nacional_artista": "Nacional | Internacional / Artista / Faixa (Agrupado por Artista)",
    "artista": "Artista / Faixa (Direto por Artista)",
    "nacional_artista_album": "Nacional | Internacional / Artista / (Ano) Álbum / 01 - Faixa",
    "nacional_genero_artista_album": "Nacional | Internacional / Gênero / Artista / (Ano) Álbum / 01 - Faixa",
    "artista_album": "Artista / (Ano) Álbum / 01 - Faixa (Plex Clássico)",
    "genero_artista_album": "Gênero / Artista / (Ano) Álbum / 01 - Faixa",
    "custom": "Personalizado ({origin}/{album_artist}/{album}/{track} - {title})",
}

# Gêneros intrinsecamente brasileiros -> sempre classificam como Nacional
BRAZILIAN_GENRE_KEYWORDS = {
    "mpb", "sertanejo", "pagode", "samba", "bossa nova", "forró", "forro",
    "piseiro", "axé", "axe", "funk carioca", "funk brasileiro", "baile funk",
    "brega", "choro", "chorinho", "baião", "baiao", "maracatu", "frevo",
    "arrocha", "tecnobrega", "carimbó", "lambada", "rock nacional", "rap nacional",
    "trap nacional", "gospel brasileiro", "música brasileira", "musica brasileira",
    "brazilian", "brasil",
}

# Artistas brasileiros consagrados e contemporâneos (auxilia quando o arquivo vem sem ISRC/país)
KNOWN_BRAZILIAN_ARTISTS = {
    "legião urbana", "legiao urbana", "renato russo", "cazuza", "barão vermelho",
    "paralamas do sucesso", "os paralamas do sucesso", "titãs", "titas", "skank",
    "jota quest", "capital inicial", "engenheiros do hawaii", "charlie brown jr",
    "charlie brown jr.", "pitty", "o rappa", "natiruts", "maneva", "armandinho",
    "cpm 22", "nx zero", "fresno", "los hermanos", "mutantes", "os mutantes",
    "raul seixas", "rita lee", "secosemolhados", "ira!", "ultraje a rigor",
    "kid abelha", "tribalistas", "marisa monte", "caetano veloso", "gilberto gil",
    "chico buarque", "milton nascimento", "djavan", "jorge ben", "jorge ben jor",
    "tim maia", "elis regina", "gal costa", "maria bethânia", "maria bethania",
    "toquinho", "vinicius de moraes", "tom jobim", "antonio carlos jobim",
    "joão gilberto", "joao gilberto", "cartola", "adoniran barbosa", "clara nunes",
    "alcione", "beth carvalho", "zeca pagodinho", "martinho da vila", "fundo de quintal",
    "exaltasamba", "thiaguinho", "péricles", "pericles", "ferrugem", "sorriso maroto",
    "raça negra", "raca negra", "só pra contrariar", "belo", "pixote", "revelação",
    "grupo revelação", "ludmilla", "anitta", "iza", "luísa sonza", "luisa sonza",
    "jão", "jao", "gloria groove", "pabllo vittar", "liniker", "silva", "terno rei",
    "marília mendonça", "marilia mendonca", "jorge & mateus", "jorge e mateus",
    "henrique & juliano", "henrique e juliano", "gusttavo lima", "zé neto & cristiano",
    "maiara & maraisa", "chitãozinho & xororó", "zeze di camargo", "zezé di camargo & luciano",
    "leandro & leonardo", "bruno & marrone", "luan santana", "ana castela", "simone mendes",
    "wesley safadão", "xand avião", "joão gomes", "falamansa", "luiz gonzaga",
    "dominguinhos", "alceu valença", "zeca baleiro", "zélia duncan", "cassia eller",
    "cássia eller", "nando reis", "seu jorge", "vitor kley", "melim", "anavitória",
    "anavitoria", "ana caetano", "vitoria falcao", "vitória falcão", "lagum", "rubel",
    "tiago iorc", "gilsons", "duda beat", "marina sena", "bala desejo", "o terno",
    "tim bernardes", "jovem dionisio", "baco exu do blues", "l7nnon", "kayblack",
    "mc hariel", "mc ig", "mc ryan sp", "mc kevin", "mc livinho", "poze do rodo",
    "mc poze do rodo", "tz da coronel", "froid", "baianasystem", "luedji luna",
    "xenia franca", "maria rita", "roberta sa", "vanessa da mata", "ceu",
    "clarice falcao", "mallu magalhaes", "banda do mar", "tulipa ruiz", "maria gadu",
    "ana carolina", "adriana calcanhotto", "marina lima", "lulu santos", "ney matogrosso",
    "guilherme arantes", "ivan lins", "gonzaguinha", "joao bosco", "paulinho da viola",
    "jorge aragao", "diogo nogueira", "martinalia", "dilsinho", "turma do pagode",
    "menos e mais", "alexandre pires", "elza soares", "nara leao", "ed motta",
    "sandra de sa", "elba ramalho", "geraldo azevedo", "chico cesar", "lenine",
    "bell marques", "asa de aguia", "detonautas", "scalene", "supercombo",
    "biquini cavadao", "nenhum de nos", "plebe rude", "rpm", "blitz", "14 bis",
    "flavio venturini", "tihuana", "onze:20", "vitao", "haikaiss", "costa gold",
    "secos e molhados", "secos & molhados",
    "racionais mc's", "racionais mcs",
    "emicida", "criolo", "sabotage", "marcelo d2", "planet hemp", "projota", "rashid",
    "djonga", "bk", "bk'", "filipe ret", "matuê", "matue", "wiu", "teto", "veigh",
    "cabelinho", "mc cabelinho", "orochi", "xamã", "xama", "hungria hip hop",
    "alok", "vintage culture", "kvsh", "dubdogz", "cat dealers", "sepultura", "angra",
    "shaman", "viper", "fernandinho", "aline barros", "gabriela rocha", "isadora pompeo",
    "diante do trono", "oficina g3", "rosa de saron", "padre marcelo rossi",
    "roberto carlos", "erasmo carlos", "fagner", "belchior", "zé ramalho", "ze ramalho",
    "ivete sangalo", "claudia leitte", "chiclete com banana", "banda eva", "olodum",
    "daniela mercury", "mamonas assassinas", "roupa nova", "sandy & junior",
}


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


_KNOWN_BR_NORMALIZED = {_strip_accents(a.strip().lower()) for a in KNOWN_BRAZILIAN_ARTISTS if a.strip()}

GENRE_NORMALIZATION_RULES: list[tuple[tuple[str, ...], str]] = [
    (("sertanejo", "moda de viola", "arrocha"), "Sertanejo"),
    (("pagode", "samba", "partido alto"), "Samba & Pagode"),
    (("mpb", "bossa nova", "tropicalia", "tropicália", "nova mpb"), "MPB"),
    (("forró", "forro", "piseiro", "xote", "baião", "baiao"), "Forró & Piseiro"),
    (("axé", "axe", "frevo", "carnaval"), "Axé"),
    (("funk carioca", "baile funk", "funk brasileiro", "brega funk", "mandelão"), "Funk"),
    (("gospel", "christian", "worship", "religioso", "louvor", "ccm"), "Gospel"),
    (("metal", "heavy metal", "thrash", "death metal", "metalcore", "power metal"), "Metal"),
    (("indie rock", "indie pop", "indie", "britpop", "post-punk revival", "garage rock"), "Indie Rock"),
    (("alternative", "alternativo", "alt-rock", "grunge", "shoegaze"), "Alternative Rock"),
    (("rock", "classic rock", "hard rock", "punk", "post-punk", "hardcore", "emo"), "Rock"),
    (("hip-hop", "hip hop", "rap", "trap", "boom bap", "drill", "grime"), "Hip-Hop & Rap"),
    (("electronic", "eletrônica", "eletronica", "house", "techno", "trance", "edm", "dance", "drum and bass", "dubstep", "ambient", "synthwave"), "Eletrônica"),
    (("r&b", "rnb", "soul", "motown", "neo-soul", "funk/soul"), "R&B & Soul"),
    (("reggae", "dub", "ska", "ragga"), "Reggae"),
    (("jazz", "blues", "bebop", "swing"), "Jazz & Blues"),
    (("classical", "clássica", "classica", "orchestral", "opera", "piano", "erudito"), "Clássica"),
    (("soundtrack", "trilha sonora", "score", "anime", "games"), "Trilhas Sonoras"),
    (("latin", "reggaeton", "salsa", "bachata", "cumbia"), "Latina"),
    (("country", "folk", "americana", "bluegrass"), "Country & Folk"),
    (("pop", "k-pop", "j-pop", "synthpop", "teen pop", "disco"), "Pop"),
]


# Mapa de gêneros reais para artistas consagrados caso a tag bruta venha genérica ("Music" / "Outros")
ARTIST_DEFAULT_GENRE_MAP: dict[str, str] = {
    "arctic monkeys": "Indie Rock",
    "the last shadow puppets": "Indie Rock",
    "alex turner": "Indie Rock",
    "the strokes": "Indie Rock",
    "franz ferdinand": "Indie Rock",
    "the killers": "Indie Rock",
    "interpol": "Indie Rock",
    "tame impala": "Indie Rock",
    "arcade fire": "Indie Rock",
    "the smiths": "Indie Rock",
    "the cure": "Alternative Rock",
    "radiohead": "Alternative Rock",
    "muse": "Alternative Rock",
    "coldplay": "Alternative Rock",
    "nirvana": "Alternative Rock",
    "foo fighters": "Rock",
    "queens of the stone age": "Rock",
    "the white stripes": "Rock",
    "oasis": "Indie Rock",
    "blur": "Indie Rock",
    "gorillaz": "Alternative Rock",
    "linkin park": "Alternative Rock",
    "red hot chili peppers": "Alternative Rock",
    "pearl jam": "Alternative Rock",
    "soundgarden": "Alternative Rock",
    "audioslave": "Rock",
    "daft punk": "Eletrônica",
    "legião urbana": "Rock Nacional",
    "legiao urbana": "Rock Nacional",
    "charlie brown jr.": "Rock Nacional",
    "charlie brown jr": "Rock Nacional",
    "engenheiros do hawaii": "Rock Nacional",
    "barão vermelho": "Rock Nacional",
    "cazuza": "Rock Nacional",
    "o rappa": "Rock Nacional",
    "los hermanos": "Indie Rock",
    "titãs": "Rock Nacional",
    "os paralamas do sucesso": "Rock Nacional",
    "skank": "Pop Rock",
    "capital inicial": "Rock Nacional",
    "chico buarque": "MPB",
    "caetano veloso": "MPB",
    "gilberto gil": "MPB",
    "milton nascimento": "MPB",
    "djavan": "MPB",
    "marisa monte": "MPB",
    "tim maia": "MPB",
    "jorge ben jor": "MPB",
    "jorge ben": "MPB",
    "elis regina": "MPB",
    "gal costa": "MPB",
    "maria bethânia": "MPB",
    "maria bethania": "MPB",
    "joão gilberto": "MPB",
    "joao gilberto": "MPB",
    "tom jobim": "MPB",
    "antonio carlos jobim": "MPB",
    "toquinho": "MPB",
    "vinicius de moraes": "MPB",
    "seu jorge": "MPB",
    "alceu valença": "MPB",
    "alceu valenca": "MPB",
    "zé ramalho": "MPB",
    "ze ramalho": "MPB",
    "belchior": "MPB",
    "fagner": "MPB",
    "roberto carlos": "MPB",
    "lulu santos": "Pop Rock",
    "cássia eller": "MPB",
    "cassia eller": "MPB",
    "nando reis": "MPB",
    "ana carolina": "MPB",
    "adriana calcanhotto": "MPB",
    "vanessa da mata": "MPB",
    "tribalistas": "MPB",
    "silva": "MPB",
    "liniker": "MPB",
    "rubel": "MPB",
    "tiago iorc": "MPB",
    "anavitória": "MPB",
    "anavitoria": "MPB",
    "zeca pagodinho": "Samba & Pagode",
    "cartola": "Samba & Pagode",
    "alcione": "Samba & Pagode",
    "beth carvalho": "Samba & Pagode",
    "martinho da vila": "Samba & Pagode",
    "fundo de quintal": "Samba & Pagode",
    "exaltasamba": "Samba & Pagode",
    "thiaguinho": "Samba & Pagode",
    "péricles": "Samba & Pagode",
    "pericles": "Samba & Pagode",
    "ferrugem": "Samba & Pagode",
    "sorriso maroto": "Samba & Pagode",
    "raça negra": "Samba & Pagode",
    "raca negra": "Samba & Pagode",
    "belo": "Samba & Pagode",
    "pixote": "Samba & Pagode",
    "grupo revelação": "Samba & Pagode",
    "revelação": "Samba & Pagode",
    "marília mendonça": "Sertanejo",
    "marilia mendonca": "Sertanejo",
    "jorge & mateus": "Sertanejo",
    "jorge e mateus": "Sertanejo",
    "henrique & juliano": "Sertanejo",
    "henrique e juliano": "Sertanejo",
    "gusttavo lima": "Sertanejo",
    "chitãozinho & xororó": "Sertanejo",
    "zezé di camargo & luciano": "Sertanejo",
    "bruno & marrone": "Sertanejo",
    "luan santana": "Sertanejo",
    "ana castela": "Sertanejo",
    "maiara & maraisa": "Sertanejo",
    "zé neto & cristiano": "Sertanejo",
    "luiz gonzaga": "Forró & Piseiro",
    "dominguinhos": "Forró & Piseiro",
    "falamansa": "Forró & Piseiro",
    "wesley safadão": "Forró & Piseiro",
    "joão gomes": "Forró & Piseiro",
    "xand avião": "Forró & Piseiro",
    "ivete sangalo": "Axé",
    "daniela mercury": "Axé",
    "banda eva": "Axé",
    "chiclete com banana": "Axé",
    "racionais mc's": "Hip-Hop & Rap",
    "racionais mcs": "Hip-Hop & Rap",
    "emicida": "Hip-Hop & Rap",
    "criolo": "Hip-Hop & Rap",
    "sabotage": "Hip-Hop & Rap",
    "djonga": "Hip-Hop & Rap",
    "filipe ret": "Hip-Hop & Rap",
    "matuê": "Hip-Hop & Rap",
    "matue": "Hip-Hop & Rap",
    "planet hemp": "Hip-Hop & Rap",
    "marcelo d2": "Hip-Hop & Rap",
    "natiruts": "Reggae",
    "maneva": "Reggae",
    "armandinho": "Reggae",
}

_REFINABLE_GENERIC_GENRES = {
    "alternativo",
    "alternative",
    "music",
    "música",
    "musica",
    "outros",
    "other",
    "unknown",
    "pop",
    "pop & rock",
    "brasileira",
    "brazilian",
    "música brasileira",
    "musica brasileira",
    "latin",
    "latina",
    "world",
    "international",
    "singer/songwriter",
    "adult contemporary",
}


def normalize_primary_genre(raw_genre: str, enabled: bool = True, artist_hint: str = "") -> str:
    """
    Normaliza gêneros musicais garantindo que bandas e artistas com gênero conhecido
    (ex: Arctic Monkeys -> 'Indie Rock', Djavan -> 'MPB') nunca caiam em 'Outros', 'Music' ou 'Pop' genérico.
    """
    g = (raw_genre or "").strip()
    art_key = re.sub(r"\s+(?:feat\.|ft\.|part\.|participa[çc][ãa]o).*$", "", (artist_hint or "").strip(), flags=re.IGNORECASE).lower()
    art_base = re.split(r"\s+(?:&|,|e)\s+", art_key)[0].strip() if art_key not in ARTIST_DEFAULT_GENRE_MAP else art_key

    mapped_artist_genre = ARTIST_DEFAULT_GENRE_MAP.get(art_key) or ARTIST_DEFAULT_GENRE_MAP.get(art_base)

    if not g or g.lower() in ("music", "música", "musica", "unknown", "desconhecido", "other", "outros"):
        if mapped_artist_genre:
            return mapped_artist_genre
        return "Rock" if any(k in art_key for k in ("monkeys", "strokes", "rock", "band")) else "Pop & Rock"

    if not enabled:
        return g

    # Se o artista está no mapa de gêneros específicos e o catálogo retornou algo genérico (ex: 'Pop', 'Brasileira', 'Alternativo'),
    # refina para o gênero preciso do artista (ex: Djavan -> 'MPB', Arctic Monkeys -> 'Indie Rock')
    if mapped_artist_genre and g.lower() in _REFINABLE_GENERIC_GENRES:
        return mapped_artist_genre

    g_low = g.lower()
    for keywords, canonical in GENRE_NORMALIZATION_RULES:
        if any(k in g_low for k in keywords):
            return canonical

    return g.title() if g.islower() else g


def detect_origin(
    artist: str,
    title: str = "",
    album: str = "",
    genre: str = "",
    isrc: str = "",
    country_code: str = "",
    explicit_origin: str = "",
) -> OriginType:
    """
    Determina com alta precisão se uma faixa é 'Nacional' (Brasileira) ou 'Internacional'.
    Sinais brasileiros inequívocos (artista conhecido, gênero BR, país BR, idioma PT) prevalecem
    sobre ISRCs de distribuidoras estrangeiras (ex.: QZ/US usados por artistas brasileiros).
    """
    exp = (explicit_origin or "").strip().capitalize()
    if exp in ("Nacional", "Internacional"):
        return exp  # type: ignore[return-value]

    # 1. Dicionário normalizado (sem acentos) de artistas brasileiros conhecidos
    art_norm = _strip_accents((artist or "").lower().strip())
    base_art = _strip_accents(re.split(r"\s+(?:feat\.|ft\.|part\.|&|,|/)\s+", (artist or "").lower().strip())[0].strip())
    if art_norm in _KNOWN_BR_NORMALIZED or base_art in _KNOWN_BR_NORMALIZED:
        return "Nacional"
    for part in re.split(r"\s*(?:,|&|\bfeat\.|\bft\.|\bpart\.)\s*", (artist or "").lower()):
        p_norm = _strip_accents(part.strip())
        if p_norm and p_norm in _KNOWN_BR_NORMALIZED:
            return "Nacional"

    # 2. Gênero intrinsecamente brasileiro (sempre prevalece mesmo que a loja do iTunes/distribuidora seja US)
    g_low = (genre or "").lower()
    if any(bg in g_low for bg in BRAZILIAN_GENRE_KEYWORDS):
        return "Nacional"

    # 3. Código de país retornado pelo catálogo (ex.: BR)
    cc = (country_code or "").strip().upper()
    if cc in ("BR", "BRA"):
        return "Nacional"

    # 4. Marcadores linguísticos inequívocos do Português no título/álbum/artista
    combined = f"{artist} {title} {album}".lower()
    if any(ch in combined for ch in ("ã", "õ", "ç")):
        return "Nacional"
    pt_markers = (
        r"\b(ao vivo|acústico|acustico|participação|participacao|sucessos|coração|paixão|"
        r"você|voce|não|nao|saudade|canção|irmãos|história|manhã|ninguém|além|também|"
        r"então|alguém|minha|cabeça|gente|depois|antes|sempre|isso|porque|quando|ainda|"
        r"como é|voz alta|deus|amor)\b"
    )
    if re.search(pt_markers, combined):
        return "Nacional"

    # 5. Código ISO 3901 no prefixo do ISRC (ex.: BRSME..., BRUM7...)
    clean_isrc = re.sub(r"[^A-Za-z0-9]", "", isrc or "").upper()
    if len(clean_isrc) >= 10 and clean_isrc[:2].isalpha():
        return "Nacional" if clean_isrc.startswith("BR") else "Internacional"

    return "Internacional"


@dataclass
class ExtractedLocalTags:
    file_path: Path
    title: str = ""
    artist: str = ""
    album_artist: str = ""
    album: str = ""
    composer: str = ""
    record_label: str = ""
    year: str = ""
    orig_year: str = ""
    origin: str = ""
    genre: str = ""
    track_number: int = 0
    track_total: int = 0
    isrc: str = ""
    bpm: int = 0
    initial_key: str = ""
    has_cover: bool = False
    cover_bytes: bytes | None = None
    cover_width: int = 0
    cover_height: int = 0
    cover_quality: str = "missing"  # 'ok' | 'non_square' | 'low_res' | 'missing'
    duration_sec: int = 0
    bitrate_kbps: int = 0
    has_lyrics: bool = False
    unsynced_lyrics: str = ""
    synced_lyrics_lrc: str = ""


def _inspect_cover_quality(cover_bytes: bytes | None) -> tuple[int, int, str]:
    if not cover_bytes:
        return 0, 0, "missing"
    try:
        with Image.open(BytesIO(cover_bytes)) as img:
            w, h = img.size
            if w <= 0 or h <= 0:
                return 0, 0, "missing"
            if abs(w - h) > max(w, h) * 0.08:
                return w, h, "non_square"
            if min(w, h) < 400:
                return w, h, "low_res"
            return w, h, "ok"
    except Exception:
        return 0, 0, "missing"


def cleanup_shared_folder_art(folder: str | Path) -> int:
    """
    Remove capas soltas de pasta (Folder.jpg, AlbumArtSmall.jpg, cover.jpg) — inclusive
    arquivos ocultos/sistema criados pelo Windows Media Player — para evitar que o Windows
    Explorer exiba uma capa errada compartilhada entre faixas diferentes na mesma pasta de artista.
    """
    target_dir = Path(folder)
    if not target_dir.is_dir():
        return 0
    removed = 0
    art_candidates: list[Path] = []
    for art_name in ("Folder.jpg", "folder.jpg", "AlbumArtSmall.jpg", "cover.jpg", "Cover.jpg"):
        p = target_dir / art_name
        if p.is_file():
            art_candidates.append(p)
    for pattern in ("AlbumArt_*.jpg", "AlbumArt_*.JPG"):
        for p in target_dir.glob(pattern):
            if p.is_file():
                art_candidates.append(p)
    for p in art_candidates:
        try:
            if os.name == "nt":
                import ctypes

                ctypes.windll.kernel32.SetFileAttributesW(str(p), 0x80)  # FILE_ATTRIBUTE_NORMAL
            p.unlink()
            removed += 1
        except Exception:
            pass
    return removed


def _resolve_non_colliding_path(dest: Path, src: Path, album: str = "", year: str = "") -> Path:
    """
    Garante que mover/organizar uma faixa nunca sobrescreva outra faixa existente
    (ex: regravações, versões ao vivo ou duplicatas preservadas para revisão).
    """
    dest_res = dest.resolve()
    src_res = src.resolve()
    if dest_res == src_res or not dest_res.exists():
        return dest

    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent

    candidates_suffix: list[str] = []
    yr4 = (year or "").strip()[:4]
    if yr4 and yr4.isdigit() and yr4 not in stem:
        candidates_suffix.append(f"({yr4})")
    alb_clean = (album or "").strip()
    if alb_clean and alb_clean.lower() not in ("singles", "unknown") and alb_clean.lower() not in stem.lower():
        safe_alb = re.sub(r'[<>:"/\\|?*]+', "-", alb_clean)[:40].strip()
        if safe_alb:
            candidates_suffix.append(f"({safe_alb})")

    for tag in candidates_suffix:
        cand = (parent / f"{stem} {tag}{suffix}").resolve()
        if cand == src_res or not cand.exists():
            return cand

    counter = 2
    while counter < 500:
        cand = (parent / f"{stem} ({counter}){suffix}").resolve()
        if cand == src_res or not cand.exists():
            return cand
        counter += 1
    return dest


def extract_existing_file_metadata(file_path: str | Path) -> ExtractedLocalTags:
    """Lê todos os metadados existentes de um arquivo local (.mp3, .m4a/.mp4, .flac, .opus)."""
    p = Path(file_path).resolve()
    info = ExtractedLocalTags(file_path=p)
    if not p.is_file():
        return info

    lrc_sidecar = p.with_suffix(".lrc")
    if lrc_sidecar.is_file():
        try:
            info.synced_lyrics_lrc = lrc_sidecar.read_text(encoding="utf-8", errors="replace")
            info.has_lyrics = bool(info.synced_lyrics_lrc.strip())
        except Exception:
            pass

    ext = p.suffix.lower()
    try:
        if ext == ".mp3":
            tags = ID3(str(p))
            info.title = str(tags.get("TIT2", "")).strip()
            info.artist = str(tags.get("TPE1", "")).strip()
            info.album_artist = str(tags.get("TPE2", "")).strip()
            info.album = str(tags.get("TALB", "")).strip()
            info.composer = str(tags.get("TCOM", "")).strip()
            info.record_label = str(tags.get("TPUB", "")).strip()
            info.year = str(tags.get("TDRC") or tags.get("TYER") or "").strip()
            info.orig_year = str(tags.get("TDOR") or tags.get("TORY") or "").strip()
            info.genre = str(tags.get("TCON", "")).strip()
            info.isrc = str(tags.get("TSRC", "")).strip()
            trck = str(tags.get("TRCK", "")).strip()
            if trck:
                parts = trck.split("/")
                if parts[0].isdigit():
                    info.track_number = int(parts[0])
                if len(parts) > 1 and parts[1].isdigit():
                    info.track_total = int(parts[1])
            tbpm = str(tags.get("TBPM", "")).strip()
            if tbpm.isdigit():
                info.bpm = int(tbpm)
            info.initial_key = str(tags.get("TKEY", "")).strip()
            for txxx in tags.getall("TXXX"):
                if txxx.desc.upper() == "ORIGIN" and txxx.text:
                    info.origin = str(txxx.text[0]).strip()
            apics = tags.getall("APIC")
            if apics and apics[0].data:
                info.has_cover = True
                info.cover_bytes = apics[0].data
            uslts = tags.getall("USLT")
            if uslts and uslts[0].text:
                info.unsynced_lyrics = str(uslts[0].text)
                info.has_lyrics = True
            if tags.getall("SYLT"):
                info.has_lyrics = True

        elif ext in (".m4a", ".mp4"):
            mp4 = MP4(str(p))
            t = mp4.tags or {}
            info.title = str((t.get("\xa9nam") or [""])[0]).strip()
            info.artist = str((t.get("\xa9ART") or [""])[0]).strip()
            info.album_artist = str((t.get("aART") or [""])[0]).strip()
            info.album = str((t.get("\xa9alb") or [""])[0]).strip()
            info.composer = str((t.get("\xa9wrt") or [""])[0]).strip()
            if "----:com.apple.iTunes:LABEL" in t:
                info.record_label = bytes(t["----:com.apple.iTunes:LABEL"][0]).decode("utf-8", errors="ignore").strip()
            info.year = str((t.get("\xa9day") or [""])[0]).strip()
            info.genre = str((t.get("\xa9gen") or [""])[0]).strip()
            trkn = (t.get("trkn") or [(0, 0)])[0]
            info.track_number, info.track_total = int(trkn[0] or 0), int(trkn[1] or 0)
            if "----:com.apple.iTunes:ISRC" in t:
                info.isrc = bytes(t["----:com.apple.iTunes:ISRC"][0]).decode("utf-8", errors="ignore").strip()
            if "----:com.apple.iTunes:ORIGIN" in t:
                info.origin = bytes(t["----:com.apple.iTunes:ORIGIN"][0]).decode("utf-8", errors="ignore").strip()
            covr = t.get("covr") or []
            if covr:
                info.has_cover = True
                info.cover_bytes = bytes(covr[0])
            if "\xa9lyr" in t and str(t["\xa9lyr"][0]).strip():
                info.unsynced_lyrics = str(t["\xa9lyr"][0])
                info.has_lyrics = True

        elif ext in (".flac", ".opus"):
            obj = FLAC(str(p)) if ext == ".flac" else OggOpus(str(p))
            info.title = str((obj.get("TITLE") or [""])[0]).strip()
            info.artist = str((obj.get("ARTIST") or [""])[0]).strip()
            info.album_artist = str((obj.get("ALBUMARTIST") or [""])[0]).strip()
            info.album = str((obj.get("ALBUM") or [""])[0]).strip()
            info.composer = str((obj.get("COMPOSER") or [""])[0]).strip()
            info.record_label = str((obj.get("LABEL") or [""])[0]).strip()
            info.year = str((obj.get("DATE") or [""])[0]).strip()
            info.orig_year = str((obj.get("ORIGINALYEAR") or [""])[0]).strip()
            info.genre = str((obj.get("GENRE") or [""])[0]).strip()
            info.origin = str((obj.get("ORIGIN") or [""])[0]).strip()
            info.isrc = str((obj.get("ISRC") or [""])[0]).strip()
            tn = str((obj.get("TRACKNUMBER") or ["0"])[0])
            if tn.isdigit():
                info.track_number = int(tn)
            if ext == ".flac" and getattr(obj, "pictures", None):
                info.has_cover = True
                info.cover_bytes = obj.pictures[0].data
            elif "METADATA_BLOCK_PICTURE" in obj:
                info.has_cover = True
            if "LYRICS" in obj and obj["LYRICS"]:
                info.unsynced_lyrics = "\n".join(obj["LYRICS"])
                info.has_lyrics = True
    except Exception:
        pass

    try:
        mf = mutagen.File(str(p))
        if mf is not None and getattr(mf, "info", None) is not None:
            info.duration_sec = int(round(float(getattr(mf.info, "length", 0) or 0)))
            br = int(getattr(mf.info, "bitrate", 0) or 0)
            info.bitrate_kbps = int(round(br / 1000.0)) if br >= 1000 else br
    except Exception:
        pass

    cw, ch, c_qual = _inspect_cover_quality(info.cover_bytes)
    info.cover_width = cw
    info.cover_height = ch
    info.cover_quality = c_qual

    return info


def is_path_compliant_with_standard(file_path: Path, library_root: Path, folder_template: str = "nacional_artista_album") -> bool:
    """
    Verifica se o arquivo já reside dentro da estrutura padronizada esperada.
    - Para 'nacional_artista': `Nacional|Internacional / Artista / Faixa.ext` (3 níveis).
    - Para 'artista': `Artista / Faixa.ext` (2 níveis).
    - Para 'nacional_artista_album': `Nacional|Internacional / Artista / (Ano) Álbum / 01 - Faixa.ext` (4 níveis).
    - Para 'nacional_genero_artista_album': `Nacional|Internacional / Gênero / Artista / (Ano) Álbum / 01 - Faixa.ext` (5 níveis).
    """
    try:
        rel = file_path.resolve().relative_to(library_root.resolve())
    except ValueError:
        return False

    parts = rel.parts
    if not parts or parts[0] == INBOX_FOLDER_NAME:
        return False

    if folder_template == "nacional_artista":
        return len(parts) == 3 and parts[0] in ("Nacional", "Internacional")
    if folder_template == "artista":
        return len(parts) == 2
    if folder_template == "nacional_artista_album":
        return len(parts) == 4 and parts[0] in ("Nacional", "Internacional")
    if folder_template == "nacional_genero_artista_album":
        return len(parts) >= 5 and parts[0] in ("Nacional", "Internacional")
    if folder_template == "genero_artista_album":
        return len(parts) >= 4
    if folder_template == "artista_album":
        return len(parts) >= 3
    return len(parts) >= 2


def cleanup_empty_parent_dirs(start_dir: Path, stop_root: Path) -> None:
    """Remove pastas antigas que ficaram vazias após reorganização (preservando a raiz e `_Para_Organizar`)."""
    curr = start_dir.resolve()
    root = stop_root.resolve()
    while curr != root and curr.is_relative_to(root):
        if curr.name == INBOX_FOLDER_NAME:
            break
        try:
            # Se sobrar apenas cover.jpg/folder.jpg/album.nfo sem nenhuma música, só apaga se estiver totalmente vazia
            remaining = list(curr.iterdir())
            media_left = [
                f for f in remaining if f.is_dir() or f.suffix.lower() in (".mp3", ".flac", ".m4a", ".opus", ".mp4")
            ]
            if not media_left:
                for aux in remaining:
                    if aux.name.lower() in ("cover.jpg", "folder.jpg", "album.nfo", "thumbs.db", "desktop.ini"):
                        try:
                            aux.unlink()
                        except Exception:
                            pass
            curr.rmdir()
            curr = curr.parent
        except OSError:
            break


@dataclass
class StagingProposal:
    proposal_id: str
    source_path: str
    current_rel_path: str
    suggested_rel_path: str
    title: str
    artist: str
    album_artist: str
    album: str
    year: str
    origin: str
    genre: str
    track_number: int
    isrc: str
    has_cover: bool
    has_lyrics: bool
    composer: str = ""
    is_instrumental: bool = False
    matched_online: bool = False
    cover_b64: str = ""
    source_origin: str = "external"
    needs_review: bool = True
    cover_quality: str = "missing"
    cover_dims: str = ""
    duration_sec: int = 0
    bitrate_kbps: int = 0
    reasons: list[str] = field(default_factory=list)
    _cover_bytes: bytes | None = field(default=None, repr=False)


def ensure_inbox_folder(library_root: str | Path) -> Path:
    inbox = Path(library_root).resolve() / INBOX_FOLDER_NAME
    inbox.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(inbox), 0x02)  # FILE_ATTRIBUTE_HIDDEN
        except Exception:
            pass
    return inbox


def build_staging_proposal_for_file(
    file_path: Path,
    library_root: Path,
    lookup_online: bool = True,
    normalize_genres: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    reasons: list[str] | None = None,
    source_origin: str = "external",
    needs_review: bool = True,
) -> StagingProposal:
    """
    Analisa um arquivo solto/externo, combina suas tags atuais com busca online
    (Deezer + iTunes + MusicBrainz) e monta a proposta 'Antes -> Depois'.
    """
    existing = extract_existing_file_metadata(file_path)

    track_num_m = re.match(r"^(?:track\s*)?(\d{1,3})\s*[-._\s]\s*(.+)$", file_path.stem, flags=re.IGNORECASE)
    stem_track = int(track_num_m.group(1)) if track_num_m else 0
    raw_stem = track_num_m.group(2).strip() if track_num_m else file_path.stem.strip()

    fallback_art = existing.artist or (
        file_path.parent.name
        if file_path.parent != library_root and file_path.parent.name != INBOX_FOLDER_NAME
        else ""
    )
    cleaned = smart_clean_title(existing.title or raw_stem, fallback_artist=fallback_art)

    title = existing.title or cleaned.title
    artist = existing.artist or cleaned.artist
    album_artist = existing.album_artist or normalize_artist_folder_name(artist)
    album = existing.album or "Singles"
    year = existing.year[:4] if existing.year else "2026"
    raw_genre = existing.genre or ""
    raw_composer = existing.composer or ""
    isrc = existing.isrc or ""
    track_num = existing.track_number or stem_track or 1
    cover_bytes = existing.cover_bytes
    cover_quality = existing.cover_quality
    cover_dims = f"{existing.cover_width}×{existing.cover_height}" if existing.cover_width > 0 else ""
    country_hint = ""
    matched_online = False

    # Se a capa atual estiver ausente, retangular (não 1:1) ou baixa resolução, busca a capa oficial 1:1!
    need_better_cover = cover_quality != "ok"

    if lookup_online:
        cat = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=need_better_cover)
        if cat:
            matched_online = True
            title = cat.title or title
            artist = cat.artist or artist
            album_artist = cat.album_artist or album_artist
            if album in ("", "Singles", "Unknown") and cat.album:
                album = cat.album
            if cat.release_date:
                year = cat.release_date[:4]
            if not raw_genre or raw_genre.lower() in _REFINABLE_GENERIC_GENRES:
                raw_genre = cat.genre or raw_genre
            if cat.composer:
                raw_composer = cat.composer
            isrc = isrc or cat.isrc
            country_hint = cat.country
            if cat.track_number > 0 and not existing.track_number:
                track_num = cat.track_number
            if need_better_cover and cat.artwork_bytes:
                try:
                    cover_bytes = crop_cover_with_anchor(cat.artwork_bytes, anchor="center", target_size=800)
                    cover_quality = "ok"
                    cover_dims = "800×800"
                except Exception:
                    pass

    # Se ainda houver capa retangular local e não houve substituição online, garante recorte 1:1
    if cover_bytes and cover_quality == "non_square":
        try:
            cover_bytes = crop_cover_with_anchor(cover_bytes, anchor="center", target_size=800)
            cover_quality = "ok"
            cover_dims = "800×800"
        except Exception:
            pass

    if folder_template in ("nacional_artista", "artista"):
        album_artist = normalize_artist_folder_name(album_artist or artist)

    genre = normalize_primary_genre(raw_genre, enabled=normalize_genres, artist_hint=album_artist or artist)
    is_instrumental = detect_instrumental_track(
        title=title,
        artist=artist,
        album=album,
        genre=raw_genre or genre,
        composer=raw_composer,
    )
    primary_composer = (
        resolve_primary_composer(composer=raw_composer, artist=artist, album_artist=album_artist, title=title)
        if is_instrumental
        else raw_composer
    )
    if is_instrumental:
        title = format_instrumental_title(primary_composer, title)
        if folder_template in ("nacional_artista", "artista"):
            album_artist = primary_composer

    origin = detect_origin(
        artist=album_artist or artist,
        title=title,
        album=album,
        genre=raw_genre or genre,
        isrc=isrc,
        country_code=country_hint,
        explicit_origin=existing.origin,
    )

    ext = file_path.suffix.lstrip(".").lower()
    dest = build_safe_media_path(
        base_dir=library_root,
        album_artist=album_artist,
        year=year,
        album=album,
        track_number=track_num,
        title=title,
        ext=ext,
        origin=origin,
        genre=genre,
        folder_template=folder_template,
        custom_template=custom_template,
        is_instrumental=is_instrumental,
        composer=primary_composer,
    )
    dest = _resolve_non_colliding_path(dest, file_path, album=album, year=year)

    try:
        curr_rel = str(file_path.resolve().relative_to(library_root.resolve()))
    except ValueError:
        curr_rel = file_path.name

    sug_rel = str(dest.relative_to(library_root.resolve()))
    cov_b64 = ""
    if cover_bytes:
        try:
            thumb = crop_cover_with_anchor(cover_bytes, anchor="center", target_size=160)
            cov_b64 = "data:image/jpeg;base64," + base64.b64encode(thumb).decode("ascii")
        except Exception:
            pass

    computed_reasons = list(reasons or [])
    if existing.cover_quality == "missing":
        if "Sem capa" not in computed_reasons:
            computed_reasons.append("Sem capa")
    elif existing.cover_quality == "non_square":
        computed_reasons.append(f"Capa não 1:1 ({existing.cover_width}×{existing.cover_height})")
    elif existing.cover_quality == "low_res":
        computed_reasons.append(f"Capa baixa res. ({existing.cover_width}×{existing.cover_height})")
    if not existing.has_lyrics and not is_instrumental and ext != "mp4":
        computed_reasons.append("Sem letra")
    if not existing.genre or existing.genre.lower() in _REFINABLE_GENERIC_GENRES:
        computed_reasons.append("Gênero pendente/genérico")

    prop_id = f"stg_{hashlib.sha1(str(file_path.resolve()).encode('utf-8')).hexdigest()[:10]}"
    return StagingProposal(
        proposal_id=prop_id,
        source_path=str(file_path.resolve()),
        current_rel_path=curr_rel,
        suggested_rel_path=sug_rel,
        title=title,
        artist=artist,
        album_artist=album_artist,
        album=album,
        year=year,
        origin=origin,
        genre=genre,
        track_number=track_num,
        isrc=isrc,
        has_cover=cover_bytes is not None,
        has_lyrics=existing.has_lyrics,
        composer=primary_composer,
        is_instrumental=is_instrumental,
        matched_online=matched_online,
        cover_b64=cov_b64,
        source_origin=source_origin,
        needs_review=needs_review,
        cover_quality=cover_quality,
        cover_dims=cover_dims,
        duration_sec=existing.duration_sec,
        bitrate_kbps=existing.bitrate_kbps,
        reasons=computed_reasons,
        _cover_bytes=cover_bytes,
    )


def scan_unorganized_files(
    library_root: str | Path,
    lookup_online: bool = True,
    normalize_genres: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    max_items: int = 80,
    history_db: MediaHistoryDB | None = None,
    include_external_review: bool = True,
) -> list[StagingProposal]:
    """
    Procura músicas fora da estrutura padronizada E também arquivos inseridos externamente
    que aguardam revisão/curadoria (`needs_review=1`), gerando propostas 'Antes -> Depois'.
    """
    root = Path(library_root).resolve()
    legacy_inbox = root / INBOX_FOLDER_NAME
    if legacy_inbox.is_dir():
        try:
            if not any(legacy_inbox.iterdir()):
                legacy_inbox.rmdir()
        except Exception:
            pass
    supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}

    review_map: dict[str, tuple[str, int]] = {}
    if history_db is not None and include_external_review:
        history_db.sync_filesystem_with_db(root)
        for ent in history_db.list_recent(limit=5000):
            if ent.file_path:
                review_map[str(Path(ent.file_path).resolve())] = (ent.source_origin, ent.needs_review)

    candidates: list[tuple[Path, list[str], str, bool]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in supported:
            continue
        if "._dsp_tmp" in p.name or ".part" in p.name:
            continue
        p_res = str(p.resolve())
        src_orig, n_rev = review_map.get(p_res, ("external", 1))
        out_of_std = not is_path_compliant_with_standard(p, root, folder_template=folder_template)
        is_ext_pending = include_external_review and (n_rev == 1 or src_orig == "external" and n_rev != 0)
        if out_of_std or is_ext_pending:
            rs: list[str] = []
            if is_ext_pending:
                rs.append("Inserido externamente")
            if out_of_std:
                rs.append("Fora da pasta padrão")
            candidates.append((p, rs, src_orig, bool(n_rev)))
            if len(candidates) >= max_items:
                break

    proposals: list[StagingProposal] = []
    for c_path, rs, src_orig, n_rev in candidates:
        proposals.append(
            build_staging_proposal_for_file(
                c_path,
                root,
                lookup_online=lookup_online,
                normalize_genres=normalize_genres,
                folder_template=folder_template,
                custom_template=custom_template,
                reasons=rs,
                source_origin=src_orig,
                needs_review=n_rev,
            )
        )
    return proposals


def apply_staging_proposal(
    prop_dict: dict[str, Any],
    library_root: str | Path,
    history_db: MediaHistoryDB,
    ffmpeg_path: str | None = None,
    fetch_lrc: bool = True,
    write_plex_assets: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    override_cover_bytes: bytes | None = None,
) -> Path | None:
    """
    Grava todos os metadados corrigidos (incluindo Origem, Gênero, Capa 1:1, Letra .LRC, LUFS e BPM)
    e move o arquivo (mais seu .lrc lateral, se houver) para a estrutura oficial de pastas.
    """
    src = Path(str(prop_dict["source_path"])).resolve()
    root = Path(library_root).resolve()
    if not src.is_file():
        return None

    existing = extract_existing_file_metadata(src)
    title = str(prop_dict.get("title") or existing.title or src.stem).strip()
    artist = str(prop_dict.get("artist") or existing.artist or "Artista Desconhecido").strip()
    album_artist = str(prop_dict.get("album_artist") or artist).strip()
    if folder_template in ("nacional_artista", "artista"):
        album_artist = normalize_artist_folder_name(album_artist or artist)
    album = str(prop_dict.get("album") or existing.album or "Singles").strip()
    year = str(prop_dict.get("year") or existing.year or "2026").strip()
    origin = str(prop_dict.get("origin") or "Internacional").strip()
    genre = str(prop_dict.get("genre") or existing.genre or "Outros").strip()
    track_num = int(prop_dict.get("track_number") or existing.track_number or 1)
    isrc = str(prop_dict.get("isrc") or existing.isrc or "").strip()
    raw_composer = str(prop_dict.get("composer") or existing.composer or "").strip()

    is_instrumental = bool(prop_dict.get("is_instrumental")) or detect_instrumental_track(
        title=title,
        artist=artist,
        album=album,
        genre=genre,
        composer=raw_composer,
    )
    primary_composer = (
        resolve_primary_composer(composer=raw_composer, artist=artist, album_artist=album_artist, title=title)
        if is_instrumental
        else raw_composer
    )
    if is_instrumental:
        title = format_instrumental_title(primary_composer, title)
        if folder_template in ("nacional_artista", "artista"):
            album_artist = primary_composer

    cover_bytes = override_cover_bytes or prop_dict.get("_cover_bytes") or existing.cover_bytes
    if cover_bytes is None or (override_cover_bytes is None and prop_dict.get("_cover_bytes") is None and existing.cover_quality != "ok"):
        cat = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=True)
        if cat and cat.artwork_bytes:
            try:
                cover_bytes = crop_cover_with_anchor(cat.artwork_bytes, anchor="center", target_size=800)
            except Exception:
                pass
    if cover_bytes and _inspect_cover_quality(cover_bytes)[2] == "non_square":
        try:
            cover_bytes = crop_cover_with_anchor(cover_bytes, anchor="center", target_size=800)
        except Exception:
            pass

    ext = src.suffix.lstrip(".").lower()
    dest = build_safe_media_path(
        base_dir=root,
        album_artist=album_artist,
        year=year,
        album=album,
        track_number=track_num,
        title=title,
        ext=ext,
        origin=origin,
        genre=genre,
        folder_template=folder_template,
        custom_template=custom_template,
        is_instrumental=is_instrumental,
        composer=primary_composer,
    )
    dest = _resolve_non_colliding_path(dest, src, album=album, year=year)
    dest.parent.mkdir(parents=True, exist_ok=True)

    old_parent = src.parent
    old_lrc = src.with_suffix(".lrc")
    prev_entry = history_db.get_by_file_path(src)

    if src != dest:
        history_db.remove_by_file_path(src)
        shutil.move(str(src), str(dest))
        if old_lrc.is_file():
            try:
                shutil.move(str(old_lrc), str(dest.with_suffix(".lrc")))
            except Exception:
                pass

    meta = MediaMetadata(
        title=title,
        artist=artist,
        album_artist=album_artist,
        album=album,
        track_number=track_num,
        track_total=max(track_num, existing.track_total or 1),
        composer=primary_composer,
        release_date=year,
        original_year=existing.orig_year or year[:4],
        origin=origin,
        genre=genre,
        isrc=isrc,
        bpm=existing.bpm,
        initial_key=existing.initial_key,
        cover_bytes=cover_bytes,
        unsynced_lyrics=existing.unsynced_lyrics,
        synced_lyrics_lrc=existing.synced_lyrics_lrc,
    )

    if ffmpeg_path:
        loud = analyze_ebur128_loudness(dest, ffmpeg_path=ffmpeg_path)
        if loud:
            meta.replaygain_track_gain = loud.formatted_gain
            meta.replaygain_track_peak = loud.formatted_peak
        if meta.bpm == 0 or not meta.initial_key:
            bk = detect_audio_bpm_and_key(dest, ffmpeg_path=ffmpeg_path)
            if bk:
                meta.bpm = meta.bpm or bk.bpm
                ck = camelot_from_musical_key(bk.musical_key)
                meta.initial_key = meta.initial_key or (f"{bk.musical_key} ({ck})" if ck else bk.musical_key)

    if fetch_lrc and not is_instrumental and not meta.synced_lyrics_lrc and ext != "mp4":
        lrc_res = fetch_lyrics_lrclib(artist=artist, title=title, album=album)
        if lrc_res.synced_lrc or lrc_res.plain_lyrics:
            bi_plain, bi_lrc = format_bilingual_lyrics(
                plain_lyrics=lrc_res.plain_lyrics,
                synced_lrc=lrc_res.synced_lrc,
                is_international=(origin == "Internacional"),
            )
            if bi_lrc:
                meta.synced_lyrics_lrc = bi_lrc
            if bi_plain:
                meta.unsynced_lyrics = bi_plain

    try:
        write_metadata(dest, meta, write_lrc_sidecar=False)
    except Exception:
        pass

    if folder_template in ("nacional_artista", "artista"):
        cleanup_shared_folder_art(dest.parent)
    elif write_plex_assets:
        try:
            write_media_server_assets(
                album_dir=dest.parent,
                album_title=album,
                album_artist=album_artist,
                year=year,
                genre=genre,
                cover_bytes=cover_bytes,
            )
        except Exception:
            pass

    cleanup_empty_parent_dirs(old_parent, root)

    vid_key = (
        prev_entry.video_id
        if (prev_entry and prev_entry.video_id and not prev_entry.video_id.startswith(("org_", "disk_")))
        else f"org_{hashlib.sha1(str(dest.resolve()).encode('utf-8')).hexdigest()[:12]}"
    )
    after_tags = extract_existing_file_metadata(dest)
    history_db.record_download(
        video_id=vid_key,
        title=title,
        artist=artist,
        album=album,
        file_path=dest,
        media_format=ext,
        isrc=isrc,
        origin=origin,
        genre=genre,
        source_origin=prev_entry.source_origin if prev_entry else "external",
        needs_review=0,
        duration_sec=after_tags.duration_sec,
        bitrate_kbps=after_tags.bitrate_kbps,
        year=year[:4],
        has_cover=1 if after_tags.has_cover else 0,
        cover_quality=after_tags.cover_quality,
        has_lyrics=1 if after_tags.has_lyrics else 0,
    )
    return dest


def audit_library_curation_issues(
    library_root: str | Path,
    folder_template: str = "nacional_artista_album",
) -> dict[str, Any]:
    """
    Audita todos os arquivos da biblioteca para o painel 'Saúde & Pendências da Coleção':
    - Sem Capa 1:1 (ou capa retangular/baixa resolução)
    - Sem Letra .LRC / embutida
    - Sem Gênero definido / genérico ou sem Ano
    - Fora da estrutura de pastas oficial (`Nacional|Internacional / Gênero / Artista / Álbum`)
    """
    root = Path(library_root).resolve()
    if not root.is_dir():
        return {"counts": {"missing_cover": 0, "missing_lyrics": 0, "missing_genre": 0, "outside_structure": 0}, "items": []}

    supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
    items = []
    counts = {"missing_cover": 0, "missing_lyrics": 0, "missing_genre": 0, "outside_structure": 0}

    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in supported or "._dsp_tmp" in p.name:
            continue

        tags = extract_existing_file_metadata(p)
        issues: list[str] = []

        is_inst = detect_instrumental_track(tags.title, tags.artist, tags.album, tags.genre, tags.composer)
        if tags.cover_quality != "ok":
            issues.append("missing_cover")
            counts["missing_cover"] += 1
        if not tags.has_lyrics and not is_inst and p.suffix.lower() != ".mp4":
            issues.append("missing_lyrics")
            counts["missing_lyrics"] += 1
        art_key = re.sub(r"\s+(?:feat\.|ft\.|part\.).*$", "", (tags.artist or "").strip(), flags=re.IGNORECASE).lower()
        genre_low = (tags.genre or "").strip().lower()
        artist_mapped_genre = ARTIST_DEFAULT_GENRE_MAP.get(art_key, "").lower()
        is_bad_genre = (
            not tags.genre
            or genre_low in ("music", "música", "musica", "outros", "unknown")
            or (artist_mapped_genre and genre_low in _REFINABLE_GENERIC_GENRES and genre_low != artist_mapped_genre)
            or not tags.year
        )
        if is_bad_genre:
            issues.append("missing_genre")
            counts["missing_genre"] += 1
        if not is_path_compliant_with_standard(p, root, folder_template=folder_template):
            issues.append("outside_structure")
            counts["outside_structure"] += 1

        if issues:
            try:
                rel = str(p.relative_to(root))
            except ValueError:
                rel = p.name
            items.append(
                {
                    "file_path": str(p),
                    "rel_path": rel,
                    "title": tags.title or p.stem,
                    "artist": tags.artist or p.parent.name,
                    "album": tags.album or "Singles",
                    "genre": tags.genre or "Sem Gênero",
                    "year": tags.year or "",
                    "origin": tags.origin or detect_origin(tags.artist, tags.title, tags.album, tags.genre, tags.isrc),
                    "cover_quality": tags.cover_quality,
                    "cover_dims": f"{tags.cover_width}×{tags.cover_height}" if tags.cover_width > 0 else "",
                    "duration_sec": tags.duration_sec,
                    "bitrate_kbps": tags.bitrate_kbps,
                    "issues": issues,
                }
            )

    return {"counts": counts, "items": items}


def reorganize_entire_library(
    library_root: str | Path,
    history_db: MediaHistoryDB,
    normalize_genres: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    lookup_missing_online: bool = False,
    ffmpeg_path: str | None = None,
) -> int:
    """
    Reorganiza todos os arquivos existentes na biblioteca para o padrão ativo
    (ex: `Nacional|Internacional / Gênero / Artista / (Ano) Álbum / 01 - Faixa.ext`),
    preservando tags, movendo `.lrc` laterais e limpando pastas antigas vazias.
    """
    root = Path(library_root).resolve()
    if not root.is_dir():
        return 0

    supported = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
    all_files = [
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() in supported
        and INBOX_FOLDER_NAME not in p.parts
        and "._dsp_tmp" not in p.name
    ]

    moved_count = 0
    for f_path in all_files:
        prop = build_staging_proposal_for_file(
            f_path,
            root,
            lookup_online=lookup_missing_online,
            normalize_genres=normalize_genres,
            folder_template=folder_template,
            custom_template=custom_template,
        )
        res = apply_staging_proposal(
            asdict(prop) | {"_cover_bytes": prop._cover_bytes},
            library_root=root,
            history_db=history_db,
            ffmpeg_path=None,  # Rápido: não recalcula DSP nos arquivos já medidos
            fetch_lrc=False,
            write_plex_assets=True,
            folder_template=folder_template,
            custom_template=custom_template,
        )
        if res is not None:
            moved_count += 1

    return moved_count


def build_custom_unified_album(
    library_root: str | Path,
    history_db: MediaHistoryDB,
    tracks_spec: list[dict[str, Any]],
    album_name: str,
    album_artist: str,
    origin: str,
    genre: str,
    year: str = "2026",
    is_compilation: bool = False,
    custom_cover_bytes: bytes | None = None,
    normalize_genres: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    export_m3u: bool = True,
) -> list[Path]:
    """
    Montador / Unificador de Álbum Personalizado:
    Recebe uma lista ordenada de faixas existentes (ex: de vários álbuns ou singles separados de um artista),
    permite renomear cada faixa (`new_title`), definir uma nova capa 1:1 comum a todas (`custom_cover_bytes`),
    numera sequencialmente (`01/N`..`N/N`), grava os metadados unificados e move todas para a pasta do novo álbum:
    `Nacional (ou Internacional) / Gênero / Artista / (Ano) Novo Álbum / 01 - Novo Título.ext`.
    """
    root = Path(library_root).resolve()
    valid_specs = [t for t in tracks_spec if Path(str(t.get("file_path") or "")).is_file()]
    if not valid_specs:
        return []

    clean_album = (album_name or "Coletânea Pessoal").strip()
    clean_album_artist = (album_artist or "Vários Artistas").strip()
    clean_genre = normalize_primary_genre(genre, enabled=normalize_genres, artist_hint=clean_album_artist)
    clean_origin = detect_origin(
        artist=clean_album_artist,
        album=clean_album,
        genre=clean_genre,
        explicit_origin=origin,
    )
    clean_year = (year or "2026").strip()[:4] or "2026"

    unified_cover: bytes | None = None
    if custom_cover_bytes:
        unified_cover = crop_cover_with_anchor(custom_cover_bytes, anchor="center", target_size=800)

    total_tracks = len(valid_specs)
    final_paths: list[Path] = []
    m3u_items: list[M3UTrackEntry] = []

    # Se o usuário não enviou capa nova, tenta aproveitar a melhor capa existente dentre as faixas selecionadas
    if unified_cover is None:
        for sp in valid_specs:
            ex = extract_existing_file_metadata(Path(str(sp["file_path"])))
            if ex.cover_bytes:
                unified_cover = ex.cover_bytes
                break

    for idx, spec in enumerate(valid_specs, start=1):
        src = Path(str(spec["file_path"])).resolve()
        existing = extract_existing_file_metadata(src)

        new_title = str(spec.get("new_title") or existing.title or src.stem).strip()
        track_artist = str(spec.get("artist") or existing.artist or clean_album_artist).strip()
        ext = src.suffix.lstrip(".").lower()

        dest = build_safe_media_path(
            base_dir=root,
            album_artist=clean_album_artist,
            year=clean_year,
            album=clean_album,
            track_number=idx,
            title=new_title,
            ext=ext,
            origin=clean_origin,
            genre=clean_genre,
            folder_template=folder_template,
            custom_template=custom_template,
        )
        dest.parent.mkdir(parents=True, exist_ok=True)

        old_parent = src.parent
        old_lrc = src.with_suffix(".lrc")
        prev_entry = history_db.get_by_file_path(src)

        if src != dest:
            history_db.remove_by_file_path(src)
            shutil.move(str(src), str(dest))
            if old_lrc.is_file():
                try:
                    shutil.move(str(old_lrc), str(dest.with_suffix(".lrc")))
                except Exception:
                    pass

        meta = MediaMetadata(
            title=new_title,
            artist=track_artist,
            album_artist=clean_album_artist,
            album=clean_album,
            track_number=idx,
            track_total=total_tracks,
            disc_number=1,
            disc_total=1,
            is_compilation=is_compilation,
            release_date=clean_year,
            original_year=existing.orig_year or clean_year,
            origin=clean_origin,
            genre=clean_genre,
            isrc=existing.isrc,
            bpm=existing.bpm,
            initial_key=existing.initial_key,
            cover_bytes=unified_cover or existing.cover_bytes,
            unsynced_lyrics=existing.unsynced_lyrics,
            synced_lyrics_lrc=existing.synced_lyrics_lrc,
        )

        write_metadata(dest, meta, write_lrc_sidecar=False)
        cleanup_empty_parent_dirs(old_parent, root)

        vid_key = (
            prev_entry.video_id
            if (prev_entry and prev_entry.video_id and not prev_entry.video_id.startswith(("alb_", "org_", "disk_")))
            else f"alb_{hashlib.sha1(str(dest.resolve()).encode('utf-8')).hexdigest()[:12]}"
        )
        history_db.record_download(
            video_id=vid_key,
            title=new_title,
            artist=track_artist,
            album=clean_album,
            file_path=dest,
            media_format=ext,
            isrc=existing.isrc,
            origin=clean_origin,
            genre=clean_genre,
        )

        final_paths.append(dest)
        m3u_items.append(M3UTrackEntry(file_path=dest, title=new_title, artist=track_artist))

    if final_paths:
        album_dir = final_paths[0].parent
        if export_m3u and len(m3u_items) > 1:
            try:
                export_m3u8_playlist(album_dir, clean_album, m3u_items)
            except Exception:
                pass

    return final_paths
