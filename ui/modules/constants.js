/* Central Studio — Constantes, Ícones SVG e Atalhos Globais */

const ICONS = {
  retry: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>`,
  play: `<svg viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4" fill="currentColor" stroke="none"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  edit: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`,
  check: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
  alert: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`,
  close: `<svg viewBox="0 0 24 24" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
  music: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`,
  tag: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>`,
};

const QUALITY_OPTIONS = {
  musica: [
    "MP3 320 kbps (Alta Fidelidade)",
    "MP3 192 kbps (Equilibrado)",
    "FLAC Lossless (Qualidade Estúdio)",
    "M4A / AAC 256 kbps (Padrão Apple)",
    "OPUS 160 kbps (Alta Eficiência)",
  ],
  video: [
    "MP4 Melhor Resolução (4K / 1080p)",
    "MP4 Full HD (1080p)",
    "MP4 HD (720p)",
    "MP4 Compacto (480p)",
  ],
};

const DSP_SWITCH_DEFS = [
  ["auto_watch_external_files", "Detectar e aplicar tags em CDs e arquivos colados na biblioteca", false],
  ["auto_clean_title", "Limpar títulos poluídos ('Official Video', '4K', feat.)", false],
  ["auto_lyrics_lrclib", "Baixar letras sincronizadas (.LRC) automaticamente via LRCLIB", false],
  ["auto_catalog_tags", "Completar ficha e capa 1000x1000 oficial (Deezer / iTunes / MusicBrainz)", false],
  ["measure_lufs", "Medir volume real EBU R128 (ReplayGain / LUFS) via FFmpeg", true],
  ["detect_bpm_key", "Estimar ritmo (BPM) e Tom Harmônico (Camelot Wheel)", true],
  ["trim_silence", "Cortar silêncio inicial/final + entrada suave (Fade-In)", true],
  ["active_loudnorm", "Aplicar normalização física -14 LUFS direto no áudio", true],
  ["write_plex_assets", "Gerar cover.jpg, folder.jpg e album.nfo (Plex / Jellyfin / Kodi)", true],
  ["split_chapters", "Dividir álbuns ou shows longos com capítulos em faixas separadas", true],
  ["generate_cue", "Gerar arquivo .CUE (Gapless) quando não dividir capítulos", true],
  ["sponsorblock", "Pular intros e conversas não-musicais (SponsorBlock)", true],
  ["skip_history_duplicates", "Desmarcar faixas que já existem no histórico SQLite", false],
  ["export_m3u8", "Exportar playlist .M3U8 ao concluir listas ou álbuns", false],
  ["download_subtitles", "Baixar legendas .SRT no modo Vídeo (MP4)", false],
];

const COMMANDS = [
  { group: "Navegação", label: "Ir para Início & Fila", shortcut: "Alt+1", run: () => App.switchView("home") },
  { group: "Navegação", label: "Abrir Biblioteca Musical", shortcut: "Alt+2", run: () => App.switchView("library") },
  { group: "Navegação", label: "Abrir Curadoria (Novos, Versões & Álbuns)", shortcut: "Alt+3", run: () => App.switchView("manager") },
  { group: "Navegação", label: "Abrir Ajustes & DSP", shortcut: "Alt+4", run: () => App.switchView("settings") },
  { group: "Navegação", label: "Voltar na Navegação", shortcut: "Alt+←", run: () => App.navigateHistory(-1) },
  { group: "Navegação", label: "Recolher / Expandir Barra Lateral", shortcut: "Ctrl+B", run: () => App.toggleMobileNav() },
  { group: "Ações Rápidas", label: "Montar Álbum Personalizado / Unificar Músicas do Artista", shortcut: "Álbum", run: () => { App.switchView("manager"); App.switchManagerTab("builder"); } },
  { group: "Ações Rápidas", label: "Escanear Novos & Soltos na Pasta CentralDeMusica", shortcut: "Scan", run: () => { App.switchView("manager"); App.switchManagerTab("inbox"); App.scanStagingInbox(true); } },
  { group: "Ações Rápidas", label: "Colar Link da Área de Transferência e Analisar", shortcut: "Ctrl+V", run: () => App.pasteToOmnibox() },
  { group: "Ações Rápidas", label: "Importar e Organizar Pasta de CD do PC", shortcut: "CD", run: () => App.pickCdFolder() },
  { group: "Ações Rápidas", label: "Analisar Duplicatas, Regravações & Parcerias", shortcut: "Versões", run: () => App.openDeduplicatorModal() },
  { group: "Aparência & Sistema", label: "Alternar Tema Visual (Claro / Escuro / Editorial)", shortcut: "Tema", run: () => App.cycleTheme() },
  { group: "Aparência & Sistema", label: "Verificar Saúde do Sistema (FFmpeg / Banco / Rede)", shortcut: "Diag", run: () => App.openSystemDiagnostics() },
  { group: "Aparência & Sistema", label: "Verificar Integridade Criptográfica SHA-256", shortcut: "SHA256", run: () => App.verifyIntegrity() },
  { group: "Aparência & Sistema", label: "Verificar Atualizações no GitHub", shortcut: "Update", run: () => App.checkForUpdates() },
];
