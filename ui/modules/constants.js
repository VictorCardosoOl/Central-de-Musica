/* Central Studio — Constantes Globais, Switches DSP, Qualidades & Ícones SVG */

const DSP_SWITCH_DEFS = [
  ["auto_tag", "Buscar ficha oficial (Deezer / iTunes / MusicBrainz)", false],
  ["auto_cover", "Embutir capa oficial 1:1 (1000×1000 px)", false],
  ["auto_lyrics", "Buscar letra sincronizada (.LRC / SYLT)", false],
  ["save_lrc_file", "Salvar arquivo .lrc externo junto com o áudio", false],
  ["normalize_lufs", "Normalizar sonoridade EBU R128 (-14.0 LUFS)", false],
  ["trim_silence", "Remover silêncio digital nas pontas (-50 dB)", true],
  ["true_peak_guard", "Limitador True-Peak (-1.0 dBTP anti-clipping)", true],
  ["declip_restore", "Restaurar picos saturados (De-Clipper DSP)", true],
  ["detect_bpm_key", "Detectar BPM e Tom / Camelot automaticamente", true],
  ["verify_true_lossless", "Auditar corte espectral 20 kHz (Anti-Fake FLAC)", true],
  ["sponsorblock", "Pular introduções e conversas (SponsorBlock)", false],
  ["split_chapters", "Dividir vídeos longos por capítulos", true],
];

const QUALITY_OPTIONS = {
  musica: [
    "MP3 320 kbps — Máxima Compatibilidade",
    "FLAC Lossless (16-bit / 44.1 kHz)",
    "M4A / AAC 256 kbps (Apple Hi-Res)",
    "OPUS 160 kbps (Transparente)",
  ],
  video: [
    "MP4 1080p Full HD (H.264 + AAC)",
    "MP4 4K Ultra HD (H.264 / VP9)",
    "MP4 720p HD Compacto",
  ],
};

const ICONS = {
  play: `<svg viewBox="0 0 24 24" aria-hidden="true"><polygon points="5 3 19 12 5 21 5 3" fill="currentColor" stroke="none"/></svg>`,
  pause: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="4" width="4" height="16" fill="currentColor" stroke="none"/><rect x="14" y="4" width="4" height="16" fill="currentColor" stroke="none"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  music: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`,
  tag: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>`,
  edit: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`,
  retry: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>`,
  check: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
  close: `<svg viewBox="0 0 24 24" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
  alert: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  sparkle: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>`,
};

window.DSP_SWITCH_DEFS = DSP_SWITCH_DEFS;
window.QUALITY_OPTIONS = QUALITY_OPTIONS;
window.ICONS = ICONS;
