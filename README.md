# 🎵 Central Studio Pro — Música, Vídeo & Curadoria Inteligente

Aplicação desktop nativa para Windows (**WebView2 High-DPI + Python Backend + FFmpeg DSP**) projetada para download, masterização acústica, enriquecimento automático de metadados oficiais de estúdio e gestão inteligente de coleções musicais compatíveis com **iPhone (iOS Music)**, **iTunes / Apple Music**, **Plex**, **Jellyfin** e **Poweramp**.

---

## ✨ Principais Recursos

### 1. Enriquecimento Oficial de Estúdio (Deezer + iTunes + MusicBrainz + LRCLIB)
- **Capa Oficial do Álbum em `1000x1000` (1:1):** Pesquisa automaticamente `Faixa + Banda` nos catálogos oficiais de estúdio (Deezer API + iTunes Search API) e grava a **capa real do álbum** (ex: *Humbug* do *Arctic Monkeys*) em vez da miniatura do videoclipe do YouTube.
- **Compatibilidade Total com iPhone (iOS Music) e iTunes:**
  - **Álbum Oficial & Prevenção de Colisão de Capas:** Preenche o álbum oficial da faixa e, para singles avulsos sem álbum, grava `"{Título} - Single"` com frame `APIC (desc="")`, impedindo que o iOS misture capas de músicas diferentes.
  - **Letras Sincronizadas (`.LRC` / `SYLT`) + Letras Estáticas Bilíngues (`USLT` / `©lyr`):** Nunca grava a descrição do vídeo do YouTube no campo de letras. Busca a letra oficial via **LRCLIB** e, quando a música é **Internacional**, anexa automaticamente a **Letra Original + Tradução em Português** para leitura direta na tela do iPhone.
  - **Compositores Conectados (`TCOM` / `©wrt`):** Inclui o compositor/frontman individual junto com a banda (ex: `"Alex Turner, Arctic Monkeys"`), permitindo clicar em *Alex Turner* no iPhone/iTunes para tocar um mix unificado entre *Arctic Monkeys*, *The Last Shadow Puppets* e carreira solo.

### 2. Organização Automática de Pastas (`Nacional` vs `Internacional`)
- **Hierarquia Padrão Limpa (Sem subpasta de gênero para não fragmentar bandas):**
  ```text
  Biblioteca/
  ├── Nacional/
  │   └── Legião Urbana/
  │       └── (1989) As Quatro Estações/
  │           ├── 01 - Há Tempos.mp3
  │           ├── 01 - Há Tempos.lrc
  │           └── cover.jpg
  └── Internacional/
      └── Arctic Monkeys/
          └── (2009) Humbug/
              ├── 04 - Cornerstone.mp3
              ├── 04 - Cornerstone.lrc
              └── cover.jpg
  ```
- O **Gênero Musical real** (ex: `Indie Rock`, `Alternative Rock`, `MPB`) é sempre gravado dentro dos metadados do arquivo (`TCON` / `©gen` / `GENRE`).
- **Montador de Álbum Personalizado:** Permite juntar músicas de álbuns separados de um artista, trocar a capa `1:1` de todas de uma só vez e renomear/reordenar as faixas.

### 3. Extração Estrita de Playlists, Barra Multi-URL Expansível e Abas de Fila
- **Isolamento Estrito de Playlists:** Normaliza links de playlist para `https://www.youtube.com/playlist?list=...`, ignora mixes automáticos de rádio (`RD...`) em vídeos únicos e filtra vídeos informativos/notícias fora de contexto.
- **Barra de Input Expansível (`+ Múltiplos Links`):**
  - Ao analisar **1 link**, a fila anterior não iniciada é limpa e substituída (sem somar playlists antigas).
  - Ao clicar em **`+ Múltiplos Links`**, a barra se expande permitindo colar 2, 3, 4 ou mais URLs para baixá-las juntas na mesma operação.
- **Separação Visual na Aba de Download:**
  - **`⏳ Fila para Baixar`**: Exibe apenas os itens pendentes que vão ser baixados.
  - **`✅ Downloads Concluídos`**: Recebe automaticamente os itens já finalizados ou presentes na biblioteca.

---

## 🗂️ Estrutura do Repositório (Monorepo)

```text
Central-de-Musica/
├── apps/
│   ├── desktop/              # Aplicativo Desktop Windows (Python + PyWebView + FFmpeg)
│   │   ├── app.py
│   │   ├── build_exe.py
│   │   ├── installer/        # Script Inno Setup (CentralDeMusica.iss)
│   │   └── central_musica/   # Domínio, SQLite, extração, DSP e enriquecimento
│   └── web/                  # Site Institucional & Servidor Web (Node/TypeScript)
│       ├── landing/          # Landing Page pública (/)
│       ├── core/             # Lógica TS compartilhada e testes
│       ├── assets/images/    # Imagens editoriais da landing/app
│       └── server.ts         # Servidor Express local (dev e preview)
├── packages/
│   └── studio-ui/            # Interface compartilhada SPA/PWA (Desktop WebView2 + /app/)
├── api/                      # Serverless Functions Vercel (/api/rpc)
├── docs/                     # Documentação técnica
├── scripts/                  # Automação de build, ícones e atalhos .bat
├── tests/                    # Suítes automatizadas Python (unittest)
├── public/                   # Output estático gerado por scripts/prepare-vercel.mjs
├── sitemap.xml               # Sitemap SEO oficial
├── seo_schema.jsonld         # Dados estruturados Schema.org (JSON-LD)
├── arvore_diretorios_atual.json
├── arvore_diretorios_sugerida.json
└── roadmap_projeto.txt
```

---

## 🚀 Como Executar

### Opção 1: Atalho Rápido (Sem janela de terminal)
Dê dois cliques em [`scripts/Iniciar_CentralDeMusica.bat`](scripts/Iniciar_CentralDeMusica.bat). Ele abre o executável compilado (se existir em `dist/CentralDeMusica/CentralDeMusica.exe`) ou inicia via `pythonw apps/desktop/app.py` em modo 100% oculto.

### Opção 2: A partir do Código-Fonte (Python 3.11+)
```powershell
pip install -r requirements.txt
python apps/desktop/app.py
```

### Opção 3: Site & Web App Local (Node.js)
```powershell
npm install
npm start
```

### Opção 4: Gerar um Novo Executável Standalone (`.exe`)
Execute [`scripts/Gerar_Novo_Executavel.bat`](scripts/Gerar_Novo_Executavel.bat) ou rode:
```powershell
python apps/desktop/build_exe.py
```

---

## 🧪 Suíte de Testes Automatizados

O projeto conta com suítes de testes dedicadas por módulo dentro da pasta [`tests/`](tests/):
- `tests/test_security_and_metadata.py` — Segurança (SSRF, Path Traversal, Decompression Bomb) e gravação multi-formato (`ID3v2.4`, `MP4/M4A`, `FLAC`, `OPUS`).
- `tests/test_enrichment.py` — Limpeza de títulos, resolução de compositores (`Alex Turner`, etc.), letras bilíngues e catálogo oficial.
- `tests/test_extractor.py` — Isolamento de playlists, filtragem de ruído não-musical e análise multi-URL.
- `tests/test_audio_processor.py` — Estimador DSP de BPM e Tom Musical (Camelot Wheel), Cue Sheet e deduplicador acústico.
- `tests/test_library_db_and_organizer.py` — Hierarquia `Nacional`/`Internacional`, banco SQLite WAL e montador de álbuns personalizados.

Para rodar todos os testes:
```powershell
python -m unittest discover -s tests -v
```
