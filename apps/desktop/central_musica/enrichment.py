"""
Módulo de Enriquecimento Inteligente de Metadados, Capas Oficiais de Estúdio, Compositores e Letras Bilíngues:
1. Smart Title Cleaner:
   - Remove ruídos comuns de títulos do YouTube: (Official Music Video), [Official Audio], (Lyrics), [4K], (Clipe Oficial), etc.
   - Separa automaticamente "Artista - Título" quando o título contém o artista.
   - Extrai participações (feat. / ft. / part.) de forma padronizada.
2. Busca Automática de Letras Sincronizadas (.LRC) e Estáticas via API LRCLIB (lrclib.net):
   - Consulta por Artista + Título + Álbum + Duração.
   - Retorna tanto `syncedLyrics` ([mm:ss.xx]) quanto `plainLyrics`.
   - Remove timestamps `[mm:ss.xx]` para gerar letras estáticas limpas (`USLT` / `©lyr`) compatíveis com iPhone (iOS Music) e iTunes.
   - Tradução Automática para Português (`translate_lyrics_to_pt` / `format_bilingual_lyrics`) para músicas internacionais,
     exibindo cada verso original acompanhado da tradução em português no iPhone e no Karaokê.
3. Auto-Tagging Oficial via Deezer API + iTunes Search API + MusicBrainz API:
   - Obtém Álbum oficial de estúdio (ex: 'Humbug' em vez de 'Singles'), Artista do Álbum, Compositor individual + Banda
     (ex: 'Alex Turner, Arctic Monkeys' para permitir mixagem entre Arctic Monkeys, The Last Shadow Puppets e carreira solo no iPhone/iTunes),
     Gênero real (ex: 'Indie Rock' / 'Alternative'), Ano Original, Número da Faixa/Total, Disco/Total, Flag Explicit, ISRC e
     Capa Oficial do Álbum em 1000x1000 (1:1) via CDN confiável (nunca usando a miniatura do clipe do YouTube quando o álbum existe).
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


NOISE_PATTERNS = [
    r"\(\s*(?:official\s*)?(?:music\s*)?(?:video|audio|lyric\s*video|lyrics|visualizer|hd|4k|clipe\s*oficial|[aá]udio\s*oficial|legendado|traduzido)\s*\)",
    r"\[\s*(?:official\s*)?(?:music\s*)?(?:video|audio|lyric\s*video|lyrics|visualizer|hd|4k|clipe\s*oficial|[aá]udio\s*oficial|mv|hq)\s*\]",
    r"\(\s*(?:mp3|m4a|flac|aac)[_\-\s]*(?:\d{2,3}k(?:bps)?)\s*\)",
    r"\[\s*(?:mp3|m4a|flac|aac)[_\-\s]*(?:\d{2,3}k(?:bps)?)\s*\]",
    r"\(\s*\d{2,3}\s*kbps\s*\)",
    r"\b(?:official\s+music\s+video|official\s+video|official\s+audio|lyric\s+video|clipe\s+oficial|[aá]udio\s+oficial)\b",
    r"\(\s*prod\.?\s+by\s+[^)]+\)",
    r"\[\s*prod\.?\s+by\s+[^\]]+\]",
]

FEAT_PATTERN = re.compile(
    r"[\(\[]?\b(?:feat\.?|ft\.?|participa[çc][ãa]o\s+de|part\.?)\s+([^)\]\-]+)[\)\]]?",
    flags=re.IGNORECASE,
)

# Mapa de Compositores / Frontmen por Banda (conecta projetos paralelos, supergrupos e carreira solo no iTunes/iPhone)
BAND_COMPOSERS_MAP: dict[str, str] = {
    "arctic monkeys": "Alex Turner, Arctic Monkeys",
    "the last shadow puppets": "Alex Turner, Miles Kane, The Last Shadow Puppets",
    "alex turner": "Alex Turner",
    "miles kane": "Miles Kane, Alex Turner",
    "the strokes": "Julian Casablancas, The Strokes",
    "the voidz": "Julian Casablancas, The Voidz",
    "julian casablancas": "Julian Casablancas",
    "radiohead": "Thom Yorke, Jonny Greenwood, Radiohead",
    "the smile": "Thom Yorke, Jonny Greenwood, The Smile",
    "atoms for peace": "Thom Yorke, Atoms for Peace",
    "thom yorke": "Thom Yorke",
    "blur": "Damon Albarn, Graham Coxon, Blur",
    "gorillaz": "Damon Albarn, Gorillaz",
    "the good, the bad & the queen": "Damon Albarn",
    "damon albarn": "Damon Albarn",
    "oasis": "Noel Gallagher, Liam Gallagher, Oasis",
    "noel gallagher's high flying birds": "Noel Gallagher",
    "beady eye": "Liam Gallagher, Beady Eye",
    "liam gallagher": "Liam Gallagher, Noel Gallagher",
    "noel gallagher": "Noel Gallagher",
    "nirvana": "Kurt Cobain, Dave Grohl, Nirvana",
    "foo fighters": "Dave Grohl, Foo Fighters",
    "them crooked vultures": "Dave Grohl, Josh Homme, John Paul Jones",
    "queens of the stone age": "Josh Homme, Queens of the Stone Age",
    "kyuss": "Josh Homme, Kyuss",
    "eagles of death metal": "Josh Homme, Jesse Hughes",
    "the white stripes": "Jack White, The White Stripes",
    "the raconteurs": "Jack White, Brendan Benson, The Raconteurs",
    "the dead weather": "Jack White, Alison Mosshart, The Dead Weather",
    "jack white": "Jack White",
    "soundgarden": "Chris Cornell, Soundgarden",
    "audioslave": "Chris Cornell, Tom Morello, Audioslave",
    "temple of the dog": "Chris Cornell, Temple of the Dog",
    "chris cornell": "Chris Cornell",
    "rage against the machine": "Tom Morello, Zack de la Rocha, Rage Against the Machine",
    "pearl jam": "Eddie Vedder, Pearl Jam",
    "eddie vedder": "Eddie Vedder",
    "alice in chains": "Jerry Cantrell, Layne Staley, Alice in Chains",
    "stone temple pilots": "Scott Weiland, Dean DeLeo, Robert DeLeo",
    "velvet revolver": "Scott Weiland, Slash, Velvet Revolver",
    "guns n' roses": "Axl Rose, Slash, Izzy Stradlin, Guns N' Roses",
    "slash": "Slash",
    "linkin park": "Mike Shinoda, Chester Bennington, Linkin Park",
    "fort minor": "Mike Shinoda, Fort Minor",
    "dead by sunrise": "Chester Bennington",
    "mike shinoda": "Mike Shinoda",
    "system of a down": "Serj Tankian, Daron Malakian, System of a Down",
    "scars on broadway": "Daron Malakian, Scars on Broadway",
    "serj tankian": "Serj Tankian",
    "red hot chili peppers": "Anthony Kiedis, Flea, John Frusciante, Chad Smith",
    "john frusciante": "John Frusciante",
    "the smiths": "Morrissey, Johnny Marr, The Smiths",
    "morrissey": "Morrissey",
    "joy division": "Ian Curtis, Bernard Sumner, Peter Hook, Joy Division",
    "new order": "Bernard Sumner, Peter Hook, New Order",
    "the cure": "Robert Smith, The Cure",
    "depeche mode": "Martin L. Gore, Dave Gahan, Depeche Mode",
    "pink floyd": "Roger Waters, David Gilmour, Richard Wright, Pink Floyd",
    "david gilmour": "David Gilmour, Pink Floyd",
    "roger waters": "Roger Waters, Pink Floyd",
    "led zeppelin": "Jimmy Page, Robert Plant, John Paul Jones, John Bonham",
    "the beatles": "John Lennon, Paul McCartney, George Harrison, The Beatles",
    "wings": "Paul McCartney, Wings",
    "paul mccartney": "Paul McCartney, John Lennon",
    "john lennon": "John Lennon, Paul McCartney",
    "george harrison": "George Harrison",
    "queen": "Freddie Mercury, Brian May, Roger Taylor, John Deacon, Queen",
    "black sabbath": "Ozzy Osbourne, Tony Iommi, Geezer Butler, Bill Ward",
    "ozzy osbourne": "Ozzy Osbourne",
    "metallica": "James Hetfield, Lars Ulrich, Metallica",
    "iron maiden": "Steve Harris, Bruce Dickinson, Iron Maiden",
    "megadeth": "Dave Mustaine, Megadeth",
    "slipknot": "Corey Taylor, Jim Root, Shawn Crahan, Slipknot",
    "stone sour": "Corey Taylor, Jim Root, Stone Sour",
    "muse": "Matt Bellamy, Muse",
    "coldplay": "Chris Martin, Jonny Buckland, Guy Berryman, Will Champion",
    "the killers": "Brandon Flowers, The Killers",
    "franz ferdinand": "Alex Kapranos, Franz Ferdinand",
    "interpol": "Paul Banks, Daniel Kessler, Interpol",
    "arcade fire": "Win Butler, Régine Chassagne, Arcade Fire",
    "tame impala": "Kevin Parker, Tame Impala",
    "daft punk": "Thomas Bangalter, Guy-Manuel de Homem-Christo, Daft Punk",
    "nine inch nails": "Trent Reznor, Atticus Ross, Nine Inch Nails",
    "green day": "Billie Joe Armstrong, Green Day",
    "blink-182": "Mark Hoppus, Tom DeLonge, Travis Barker, blink-182",
    "angels & airwaves": "Tom DeLonge",
    "+44": "Mark Hoppus, Travis Barker",
    "box car racer": "Tom DeLonge, Travis Barker",
    "paramore": "Hayley Williams, Taylor York, Paramore",
    "hayley williams": "Hayley Williams",
    "my chemical romance": "Gerard Way, My Chemical Romance",
    "fall out boy": "Patrick Stump, Pete Wentz, Fall Out Boy",
    "panic! at the disco": "Brendon Urie, Panic! At The Disco",
    "twenty one pilots": "Tyler Joseph, Josh Dun, Twenty One Pilots",
    "imagine dragons": "Dan Reynolds, Imagine Dragons",
    "the black keys": "Dan Auerbach, Patrick Carney, The Black Keys",
    "the arcs": "Dan Auerbach, The Arcs",
    "royal blood": "Mike Kerr, Ben Thatcher, Royal Blood",
    "bring me the horizon": "Oli Sykes, Bring Me The Horizon",
    "deftones": "Chino Moreno, Deftones",
    "team sleep": "Chino Moreno",
    "crosses": "Chino Moreno",
    "tool": "Maynard James Keenan, Adam Jones, Danny Carey, Justin Chancellor",
    "a perfect circle": "Maynard James Keenan, Billy Howerdel",
    "puscifer": "Maynard James Keenan",
    "evanescence": "Amy Lee, Evanescence",
    "nightwish": "Tuomas Holopainen, Nightwish",
    "epica": "Mark Jansen, Simone Simons, Epica",
    "within temptation": "Sharon den Adel, Robert Westerholt",
    "ghost": "Tobias Forge, Ghost",
    # Bandas Nacionais (Brasil)
    "legião urbana": "Renato Russo, Dado Villa-Lobos, Marcelo Bonfá, Legião Urbana",
    "legiao urbana": "Renato Russo, Dado Villa-Lobos, Marcelo Bonfá, Legião Urbana",
    "renato russo": "Renato Russo, Legião Urbana",
    "barão vermelho": "Cazuza, Roberto Frejat, Barão Vermelho",
    "barao vermelho": "Cazuza, Roberto Frejat, Barão Vermelho",
    "cazuza": "Cazuza, Roberto Frejat",
    "frejat": "Roberto Frejat, Cazuza",
    "charlie brown jr.": "Chorão, Champignon, Marcão Britto, Thiago Castanho, Charlie Brown Jr.",
    "charlie brown jr": "Chorão, Champignon, Marcão Britto, Thiago Castanho, Charlie Brown Jr.",
    "engenheiros do hawaii": "Humberto Gessinger, Engenheiros do Hawaii",
    "pouca vogal": "Humberto Gessinger, Duca Leindecker",
    "humberto gessinger": "Humberto Gessinger",
    "o rappa": "Marcelo Falcão, Xandão, Lauro Farias, Marcelo Lobato, O Rappa",
    "marcelo falcão": "Marcelo Falcão, O Rappa",
    "los hermanos": "Marcelo Camelo, Rodrigo Amarante, Los Hermanos",
    "banda do mar": "Marcelo Camelo, Mallu Magalhães",
    "marcelo camelo": "Marcelo Camelo, Los Hermanos",
    "rodrigo amarante": "Rodrigo Amarante, Los Hermanos",
    "titãs": "Arnaldo Antunes, Nando Reis, Paulo Miklos, Branco Mello, Sérgio Britto, Tony Bellotto, Titãs",
    "titas": "Arnaldo Antunes, Nando Reis, Paulo Miklos, Branco Mello, Sérgio Britto, Tony Bellotto, Titãs",
    "tribalistas": "Marisa Monte, Arnaldo Antunes, Carlinhos Brown, Tribalistas",
    "marisa monte": "Marisa Monte, Arnaldo Antunes, Carlinhos Brown",
    "arnaldo antunes": "Arnaldo Antunes, Titãs",
    "nando reis": "Nando Reis, Titãs",
    "os paralamas do sucesso": "Herbert Vianna, Bi Ribeiro, João Barone, Os Paralamas do Sucesso",
    "paralamas do sucesso": "Herbert Vianna, Bi Ribeiro, João Barone, Os Paralamas do Sucesso",
    "skank": "Samuel Rosa, Henrique Portugal, Lelo Zaneti, Haroldo Ferretti, Skank",
    "samuel rosa": "Samuel Rosa, Skank",
    "capital inicial": "Dinho Ouro Preto, Flávio Lemos, Fê Lemos, Yves Passarell, Capital Inicial",
    "aborto elétrico": "Renato Russo, Fê Lemos, Flávio Lemos",
    "jota quest": "Rogério Flausino, Marco Túlio Lara, PJ, Paulinho Fonseca, Márcio Buzelin, Jota Quest",
    "pitty": "Pitty",
    "agridoce": "Pitty, Martin Mendonça",
    "cpm 22": "Badauí, Luciano Garcia, Fernando Sanches, Japinha, CPM 22",
    "nx zero": "Di Ferrero, Gee Rocha, Filipe, Caco Grandino, Dani Weksler, NX Zero",
    "fresno": "Lucas Silveira, Vavo, Guerra, Fresno",
    "sepultura": "Max Cavalera, Igor Cavalera, Andreas Kisser, Paulo Jr., Sepultura",
    "soulfly": "Max Cavalera, Soulfly",
    "cavalera conspiracy": "Max Cavalera, Igor Cavalera",
    "angra": "Rafael Bittencourt, Kiko Loureiro, Andre Matos, Edu Falaschi, Angra",
    "shaman": "Andre Matos, Luis Mariutti, Ricardo Confessori, Hugo Mariutti, Shaman",
    "edu falaschi": "Edu Falaschi, Angra",
    "andre matos": "Andre Matos, Angra, Shaman",
    "os mutantes": "Rita Lee, Arnaldo Baptista, Sérgio Dias, Os Mutantes",
    "mutantes": "Rita Lee, Arnaldo Baptista, Sérgio Dias, Os Mutantes",
    "rita lee": "Rita Lee, Roberto de Carvalho",
    "raul seixas": "Raul Seixas, Paulo Coelho",
    "secos & molhados": "Ney Matogrosso, João Ricardo, Gerson Conrad",
    "ney matogrosso": "Ney Matogrosso",
    "chico buarque": "Chico Buarque",
    "tom jobim": "Antônio Carlos Jobim, Vinicius de Moraes",
    "antonio carlos jobim": "Antônio Carlos Jobim, Vinicius de Moraes",
    "caetano veloso": "Caetano Veloso",
    "gilberto gil": "Gilberto Gil",
    "milton nascimento": "Milton Nascimento, Lô Borges, Fernando Brant",
    "djavan": "Djavan",
    "tim maia": "Tim Maia",
    "jorge ben jor": "Jorge Ben Jor",
    "jorge ben": "Jorge Ben Jor",
    "racionais mc's": "Mano Brown, Edi Rock, Ice Blue, KL Jay, Racionais MC's",
    "racionais mcs": "Mano Brown, Edi Rock, Ice Blue, KL Jay, Racionais MC's",
    "mano brown": "Mano Brown, Racionais MC's",
    "planet hemp": "Marcelo D2, BNegão, Planet Hemp",
    "marcelo d2": "Marcelo D2, Planet Hemp",
    "natiruts": "Alexandre Carlo, Natiruts",
    "maneva": "Tales de Polli, Maneva",
    "anavitória": "Ana Caetano, Vitória Falcão, Anavitória",
    "lagum": "Pedro Calais, Otavio Cardoso, Jorge, Chicão, Tio Wilson, Lagum",
}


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
    country: str = ""
    explicit: bool = False
    bpm: int = 0
    artwork_1000_url: str = ""
    artwork_bytes: bytes | None = None
    source: str = ""


@dataclass
class LyricsResult:
    synced_lrc: str = ""
    plain_lyrics: str = ""
    source: str = ""
    is_instrumental: bool = False


KNOWN_INSTRUMENTAL_COMPOSERS: dict[str, str] = {
    # Clássicos
    "ludwig van beethoven": "Ludwig van Beethoven",
    "beethoven": "Ludwig van Beethoven",
    "wolfgang amadeus mozart": "Wolfgang Amadeus Mozart",
    "mozart": "Wolfgang Amadeus Mozart",
    "johann sebastian bach": "Johann Sebastian Bach",
    "bach": "Johann Sebastian Bach",
    "frédéric chopin": "Frédéric Chopin",
    "frederic chopin": "Frédéric Chopin",
    "chopin": "Frédéric Chopin",
    "claude debussy": "Claude Debussy",
    "debussy": "Claude Debussy",
    "antonio vivaldi": "Antonio Vivaldi",
    "vivaldi": "Antonio Vivaldi",
    "pyotr ilyich tchaikovsky": "Pyotr Ilyich Tchaikovsky",
    "tchaikovsky": "Pyotr Ilyich Tchaikovsky",
    "sergei rachmaninoff": "Sergei Rachmaninoff",
    "rachmaninoff": "Sergei Rachmaninoff",
    "franz liszt": "Franz Liszt",
    "liszt": "Franz Liszt",
    "franz schubert": "Franz Schubert",
    "schubert": "Franz Schubert",
    "robert schumann": "Robert Schumann",
    "schumann": "Robert Schumann",
    "johannes brahms": "Johannes Brahms",
    "brahms": "Johannes Brahms",
    "antonín dvořák": "Antonín Dvořák",
    "antonin dvorak": "Antonín Dvořák",
    "dvořák": "Antonín Dvořák",
    "dvorak": "Antonín Dvořák",
    "maurice ravel": "Maurice Ravel",
    "ravel": "Maurice Ravel",
    "erik satie": "Erik Satie",
    "satie": "Erik Satie",
    "niccolò paganini": "Niccolò Paganini",
    "paganini": "Niccolò Paganini",
    "george frideric handel": "George Frideric Handel",
    "handel": "George Frideric Handel",
    "joseph haydn": "Joseph Haydn",
    "haydn": "Joseph Haydn",
    "felix mendelssohn": "Felix Mendelssohn",
    "mendelssohn": "Felix Mendelssohn",
    "gustav mahler": "Gustav Mahler",
    "mahler": "Gustav Mahler",
    "dmitri shostakovich": "Dmitri Shostakovich",
    "shostakovich": "Dmitri Shostakovich",
    "sergei prokofiev": "Sergei Prokofiev",
    "prokofiev": "Sergei Prokofiev",
    "igor stravinsky": "Igor Stravinsky",
    "stravinsky": "Igor Stravinsky",
    "jean sibelius": "Jean Sibelius",
    "sibelius": "Jean Sibelius",
    "edvard grieg": "Edvard Grieg",
    "grieg": "Edvard Grieg",
    "edward elgar": "Edward Elgar",
    "elgar": "Edward Elgar",
    "camille saint-saëns": "Camille Saint-Saëns",
    "camille saint-saens": "Camille Saint-Saëns",
    "saint-saëns": "Camille Saint-Saëns",
    "georges bizet": "Georges Bizet",
    "bizet": "Georges Bizet",
    "giuseppe verdi": "Giuseppe Verdi",
    "verdi": "Giuseppe Verdi",
    "giacomo puccini": "Giacomo Puccini",
    "puccini": "Giacomo Puccini",
    "gioachino rossini": "Gioachino Rossini",
    "rossini": "Gioachino Rossini",
    # Brasileiros instrumentais / choro / violão
    "heitor villa-lobos": "Heitor Villa-Lobos",
    "villa-lobos": "Heitor Villa-Lobos",
    "ernesto nazareth": "Ernesto Nazareth",
    "chiquinha gonzaga": "Chiquinha Gonzaga",
    "pixinguinha": "Pixinguinha",
    "jacob do bandolim": "Jacob do Bandolim",
    "baden powell": "Baden Powell",
    "egberto gismonti": "Egberto Gismonti",
    "hermeto pascoal": "Hermeto Pascoal",
    # Trilhas Sonoras, Neoclássica, Jogos & Instrumentais Modernos
    "hans zimmer": "Hans Zimmer",
    "joe hisaishi": "Joe Hisaishi",
    "john williams": "John Williams",
    "ennio morricone": "Ennio Morricone",
    "howard shore": "Howard Shore",
    "ludovico einaudi": "Ludovico Einaudi",
    "yiruma": "Yiruma",
    "max richter": "Max Richter",
    "yann tiersen": "Yann Tiersen",
    "ryuichi sakamoto": "Ryuichi Sakamoto",
    "ólafur arnalds": "Ólafur Arnalds",
    "olafur arnalds": "Ólafur Arnalds",
    "nils frahm": "Nils Frahm",
    "alexandre desplat": "Alexandre Desplat",
    "thomas newman": "Thomas Newman",
    "james horner": "James Horner",
    "alan silvestri": "Alan Silvestri",
    "danny elfman": "Danny Elfman",
    "ramin djawadi": "Ramin Djawadi",
    "ludwig göransson": "Ludwig Göransson",
    "ludwig goransson": "Ludwig Göransson",
    "justin hurwitz": "Justin Hurwitz",
    "nicholas britell": "Nicholas Britell",
    "gustavo santaolalla": "Gustavo Santaolalla",
    "michael giacchino": "Michael Giacchino",
    "shiro sagisu": "Shiro Sagisu",
    "hiroyuki sawano": "Hiroyuki Sawano",
    "nobuo uematsu": "Nobuo Uematsu",
    "koji kondo": "Koji Kondo",
    "yasunori mitsuda": "Yasunori Mitsuda",
    "yoko shimomura": "Yoko Shimomura",
    "jeremy soule": "Jeremy Soule",
    "austin wintory": "Austin Wintory",
    "gareth coker": "Gareth Coker",
    "christopher larkin": "Christopher Larkin",
    "c418": "C418",
    "toby fox": "Toby Fox",
    "brian eno": "Brian Eno",
    "vangelis": "Vangelis",
    "jean-michel jarre": "Jean-Michel Jarre",
    "kitaro": "Kitaro",
    "kenny g": "Kenny G",
    "lindsey stirling": "Lindsey Stirling",
    "2cellos": "2Cellos",
    "hauser": "Hauser",
    "polyphia": "Polyphia",
    "intervals": "Intervals",
    "plini": "Plini",
    "ichika nito": "Ichika Nito",
    "sungha jung": "Sungha Jung",
}

_GENERIC_ARTIST_NAMES = {
    "artista desconhecido",
    "artistas desconhecidos",
    "desconhecido",
    "various artists",
    "vários artistas",
    "varios artistas",
    "youtube",
    "youtube music",
}

_STRONG_INSTRUMENTAL_GENRES = (
    "clássica",
    "classica",
    "classical",
    "orchestral",
    "piano",
    "erudito",
    "instrumental",
    "ambient",
    "new age",
    "neoclassical",
    "chamber music",
    "baroque",
    "choro",
    "chorinho",
    "lofi",
    "lo-fi",
)

_SOUNDTRACK_GENRES = (
    "trilhas sonoras",
    "trilha sonora",
    "soundtrack",
    "score",
    "film score",
    "ost",
)

_INSTRUMENTAL_TITLE_PATTERN = re.compile(
    r"(?:"
    r"\binstrumental\b|\bkaraoke\b|\bbacking\s+track\b|\bminus\s+one\b|"
    r"\bpiano\s+(?:version|cover|solo|arrangement)\b|"
    r"\bguitar\s+(?:solo|cover|version)\b|"
    r"\bviolin\s+(?:solo|cover|version)\b|"
    r"\bcello\s+(?:solo|cover|version)\b|"
    r"\borchestral\b|\bsymphony\b|\bsinfonia\b|\bconcerto\b|\bsonata\b|"
    r"\bnocturne\b|\bnoturno\b|\b[eé]tude\b|\bpr[eé]lude\b|\bprel[uú]dio\b|"
    r"\bserenade\b|\bserenata\b|\bsuite\b|\boverture\b|\badagio\b|\ballegro\b|"
    r"\bandante\b|\blargo\b|\brequiem\b|\bvalsa\b|\bwaltz\b|\brhapsody\b|"
    r"\bfantasia\b|\bberceuse\b|\bbagatelle\b|\bintermezzo\b|"
    r"\bop\.\s*\d+|\bopus\s*\d+|\bbwv\s*\d+|\bkv\.?\s*\d+|\bk\.\s*\d+|\brv\s*\d+|\bhob\.\s*[ivx\d]+"
    r")",
    flags=re.IGNORECASE,
)

_SOUNDTRACK_TITLE_MARKERS = re.compile(
    r"\b(?:theme|ost|score|suite|main\s+title|overture|medley|instrumental)\b",
    flags=re.IGNORECASE,
)


def smart_clean_title(raw_title: str, fallback_artist: str = "") -> CleanedTrackInfo:
    """
    Limpa títulos poluídos do YouTube, separa 'Artista - Música' se aplicável
    e normaliza participações (feat./ft.).
    """
    if not raw_title:
        return CleanedTrackInfo(artist=fallback_artist or "Artista Desconhecido", title="Faixa Desconhecida")

    working = raw_title.strip()

    # Remove sufixo "- Topic" ou "Official" do artista fallback
    clean_fallback_artist = re.sub(
        r"\s*(?:-\s*Topic|VEVO|Official\s*Channel|Oficial)$",
        "",
        fallback_artist or "",
        flags=re.IGNORECASE,
    ).strip()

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


def clean_album_name(raw_album: str) -> str:
    """
    Limpa sufixos comerciais de plataformas de streaming nos nomes de álbuns
    (ex: 'Humbug (Bonus Track Version)' -> 'Humbug', 'AM (Deluxe Edition)' -> 'AM')
    para manter a biblioteca e o iPhone/iTunes organizados.
    """
    if not raw_album:
        return ""
    alb = raw_album.strip()
    alb = re.sub(
        r"\s*[\(\[]\s*(?:bonus\s+track\s+version|deluxe\s*(?:edition|version)?|expanded\s+edition|"
        r"special\s+edition|remastered(?:\s+\d{4})?|standard\s+edition|explicit\s+version|clean\s+version)\s*[\)\]]",
        "",
        alb,
        flags=re.IGNORECASE,
    ).strip()
    return alb or raw_album.strip()


def resolve_composer_for_artist(
    artist: str,
    album_artist: str = "",
    api_contributors: list[str] | None = None,
    existing_composer: str = "",
) -> str:
    """
    Resolve o campo Compositor (`TCOM` / `©wrt`) incluindo sempre o compositor/vocalista principal
    junto com o nome da banda (ex: 'Alex Turner, Arctic Monkeys' para Arctic Monkeys e The Last Shadow Puppets).
    Assim, ao clicar no compositor no iTunes ou iPhone, o usuário pode tocar um mix de todas as bandas
    e carreira solo daquele artista.
    """
    parts: list[str] = []

    def _add_unique(name_str: str) -> None:
        for token in [t.strip() for t in name_str.split(",") if t.strip()]:
            if not any(token.lower() == p.lower() for p in parts):
                parts.append(token)

    if api_contributors:
        for c in api_contributors:
            _add_unique(c)

    for candidate in (artist, album_artist):
        if not candidate:
            continue
        base = re.sub(r"\s+(?:feat\.|ft\.|part\.).*$", "", candidate, flags=re.IGNORECASE).strip()
        key = base.lower()
        if key in BAND_COMPOSERS_MAP:
            _add_unique(BAND_COMPOSERS_MAP[key])
        else:
            # Verifica se alguma chave conhecida está contida (ex: "Arctic Monkeys feat. ...")
            for b_key, b_comp in BAND_COMPOSERS_MAP.items():
                if b_key == key:
                    _add_unique(b_comp)
                    break

    if existing_composer and existing_composer.lower() not in ("artistas desconhecidos", "artista desconhecido", "youtube music"):
        _add_unique(existing_composer)

    if artist and artist.lower() not in ("artista desconhecido",):
        _add_unique(re.sub(r"\s+(?:feat\.|ft\.|part\.).*$", "", artist, flags=re.IGNORECASE).strip())

    return ", ".join(parts) if parts else (artist or "Artista Desconhecido")


def normalize_artist_folder_name(artist: str) -> str:
    """
    Normaliza o nome do artista principal para agrupamento de pastas, removendo sufixos
    de canal ('- Topic', 'VEVO', 'Official') e participações ('feat.', 'ft.', 'part.').
    """
    val = (artist or "").strip()
    if not val:
        return "Artista Desconhecido"
    val = re.sub(
        r"\s*(?:-\s*Topic|VEVO|Official\s*Channel|Oficial)$",
        "",
        val,
        flags=re.IGNORECASE,
    ).strip()
    val = re.sub(
        r"\s+[\(\[]?\b(?:feat\.?|ft\.?|part\.?|participa[çc][ãa]o(?:\s+de)?)\b.*$",
        "",
        val,
        flags=re.IGNORECASE,
    ).strip()
    val = re.sub(r"\s+", " ", val).strip(" -–—,")
    return val or "Artista Desconhecido"


def _find_known_instrumental_composer(*texts: str) -> str:
    combined_low = " ".join(t for t in texts if t).lower()
    if not combined_low:
        return ""
    # Verifica nomes mais longos primeiro (ex: 'ludwig van beethoven' antes de 'beethoven')
    for key in sorted(KNOWN_INSTRUMENTAL_COMPOSERS.keys(), key=len, reverse=True):
        if re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", combined_low):
            return KNOWN_INSTRUMENTAL_COMPOSERS[key]
    return ""


def detect_instrumental_track(
    title: str,
    artist: str = "",
    album: str = "",
    genre: str = "",
    composer: str = "",
    lrclib_instrumental: bool = False,
) -> bool:
    """
    Detecta se uma faixa é instrumental / clássica / trilha sonora instrumental
    por sinal da API LRCLIB, marcadores no título/álbum, gênero ou compositor conhecido.
    """
    if lrclib_instrumental:
        return True

    title_str = (title or "").strip()
    album_str = (album or "").strip()
    genre_low = (genre or "").strip().lower()

    if _INSTRUMENTAL_TITLE_PATTERN.search(title_str) or _INSTRUMENTAL_TITLE_PATTERN.search(album_str):
        return True

    if genre_low and any(g in genre_low for g in _STRONG_INSTRUMENTAL_GENRES):
        return True

    matched_composer = _find_known_instrumental_composer(composer, artist, title_str)
    if matched_composer:
        return True

    if genre_low and any(sg in genre_low for sg in _SOUNDTRACK_GENRES):
        if _SOUNDTRACK_TITLE_MARKERS.search(title_str):
            return True

    return False


def resolve_primary_composer(
    composer: str = "",
    artist: str = "",
    album_artist: str = "",
    title: str = "",
) -> str:
    """
    Retorna um único nome limpo de compositor principal para prefixar faixas instrumentais
    (`Compositor - Nome da Música`), evitando valores genéricos como 'Various Artists'.
    """
    if composer:
        for token in [t.strip() for t in re.split(r"[,;/]", composer) if t.strip()]:
            if token.lower() not in _GENERIC_ARTIST_NAMES:
                known = _find_known_instrumental_composer(token)
                return known or token

    known = _find_known_instrumental_composer(artist, album_artist, title)
    if known:
        return known

    for cand in (album_artist, artist):
        cleaned = normalize_artist_folder_name(cand)
        if cleaned.lower() not in _GENERIC_ARTIST_NAMES:
            return cleaned

    return "Compositor Desconhecido"


def format_instrumental_title(composer: str, title: str) -> str:
    """
    Formata o nome de uma música instrumental como `Compositor - Nome da Música`,
    evitando duplicação caso o título já comece com o nome (ou sobrenome) do compositor.
    """
    clean_title = (title or "").strip() or "Faixa Instrumental"
    clean_comp = (composer or "").strip()
    if not clean_comp or clean_comp.lower() in _GENERIC_ARTIST_NAMES:
        return clean_title

    t_low = clean_title.lower()
    c_low = clean_comp.lower()
    if t_low.startswith(c_low + " - ") or t_low.startswith(c_low + " – ") or t_low.startswith(c_low + ": "):
        return clean_title

    last_name = clean_comp.split()[-1].strip(",.").lower()
    if len(last_name) >= 4:
        for sep in (" - ", " – ", ": "):
            if t_low.startswith(last_name + sep):
                return clean_title

    return f"{clean_comp} - {clean_title}"


def strip_lrc_timestamps(lrc_text: str) -> str:
    """
    Remove marcações `[mm:ss.xx]` de uma letra sincronizada (.LRC) para produzir
    a letra limpa exigida pelo frame `USLT` (ID3v2.4) e `©lyr` (MP4/iTunes) do iPhone.
    """
    if not lrc_text:
        return ""
    lines_out: list[str] = []
    for line in lrc_text.splitlines():
        cleaned = re.sub(r"\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]", "", line).strip()
        # Ignora metadados de cabeçalho LRC como [ar:Arctic Monkeys], [ti:Cornerstone]
        if re.match(r"^\[[a-z]{2,4}:.*\]$", cleaned, flags=re.IGNORECASE):
            continue
        lines_out.append(cleaned)
    return "\n".join(lines_out).strip()


def translate_lyrics_to_pt(text: str, timeout: int = 7) -> str:
    """
    Traduz a letra de uma música internacional para Português (`pt`) utilizando o endpoint
    público de tradução (`translate.googleapis.com`), preservando a estrutura linha a linha.
    """
    clean_txt = strip_lrc_timestamps(text).strip()
    if not clean_txt:
        return ""

    # Limita a ~3500 caracteres para tradução rápida em uma única chamada
    snippet = clean_txt[:3500]
    params = urllib.parse.urlencode(
        {
            "client": "gtx",
            "sl": "auto",
            "tl": "pt",
            "dt": "t",
            "q": snippet,
        }
    )
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
            return ""
        detected_lang = str(payload[2] if len(payload) > 2 else "").lower()
        if detected_lang.startswith("pt"):
            return ""  # Já está em português
        translated_chunks = [str(seg[0]) for seg in payload[0] if isinstance(seg, list) and seg and seg[0]]
        return "".join(translated_chunks).strip()
    except Exception:
        return ""


def format_bilingual_lyrics(
    plain_lyrics: str = "",
    synced_lrc: str = "",
    is_international: bool = True,
    timeout: int = 7,
) -> tuple[str, str]:
    """
    Gera letras completas para a faixa:
    - Garante que `plain_lyrics` (`USLT` / `©lyr` lido pelo iPhone/iTunes) NUNCA fique vazio quando
      houver `synced_lrc` (extraindo os versos sem timestamp).
    - Quando a faixa é `Internacional`, traduz os versos para Português e monta:
      1. `bilingual_plain`: Letra Original + Tradução em Português (verso a verso + seção completa),
         para leitura imediata no iPhone (iOS Music) e iTunes.
      2. `bilingual_lrc`: Cada linha `[mm:ss.xx] Verso Original / Tradução PT` para o Karaokê .LRC!
    """
    base_plain = (plain_lyrics or "").strip() or strip_lrc_timestamps(synced_lrc)
    if not base_plain:
        return "", synced_lrc

    # Evita duplicar tradução se já tiver sido traduzida antes
    if "TRADUÇÃO (PORTUGUÊS)" in base_plain or " / " in synced_lrc:
        return base_plain, synced_lrc

    if not is_international:
        return base_plain, synced_lrc

    orig_lines = [ln.strip() for ln in base_plain.splitlines()]
    non_empty_orig = [ln for ln in orig_lines if ln]
    if not non_empty_orig:
        return base_plain, synced_lrc

    joined_for_trans = "\n".join(non_empty_orig)
    translated_text = translate_lyrics_to_pt(joined_for_trans, timeout=timeout)
    if not translated_text:
        return base_plain, synced_lrc

    trans_lines = [ln.strip() for ln in translated_text.splitlines() if ln.strip()]

    # 1. Monta letra estática bilíngue para iPhone / iTunes (USLT / ©lyr)
    if len(trans_lines) == len(non_empty_orig):
        interleaved: list[str] = []
        t_idx = 0
        for raw_ln in orig_lines:
            if not raw_ln:
                interleaved.append("")
                continue
            pt_ln = trans_lines[t_idx]
            t_idx += 1
            if pt_ln.lower() != raw_ln.lower():
                interleaved.append(f"{raw_ln}\n({pt_ln})")
            else:
                interleaved.append(raw_ln)
        bilingual_plain = "\n\n".join(interleaved).strip()
    else:
        bilingual_plain = (
            f"{base_plain}\n\n"
            f"══════════════════════════\n"
            f"TRADUÇÃO (PORTUGUÊS)\n"
            f"══════════════════════════\n\n"
            f"{translated_text}"
        )

    # 2. Se houver LRC sincronizado, anexa a tradução em cada timestamp `[mm:ss.xx] Original • Tradução`
    bilingual_lrc = synced_lrc
    if synced_lrc and len(trans_lines) == len(non_empty_orig):
        ts_pattern = re.compile(r"^(\[\d{1,2}:\d{2}(?:\.\d{1,3})?\])\s*(.*)$")
        lrc_out: list[str] = []
        t_idx = 0
        for raw_lrc_line in synced_lrc.splitlines():
            m = ts_pattern.match(raw_lrc_line.strip())
            if m:
                ts_tag, lyric_body = m.group(1), m.group(2).strip()
                if lyric_body and t_idx < len(trans_lines):
                    pt_ln = trans_lines[t_idx]
                    t_idx += 1
                    if pt_ln.lower() != lyric_body.lower():
                        lrc_out.append(f"{ts_tag} {lyric_body}  •  {pt_ln}")
                    else:
                        lrc_out.append(f"{ts_tag} {lyric_body}")
                else:
                    lrc_out.append(raw_lrc_line)
            else:
                lrc_out.append(raw_lrc_line)
        bilingual_lrc = "\n".join(lrc_out)

    return bilingual_plain, bilingual_lrc


def _http_get_json(url: str, timeout: int = 7) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CentralDeMusicaStudio/7.0",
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
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(15 * 1024 * 1024)
            return data if data and len(data) > 512 else None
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
    e letras estáticas para a faixa. Se o LRCLIB retornar apenas `syncedLyrics`, gera
    automaticamente `plain_lyrics` removendo os timestamps `[mm:ss.xx]`.
    """
    cleaned = smart_clean_title(title, artist)
    base_artist = re.sub(r"\s+feat\..*$", "", cleaned.artist, flags=re.IGNORECASE).strip()
    base_title = cleaned.title.strip()

    if not base_title:
        return LyricsResult()

    params: dict[str, str] = {"track_name": base_title}
    if base_artist and base_artist != "Artista Desconhecido":
        params["artist_name"] = base_artist

    search_url = f"https://lrclib.net/api/search?{urllib.parse.urlencode(params)}"
    try:
        results = _http_get_json(search_url, timeout=timeout)
        if isinstance(results, list) and results:
            best = None
            best_score = -999
            for item in results:
                if not isinstance(item, dict):
                    continue
                score = 0
                if item.get("syncedLyrics"):
                    score += 50
                elif item.get("plainLyrics"):
                    score += 20
                elif item.get("instrumental"):
                    score += 15
                item_artist = str(item.get("artistName") or "").lower()
                if base_artist and base_artist.lower() in item_artist:
                    score += 25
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
                synced = str(best.get("syncedLyrics") or "").strip()
                plain = str(best.get("plainLyrics") or "").strip()
                if synced and not plain:
                    plain = strip_lrc_timestamps(synced)
                return LyricsResult(
                    synced_lrc=synced,
                    plain_lyrics=plain,
                    source="LRCLIB",
                    is_instrumental=bool(best.get("instrumental", False)),
                )
    except Exception:
        pass

    return LyricsResult()


