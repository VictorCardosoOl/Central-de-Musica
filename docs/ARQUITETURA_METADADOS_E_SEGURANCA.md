# Arquitetura de Metadados, Agrupamento em Players e Segurança de Mídia

Este documento detalha como o **Central de Música & Vídeo** estrutura, grava e valida metadados em arquivos de mídia (`.mp3`, `.m4a`/`.mp4` e `.flac`), como os principais players e servidores de mídia locais (**Apple Music, Spotify Local Files, Plex, Jellyfin e Poweramp**) interpretam cada campo, e como a camada de segurança protege contra vulnerabilidades críticas.

---

## 1. Mapeamento Multi-Padrão de Metadados (ID3v2.4 vs. MP4 Atoms vs. Vorbis Comments)

Diferentes containers de áudio e vídeo utilizam especificações distintas para armazenar metadados. O módulo [`metadata_engine.py`](file:///c:/Users/victo/OneDrive/Documentos/GitHub/Central-de-Musica/metadata_engine.py) traduz um único modelo canônico (`MediaMetadata`) para os três padrões da indústria:

### 1.1 Identificação e Agrupamento

| Campo Canônico | ID3v2.4 (`.mp3`) | MP4 / iTunes Atoms (`.m4a`, `.mp4`) | Vorbis Comments (`.flac`, `.ogg`) | Como os Players Interpretam |
| :--- | :--- | :--- | :--- | :--- |
| **Título da Faixa** | `TIT2` | `©nam` | `TITLE` | Nome principal exibido na lista de reprodução. |
| **Artista da Faixa** | `TPE1` | `©ART` | `ARTIST` | Artista(s) da faixa individual (inclui *feats* e participações). |
| **Artista do Álbum** | `TPE2` | `aART` | `ALBUMARTIST` | **Tag mais importante de agrupamento.** Evita que um álbum com participações (*feat.*) seja quebrado em dezenas de álbuns separados no Plex, Jellyfin, Apple Music e Poweramp. |
| **Álbum** | `TALB` | `©alb` | `ALBUM` | Nome do álbum ou EP. |
| **Número da Faixa / Total** | `TRCK` (`01/12`) | `trkn` (`(1, 12)`) | `TRACKNUMBER` + `TRACKTOTAL` | Define a ordem exata das músicas dentro do disco. |
| **Número do Disco / Total** | `TPOS` (`1/2`) | `disk` (`(1, 2)`) | `DISCNUMBER` + `DISCTOTAL` | Permite agrupar álbuns duplos/triplos sob uma única capa, separando "Disco 1" e "Disco 2" na interface. |
| **Flag de Coletânea** | `TCMP` (`1` ou `0`) | `cpil` (`True`/`False`) | `COMPILATION` (`1` ou `0`) | Indica ao Apple Music, iTunes, Plex e Poweramp que o álbum pertence a "Vários Artistas" (*Compilations*), agrupando trilhas sonoras mesmo quando `TPE1` muda a cada faixa. |
| **Tags de Ordenação (Sort)** | `TSOT`, `TSOP`, `TSOA`, `TSOC` | `sonm`, `soar`, `soaa`, `soal` | `TITLESORT`, `ARTISTSORT`, `ALBUMARTISTSORT`, `ALBUMSORT` | Faz com que *"The Beatles"* seja ordenado na letra **B** (`Beatles, The`) e *"O Rappa"* na letra **R** (`Rappa, O`), mantendo o nome original na tela. |

---

### 1.2 Ficha Técnica e Identificadores Globais

| Campo Canônico | ID3v2.4 (`.mp3`) | MP4 / iTunes Atoms (`.m4a`, `.mp4`) | Vorbis Comments (`.flac`) | Papel nos Apps de Streaming Local |
| :--- | :--- | :--- | :--- | :--- |
| **Compositores** | `TCOM` | `©wrt` | `COMPOSER` | Exibido nos créditos da faixa (Apple Music Classical, Plexamp, Roon). |
| **Autores / Letristas** | `TEXT` | `----:com.apple.iTunes:LYRICIST` | `LYRICIST` | Créditos de autoria da letra. |
| **Produtores** | `TIPL` (`producer`) | `----:com.apple.iTunes:PRODUCER` | `PRODUCER` | Lista de pessoas envolvidas (*Involved People List* no ID3v2.4). |
| **Gravadora (Label)** | `TPUB` | `----:com.apple.iTunes:LABEL` | `LABEL` | Permite filtrar catálogos por selo fonográfico no Jellyfin, Plex e Foobar2000. |
| **Data de Lançamento** | `TDRC` (`YYYY-MM-DD`) | `©day` | `DATE` | Data da edição ou lançamento específico. |
| **Ano Original** | `TDOR` (`YYYY`) | `----:com.apple.iTunes:ORIGINALYEAR` | `ORIGINALYEAR` | Essencial para **Remasters**: um álbum de 1973 remasterizado em 2023 usa `TDOR=1973` e `TDRC=2023`, aparecendo na cronologia correta dos anos 70 no Plex/Jellyfin. |
| **Gênero** | `TCON` | `©gen` | `GENRE` | Alimenta rádios automáticas e filtros por estilo musical. |
| **ISRC** | `TSRC` | `----:com.apple.iTunes:ISRC` | `ISRC` | Código internacional único da gravação fonográfica (12 caracteres). Usado pelo Spotify Local Files e MusicBrainz Picard para *matching* exato. |
| **MusicBrainz Track ID** | `UFID` + `TXXX:MusicBrainz Release Track Id` | `----:com.apple.iTunes:MusicBrainz Track Id` | `MUSICBRAINZ_TRACKID` | Chave primária usada pelo **Plex** e **Jellyfin** para baixar biografias, imagens de fundo e letras sem ambiguidade de nomes. |
| **Flag Explicit** | `TXXX:ITUNESADVISORY` (`1`/`0`) | `rtng` (`1` = Explicit, `0` = Clean) | `ITUNESADVISORY` | Renderiza o selo `[E]` ao lado do título no Apple Music, Poweramp e players compatíveis. |

---

### 1.3 Recursos Ricos e Técnicos

1. **Capa Embutida com Recorte Quadrado (1:1)**:
   - Miniaturas do YouTube possuem proporção `16:9` (ex.: `1280x720`), o que gera barras pretas ou distorções em players musicais.
   - A função `process_and_crop_cover_art` em [`security.py`](file:///c:/Users/victo/OneDrive/Documentos/GitHub/Central-de-Musica/security.py) realiza um *center-crop* matemático `1:1` (`800x800 px`, JPEG otimizado RGB) e a grava como `APIC` (`type=3`, *Front Cover*) em ID3v2.4, `covr` em MP4 e `METADATA_BLOCK_PICTURE` em FLAC.
2. **Letras Estáticas e Sincronizadas (`.lrc` / Timestamps)**:
   - **Estáticas**: Gravadas em `USLT` (ID3v2.4), `©lyr` (MP4) e `LYRICS` (Vorbis).
   - **Sincronizadas (Karaokê/Time-synced)**: Convertidas do formato `[mm:ss.xx] Verso` para milissegundos no frame binário `SYLT` do ID3v2.4 **e** salvas em um arquivo `.lrc` de mesmo nome ao lado do arquivo de áudio (padrão lido automaticamente por **Plexamp**, **Jellyfin** e **Poweramp**).
3. **Capítulos Embutidos (`CHAP` + `CTOC`)**:
   - Quando um vídeo ou álbum possui marcações de tempo na descrição do YouTube, o motor converte cada intervalo em frames `CHAP` (*Chapter*) indexados por uma tabela de conteúdo `CTOC` (*Table of Contents*) no ID3v2.4.
4. **Normalização de Volume (ReplayGain / LUFS)**:
   - Grava as tags `REPLAYGAIN_TRACK_GAIN`, `REPLAYGAIN_TRACK_PEAK`, `REPLAYGAIN_ALBUM_GAIN` e `REPLAYGAIN_ALBUM_PEAK` (referência `-14.0 LUFS`), permitindo que Spotify, Poweramp e Plexamp igualem o volume entre faixas sem *clipping*.

---

## 2. Como os Players Interpretam a Estrutura de Pastas

O aplicativo organiza automaticamente os arquivos na estrutura hierárquica padronizada:

```text
<Biblioteca Raiz>/
└── Artista do Álbum/
    └── (Ano) Álbum/
        ├── 01 - Faixa.mp3
        ├── 01 - Faixa.lrc
        └── 02 - Outra Faixa.mp3
```

### Comportamento por Player / Servidor:
- **Plex & Jellyfin**: Exigem estritamente a hierarquia `Artista / Álbum / Faixa`. Quando todas as faixas de um álbum residem na mesma pasta `Artista do Álbum/(Ano) Álbum/` e compartilham os mesmos valores de `TPE2` (`Album Artist`) e `TALB` (`Album`), o scanner agrupa o álbum instantaneamente sem criar duplicatas.
- **Apple Music & iTunes**: Priorizam as tags internas (`TPE2`/`aART`, `TALB`/`©alb`, `TPOS`/`disk` e `TCMP`/`cpil`). A presença do `Album Artist` preenchido e da flag `TCMP=1` em coletâneas impede a fragmentação da biblioteca.
- **Spotify (Arquivos Locais)**: Lê `TIT2`, `TPE1`, `TALB` e `APIC` (capa 1:1) diretamente dos arquivos da pasta monitorada e faz *matching* com o catálogo em nuvem caso o `ISRC` (`TSRC`) esteja presente.
- **Poweramp (Android)**: Combina leitura de tags ID3v2.4 (`SYLT`, `APIC`, `REPLAYGAIN_*`) com detecção automática do arquivo `.lrc` de mesmo nome na mesma pasta.

---

## 3. Cenários Críticos de Segurança Implementados e Testados

Todos os cenários abaixo estão implementados em [`security.py`](file:///c:/Users/victo/OneDrive/Documentos/GitHub/Central-de-Musica/security.py) e cobertos por testes automatizados em [`tests/test_security_and_metadata.py`](file:///c:/Users/victo/OneDrive/Documentos/GitHub/Central-de-Musica/tests/test_security_and_metadata.py):

1. **Sanitização contra Path Traversal e Nomes Reservados**:
   - Títulos vindos de vídeos externos podem conter `../../Windows/System32`, bytes nulos (`\x00`), caracteres proibidos (`<>:"/\|?*`) ou nomes de dispositivos reservados do kernel Windows (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
   - `sanitize_filename_component` limpa cada segmento individualmente, e `build_safe_media_path` valida o caminho final com `candidate.resolve().is_relative_to(root)`, lançando `SecurityError` caso qualquer caminho tente escapar do diretório raiz.
2. **Prevenção de Command Injection / Argument Injection**:
   - O aplicativo **não** invoca `yt-dlp` ou `ffmpeg` via `os.system` ou `subprocess.Popen(..., shell=True)` com interpolação de strings da URL ou título. Toda a extração ocorre pela API Python nativa `yt_dlp.YoutubeDL(ydl_opts)` e `mutagen`.
   - Adicionalmente, `analyze_and_validate_url` bloqueia qualquer entrada iniciada por `-` (prevenindo *Option/Flag Injection* como `--exec=...`) e caracteres de controle ASCII (`< 32`).
3. **Validação Estrita de URLs e Prevenção de SSRF**:
   - Apenas esquemas `http://` e `https://` são aceitos (bloqueando `file://`, `javascript:`, `data:`, `ftp://`).
   - O *hostname* é validado contra uma *whitelist* estrita (`youtube.com`, `www.youtube.com`, `music.youtube.com`, `m.youtube.com`, `youtu.be`), e endereços IP literais (como `127.0.0.1`, `192.168.x.x`, `169.254.169.254`) são rejeitados via `ipaddress.ip_address`.
4. **Proteção contra Capas e Metadados Malformados (Decompression Bomb)**:
   - `Image.MAX_IMAGE_PIXELS` é limitado a `25.000.000` pixels e o payload máximo a `15 MB`.
   - A imagem passa por `img.verify()`, é recodificada do zero em uma nova superfície `RGB` (removendo payloads EXIF/ICC maliciosos) e recortada em `1:1`.
5. **Controle de Rate Limiting e Tratamento de DRM / Restrições**:
   - `RateLimiter` aplica espaçamento mínimo entre requisições de fila e *Exponential Backoff* automático em respostas `HTTP 429 (Too Many Requests)`.
   - `classify_extraction_error` identifica fluxos protegidos por **DRM (Widevine/PlayReady)**, vídeos privados, exclusivos para membros, restrição de idade ou bloqueio regional, informando o motivo na fila sem travar os demais itens.
