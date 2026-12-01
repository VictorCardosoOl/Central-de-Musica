# Changelog

Todas as mudanças notáveis deste projeto serão documentadas neste arquivo seguindo [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [Semantic Versioning](https://semver.org/).

## [7.0.0] - 2026-12-01

### Adicionado
- Arquitetura desktop desacoplada com PyWebView, servidor HTTP local (`127.0.0.1:0`, HTTP 206/416, token de sessão e CSP restrita) e streaming WebAudio com espectrograma/BPM/Tom Camelot.
- Fluxo de curadoria completo em `Músicas\CentralDeMusica`, detecção de arquivos inseridos externamente, autocompletar catálogo oficial (Deezer, iTunes BR e MusicBrainz) e busca de letras sincronizadas `.LRC` (LRCLIB).
- Análise de duplicatas exatas versus regravações e parcerias em `audio_processor.py` sem exclusão automática destrutiva e com cache de SHA-256.
- Design Mobile-First (`320px`–`1441px+`), navegação móvel, acessibilidade WCAG 2.1/2.2 (`ui/a11y.js`) e modularização frontend em `ui/modules/`.
- Blindagem desktop Windows (`SingleInstanceGuard` via `CreateMutexW`, crash hook global com `MessageBoxW`, `--noupx` + `VSVersionInfo`, migrações SQLite com backup automático `PRAGMA user_version`, pacote de diagnóstico `.zip` mascarado, verificador de updates GitHub Releases e instalador Inno Setup).
- Governança (`pyproject.toml`, `.editorconfig`), pipeline CI (`.github/workflows/ci.yml`) e suítes unitárias dedicadas por módulo.