_GENERIC_CATALOG_GENRES = {
    "",
    "music",
    "música",
    "musica",
    "outros",
    "other",
    "unknown",
    "pop",
    "brazilian",
    "brasileira",
    "música brasileira",
    "musica brasileira",
    "latin",
    "latina",
    "world",
    "international",
    "singer/songwriter",
    "adult contemporary",
    "alternativo",
    "alternative",
}

_VERSION_PAREN_PATTERN = re.compile(
    r"\s*[\(\[]\s*(?:ao\s+vivo|live|ac[uú]stico|acoustic|unplugged|remix|remaster(?:ed)?(?:\s+\d{4})?|vers[aã]o\s+[^)\]]+|reedit)\s*[\)\]]",
    flags=re.IGNORECASE,
)


def _strip_version_markers_for_lookup(title: str) -> str:
    return re.sub(_VERSION_PAREN_PATTERN, "", title or "").strip()


def _pick_best_musicbrainz_genre(tags_list: list[dict[str, Any]] | None) -> str:
    if not isinstance(tags_list, list):
        return ""
    priority_tags = (
        "mpb", "bossa nova", "samba", "pagode", "sertanejo", "forró", "forro",
        "axé", "axe", "choro", "indie rock", "post-punk", "alternative rock",
        "progressive rock", "metal", "heavy metal", "jazz", "blues", "soul",
        "r&b", "hip hop", "hip-hop", "rap", "reggae", "electronic", "classical",
        "rock", "folk", "country", "gospel", "funk",
    )
    sorted_tags = sorted(
        [t for t in tags_list if isinstance(t, dict) and t.get("name")],
        key=lambda t: int(t.get("count") or 0),
        reverse=True,
    )
    for t in sorted_tags:
        name_low = str(t["name"]).strip().lower()
        for pt in priority_tags:
            if pt == name_low or pt in name_low:
                return str(t["name"]).strip().title() if name_low != "mpb" else "MPB"
    return ""


def _norm_compare(text: str) -> str:
    import unicodedata

    nfkd = unicodedata.normalize("NFKD", (text or "").lower().strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def _score_catalog_candidate(
    cand_artist: str,
    cand_title: str,
    cand_album: str,
    target_artist: str,
    target_title: str,
    target_album: str = "",
) -> int:
    """Pontua resultados de busca priorizando o álbum oficial de estúdio correto."""
    score = 0
    ca = _norm_compare(cand_artist)
    ct = _norm_compare(cand_title)
    calb = _norm_compare(cand_album)
    ta = _norm_compare(target_artist)
    tt = _norm_compare(target_title)
    talb = _norm_compare(target_album)

    if ta and ta != "artista desconhecido":
        if ca == ta:
            score += 60
        elif ta in ca or ca in ta:
            score += 35
        else:
            score -= 40

    if tt:
        if ct == tt:
            score += 50
        elif tt in ct or ct in tt:
            score += 25

    if talb and talb not in ("singles", "single", "album", "álbum"):
        if calb == talb:
            score += 75
        elif talb in calb or calb in talb:
            score += 55
        elif calb:
            score -= 35

    # Penaliza coletâneas genéricas ("Hits", "Grandes Sucessos", "Karaoke", "Tribute") para priorizar o álbum original de estúdio
    if any(bad in calb for bad in ("karaoke", "tribute", "8-bit", "lullaby", "ringtone", "workout", "now that's what i call")):
        score -= 80
    if any(
        comp in calb
        for comp in (
            "greatest hits",
            "best of",
            "compilation",
            "anthology",
            "grandes sucessos",
            "os grandes sucessos",
            "seleção essencial",
            "selecao essencial",
            "o melhor de",
            "coletânea",
            "coletanea",
            "20 super sucessos",
            "millennium",
            "série sem limite",
            "serie sem limite",
            "bis",
            "focus",
        )
    ):
        score -= 22
    if any(live in ct for live in ("live at", "ao vivo", "karaoke", "instrumental")) and "live" not in tt and "ao vivo" not in tt:
        score -= 25

    return score


def fetch_official_catalog_metadata(
    artist: str,
    title: str,
    fetch_high_res_cover: bool = True,
    timeout: int = 7,
    album_hint: str = "",
) -> OfficialCatalogMatch | None:
    """
    Pesquisa a faixa + nome da banda nos catálogos oficiais (Deezer API + iTunes Search API + MusicBrainz)
    para coletar:
    - Capa Oficial do Álbum de Estúdio em 1000x1000 (1:1) (`artwork_bytes`), substituindo a capa do vídeo do YouTube;
    - Nome exato do Álbum oficial (ex: 'Humbug'), Artista, Ano de Lançamento, Gênero real (ex: 'Alternative' / 'Indie Rock'),
      ISRC, Gravadora, BPM e Compositores (ex: 'Alex Turner, Arctic Monkeys').
    """
    cleaned = smart_clean_title(title, artist)
    base_artist = re.sub(r"\s+feat\..*$", "", cleaned.artist, flags=re.IGNORECASE).strip()
    base_title = cleaned.title.strip()
    lookup_title = _strip_version_markers_for_lookup(base_title) or base_title

    if not base_title:
        return None

    query_term = f"{base_artist} {base_title}".strip() if (base_artist and base_artist != "Artista Desconhecido") else base_title
    fallback_query_term = f"{base_artist} {lookup_title}".strip() if (base_artist and base_artist != "Artista Desconhecido") else lookup_title
    if not query_term:
        return None

    match = OfficialCatalogMatch()
    api_contributors: list[str] = []

    clean_album_hint = clean_album_name(album_hint) if album_hint else ""
    if clean_album_hint.lower() in ("singles", "single", "album", "álbum"):
        clean_album_hint = ""

    # 1. Consulta Deezer Public Catalog API (Altíssima confiabilidade de CDN para capa 1000x1000 do álbum + ISRC + Gravadora)
    try:
        dz_list = None
        if clean_album_hint and base_artist and base_artist != "Artista Desconhecido":
            dz_q_alb = f'artist:"{base_artist}" album:"{clean_album_hint}" track:"{base_title}"'
            dz_data_alb = _http_get_json(f"https://api.deezer.com/search?{urllib.parse.urlencode({'q': dz_q_alb, 'limit': 8})}", timeout=timeout)
            dz_list = dz_data_alb.get("data") if isinstance(dz_data_alb, dict) else None

        if not dz_list:
            dz_q = f'artist:"{base_artist}" track:"{base_title}"' if (base_artist and base_artist != "Artista Desconhecido") else query_term
            dz_url = f"https://api.deezer.com/search?{urllib.parse.urlencode({'q': dz_q, 'limit': 8})}"
            dz_data = _http_get_json(dz_url, timeout=timeout)
            dz_list = dz_data.get("data") if isinstance(dz_data, dict) else None

        # Se a busca estrita por aspas não achar, tenta sem marcador (Ao Vivo) e depois busca livre
        if not dz_list and lookup_title != base_title and base_artist and base_artist != "Artista Desconhecido":
            dz_q2 = f'artist:"{base_artist}" track:"{lookup_title}"'
            dz_data = _http_get_json(f"https://api.deezer.com/search?{urllib.parse.urlencode({'q': dz_q2, 'limit': 8})}", timeout=timeout)
            dz_list = dz_data.get("data") if isinstance(dz_data, dict) else None
        if not dz_list:
            dz_url_free = f"https://api.deezer.com/search?{urllib.parse.urlencode({'q': fallback_query_term, 'limit': 8})}"
            dz_data = _http_get_json(dz_url_free, timeout=timeout)
            dz_list = dz_data.get("data") if isinstance(dz_data, dict) else None

        if isinstance(dz_list, list) and dz_list:
            best_dz = max(
                dz_list,
                key=lambda item: _score_catalog_candidate(
                    str((item.get("artist") or {}).get("name") or ""),
                    str(item.get("title") or ""),
                    str((item.get("album") or {}).get("title") or ""),
                    base_artist,
                    base_title,
                    target_album=clean_album_hint,
                ),
            )
            dz_artist = str((best_dz.get("artist") or {}).get("name") or cleaned.artist)
            dz_album_obj = best_dz.get("album") or {}
            dz_album_title = clean_album_name(str(dz_album_obj.get("title") or ""))
            dz_track_id = best_dz.get("id")
            dz_album_id = dz_album_obj.get("id")

            match.title = str(best_dz.get("title_short") or best_dz.get("title") or base_title)
            match.artist = dz_artist
            match.album_artist = dz_artist
            if dz_album_title:
                match.album = dz_album_title
            match.explicit = bool(best_dz.get("explicit_lyrics", False))

            cover_xl = str(dz_album_obj.get("cover_xl") or dz_album_obj.get("cover_big") or "")
            if cover_xl:
                match.artwork_1000_url = cover_xl
                if fetch_high_res_cover:
                    match.artwork_bytes = _http_get_bytes(cover_xl, timeout=timeout)

            # Detalhes completos da faixa no Deezer (/track/{id} -> ISRC, release_date, track_position, BPM, contributors)
            if dz_track_id:
                try:
                    tr_detail = _http_get_json(f"https://api.deezer.com/track/{dz_track_id}", timeout=timeout)
                    if isinstance(tr_detail, dict):
                        match.isrc = str(tr_detail.get("isrc") or match.isrc)
                        if len(match.isrc) >= 2 and match.isrc[:2].isalpha():
                            match.country = match.isrc[:2].upper()
                        rel_d = str(tr_detail.get("release_date") or "")
                        if len(rel_d) >= 4 and rel_d[:4].isdigit():
                            match.release_date = rel_d[:10]
                            match.original_year = rel_d[:4]
                        match.track_number = int(tr_detail.get("track_position") or match.track_number or 1)
                        match.disc_number = int(tr_detail.get("disk_number") or 1)
                        bpm_val = float(tr_detail.get("bpm") or 0)
                        if bpm_val >= 40:
                            match.bpm = int(round(bpm_val))
                        for contrib in tr_detail.get("contributors") or []:
                            if isinstance(contrib, dict) and contrib.get("name"):
                                api_contributors.append(str(contrib["name"]))
                except Exception:
                    pass

            # Detalhes do álbum no Deezer (/album/{id} -> Gênero Oficial, Gravadora/Label, Total de Faixas)
            if dz_album_id:
                try:
                    alb_detail = _http_get_json(f"https://api.deezer.com/album/{dz_album_id}", timeout=timeout)
                    if isinstance(alb_detail, dict):
                        match.track_total = int(alb_detail.get("nb_tracks") or match.track_total or 1)
                        match.record_label = str(alb_detail.get("label") or match.record_label)
                        if not match.release_date and alb_detail.get("release_date"):
                            rd = str(alb_detail.get("release_date"))
                            match.release_date = rd[:10]
                            match.original_year = rd[:4]
                        genres_data = ((alb_detail.get("genres") or {}).get("data")) or []
                        if isinstance(genres_data, list) and genres_data:
                            specific_g = ""
                            first_g = ""
                            for g_item in genres_data:
                                if not isinstance(g_item, dict):
                                    continue
                                g_name = str(g_item.get("name") or "").strip()
                                if not g_name:
                                    continue
                                if not first_g:
                                    first_g = g_name
                                if g_name.lower() not in _GENERIC_CATALOG_GENRES:
                                    specific_g = g_name
                                    break
                            chosen_g = specific_g or first_g
                            if chosen_g:
                                match.genre = chosen_g
                except Exception:
                    pass

            match.source = "Deezer"
    except Exception:
        pass

    # 2. Consulta iTunes Search API (country=BR garante gêneros brasileiros precisos como MPB, Samba, Sertanejo, além de Indie/Rock)
    try:
        itunes_params = urllib.parse.urlencode(
            {"term": query_term, "media": "music", "entity": "song", "country": "BR", "limit": 8}
        )
        itunes_url = f"https://itunes.apple.com/search?{itunes_params}"
        data = _http_get_json(itunes_url, timeout=timeout)
        results = data.get("results") if isinstance(data, dict) else None
        if not results and fallback_query_term != query_term:
            itunes_params_fb = urllib.parse.urlencode(
                {"term": fallback_query_term, "media": "music", "entity": "song", "country": "BR", "limit": 8}
            )
            data = _http_get_json(f"https://itunes.apple.com/search?{itunes_params_fb}", timeout=timeout)
            results = data.get("results") if isinstance(data, dict) else None
        if not results:
            itunes_params_us = urllib.parse.urlencode(
                {"term": fallback_query_term, "media": "music", "entity": "song", "limit": 8}
            )
            data = _http_get_json(f"https://itunes.apple.com/search?{itunes_params_us}", timeout=timeout)
            results = data.get("results") if isinstance(data, dict) else None
        if isinstance(results, list) and results:
            top = max(
                results,
                key=lambda item: _score_catalog_candidate(
                    str(item.get("artistName") or ""),
                    str(item.get("trackName") or ""),
                    str(item.get("collectionName") or ""),
                    base_artist,
                    base_title,
                    target_album=clean_album_hint,
                ),
            )
            it_title = str(top.get("trackName") or base_title)
            it_artist = str(top.get("artistName") or cleaned.artist)
            it_album = clean_album_name(str(top.get("collectionName") or ""))
            it_genre = str(top.get("primaryGenreName") or "").strip()

            if not match.title:
                match.title = it_title
            if not match.artist:
                match.artist = it_artist
            if not match.album_artist:
                match.album_artist = str(top.get("collectionArtistName") or match.artist)
            if (not match.album or match.album == "Singles") and it_album:
                match.album = it_album
            if match.track_number <= 0:
                match.track_number = int(top.get("trackNumber") or 1)
            if match.track_total <= 1:
                match.track_total = int(top.get("trackCount") or 1)
            match.disc_number = int(top.get("discNumber") or match.disc_number or 1)
            match.disc_total = int(top.get("discCount") or match.disc_total or 1)

            rel_date = str(top.get("releaseDate") or "")
            if len(rel_date) >= 10 and not match.release_date:
                match.release_date = rel_date[:10]
                match.original_year = rel_date[:4]

            # Se o gênero do iTunes for mais específico (ex: Deezer='Pop' e iTunes='MPB' ou 'Indie Rock'), prioriza o específico!
            if it_genre and it_genre.lower() not in ("music", "música", "musica", "outros", "other"):
                if not match.genre or match.genre.lower() in _GENERIC_CATALOG_GENRES:
                    match.genre = it_genre

            if not match.country:
                match.country = str(top.get("country") or "")
            if str(top.get("trackExplicitness") or "").lower() == "explicit":
                match.explicit = True

            art_url = str(top.get("artworkUrl100") or "")
            if art_url and not match.artwork_bytes:
                it_1000 = re.sub(r"\d+x\d+bb", "1000x1000bb", art_url)
                if not match.artwork_1000_url:
                    match.artwork_1000_url = it_1000
                if fetch_high_res_cover:
                    match.artwork_bytes = _http_get_bytes(it_1000, timeout=timeout)
                    if not match.artwork_bytes:
                        # Tenta 600x600 caso o servidor mzstatic resete em 1000x1000
                        it_600 = re.sub(r"\d+x\d+bb", "600x600bb", art_url)
                        match.artwork_bytes = _http_get_bytes(it_600, timeout=timeout)

            match.source = f"{match.source}+iTunes".strip("+")
    except Exception:
        pass

    # 3. Consulta MusicBrainz API se faltar ISRC, Ano Original ou se o gênero ainda estiver genérico
    if not match.isrc or not match.original_year or not match.genre or match.genre.lower() in _GENERIC_CATALOG_GENRES:
        try:
            mb_query = f'recording:"{lookup_title}"'
            if base_artist and base_artist != "Artista Desconhecido":
                mb_query += f' AND artist:"{base_artist}"'
            mb_params = urllib.parse.urlencode({"query": mb_query, "fmt": "json", "limit": 3})
            mb_url = f"https://musicbrainz.org/ws/2/recording/?{mb_params}"
            mb_data = _http_get_json(mb_url, timeout=4)
            recordings = mb_data.get("recordings") if isinstance(mb_data, dict) else None
            if isinstance(recordings, list) and recordings:
                rec = recordings[0]
                match.musicbrainz_track_id = str(rec.get("id") or "")
                isrcs = rec.get("isrcs") or []
                if not match.isrc and isinstance(isrcs, list) and isrcs:
                    match.isrc = str(isrcs[0] or "")
                    if len(match.isrc) >= 2 and match.isrc[:2].isalpha():
                        match.country = match.isrc[:2].upper()
                if not match.original_year and rec.get("first-release-date"):
                    match.original_year = str(rec["first-release-date"])[:4]
                    if not match.release_date:
                        match.release_date = str(rec["first-release-date"])
                if not match.genre or match.genre.lower() in _GENERIC_CATALOG_GENRES:
                    mb_genre = _pick_best_musicbrainz_genre(rec.get("tags"))
                    if mb_genre:
                        match.genre = mb_genre
                match.source = f"{match.source}+MusicBrainz".strip("+")
        except Exception:
            pass

    if not match.source:
        return None

    # 4. Resolve Compositores (ex: 'Alex Turner, Arctic Monkeys')
    match.composer = resolve_composer_for_artist(
        artist=match.artist or base_artist,
        album_artist=match.album_artist or base_artist,
        api_contributors=api_contributors,
    )
    return match


def fetch_artist_photo_bytes(artist_name: str, timeout: int = 6) -> bytes | None:
    """
    Busca foto oficial do artista na API pública da Deezer (picture_big / picture_medium)
    e retorna os bytes JPEG para cache local. Retorna None silenciosamente se offline.
    """
    clean = (artist_name or "").strip()
    if not clean or clean.lower() in ("desconhecido", "vários artistas", "various artists"):
        return None
    try:
        q = urllib.parse.urlencode({"q": clean, "limit": 3})
        url = f"https://api.deezer.com/search/artist?{q}"
        data = _http_get_json(url, timeout=timeout)
        results = data.get("data") if isinstance(data, dict) else None
        if not isinstance(results, list) or not results:
            return None

        norm_target = re.sub(r"\W+", "", clean.lower())
        best = results[0]
        for cand in results:
            cand_name = re.sub(r"\W+", "", str(cand.get("name") or "").lower())
            if cand_name == norm_target:
                best = cand
                break

        pic_url = str(best.get("picture_big") or best.get("picture_medium") or best.get("picture") or "")
        if not pic_url or not pic_url.startswith("https://"):
            return None
        return _http_get_bytes(pic_url, timeout=timeout)
    except Exception:
        return None
