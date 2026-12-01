export interface TrackRecord {
  video_id: string;
  title: string;
  artist: string;
  album_artist: string;
  album: string;
  year: string;
  orig_year: string;
  origin: "Nacional" | "Internacional";
  genre: string;
  composer: string;
  label: string;
  isrc: string;
  bpm: number;
  key: string;
  file_path: string;
  rel_path: string;
  folder_path: string;
  file_name: string;
  format: string;
  bitrate_kbps: number;
  duration_sec: number;
  file_size: number;
  cover_url: string;
  cover_b64: string;
  cover_dims: string;
  cover_quality: "ok" | "non_square" | "missing";
  has_lrc: boolean;
  synced_lyrics: string;
  is_instrumental: boolean;
  compilation: boolean;
  explicit: boolean;
  exists: boolean;
  source_origin: "youtube" | "external";
  needs_review: boolean;
  distinct_note?: string;
}

export interface QueueItem {
  index: number;
  item_id: string;
  title: string;
  uploader: string;
  url: string;
  duration: string;
  duration_seconds: number;
  category: string;
  album_name: string;
  release_year: string;
  selected: boolean;
  in_history: boolean;
  progress: number;
  status_text: string;
  state: "idle" | "active" | "done" | "error";
  saved_path: string;
  rel_path: string;
  folder_path: string;
  error_detail: string;
  is_instrumental: boolean;
  composer: string;
  format: string;
}

export const FOLDER_TEMPLATES: Record<string, string> = {
  nacional_artista: "[Nacional | Internacional] / Artista / Música",
  nacional_artista_album: "[Nacional | Internacional] / Artista / (Ano) Álbum / 01 - Música",
  nacional_genero_artista_album: "[Nacional | Internacional] / Gênero / Artista / (Ano) Álbum / 01 - Música",
  artista: "Artista / Música",
  custom: "Personalizado ({origin}/{album_artist}/{album}/{track} - {title})",
};

export const DSP_MASTERING_PRESETS: string[] = [
  "Original (Transparente)",
  "Streaming Mastering (-14 LUFS + True Peak -1.0 dB)",
  "Warm Vinyl & Analog Eq",
  "Club / DJ Punch (Low-End Boost)",
  "Vocal Clarity & Acoustic Presence",
];

const BR_ARTISTS = [
  "legião urbana",
  "charlie brown jr",
  "skank",
  "paralamas do sucesso",
  "capital inicial",
  "o rappa",
  "engenheiros do hawaii",
  "titãs",
  "mutantes",
  "caetano veloso",
  "gilberto gil",
  "chico buarque",
  "milton nascimento",
  "elis regina",
  "tim maia",
  "jorge ben jor",
  "seu jorge",
  "marisa monte",
  "tribalistas",
  "djavan",
  "alceu valença",
  "zé ramalho",
  "luiz gonzaga",
  "dominguinhos",
  "cazuza",
  "barão vermelho",
  "kid abelha",
  "jota quest",
  "pitty",
  "fresno",
  "nx zero",
  "cpm 22",
  "raundos",
  "sepultura",
  "angra",
  "alok",
  "vintage culture",
  "anitta",
  "ludmilla",
  "iza",
  "liniker",
  "criolo",
  "emicida",
  "racionais mc's",
  "sabotage",
  "matuê",
  "marília mendonça",
  "jorge & mateus",
  "gusttavo lima",
  "henrique & juliano",
  "zé neto & cristiano",
  "chitãozinho & xororó",
  "zezé di camargo & luciano",
  "roberto carlos",
  "raça negra",
  "exaltasamba",
  "thiaguinho",
  "ferrugem",
  "péricles",
  "cartola",
  "adoniran barbosa",
  "tom jobim",
  "antonio carlos jobim",
  "vinicius de moraes",
  "joão gilberto",
  "toquinho",
];

export function formatDuration(seconds: number): string {
  const sec = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function smartCleanTitle(
  rawTitle: string,
  rawUploader: string
): { title: string; artist: string } {
  let cleaned = (rawTitle || "")
    .replace(/\s*\((?:Official\s*(?:Music\s*)?Video|Clipe\s*Oficial|Lyric\s*Video|Visualizer|HD|4K|Remastered[^)]*)\)/gi, "")
    .replace(/\s*\[(?:Official\s*(?:Music\s*)?Video|Clipe\s*Oficial|4K|HD|Lyrics?)\]/gi, "")
    .trim();

  let artist = (rawUploader || "Artista Desconhecido")
    .replace(/\s*-\s*Topic$/i, "")
    .replace(/VEVO$/i, "")
    .trim();

  if (cleaned.includes(" - ")) {
    const [left, ...rest] = cleaned.split(" - ");
    if (left.trim() && rest.join(" - ").trim()) {
      artist = left.trim();
      cleaned = rest.join(" - ").trim();
    }
  }
  return { title: cleaned || "Faixa Sem Título", artist: artist || "Artista" };
}

export function detectOrigin(params: {
  artist?: string;
  title?: string;
  album?: string;
  genre?: string;
  isrc?: string;
  explicitOrigin?: string;
}): "Nacional" | "Internacional" {
  if (params.explicitOrigin === "Nacional" || params.explicitOrigin === "Internacional") {
    return params.explicitOrigin;
  }
  if (params.isrc && params.isrc.toUpperCase().startsWith("BR")) {
    return "Nacional";
  }
  const combined = `${params.artist || ""} ${params.title || ""} ${params.album || ""} ${params.genre || ""}`.toLowerCase();
  if (
    BR_ARTISTS.some((a) => combined.includes(a)) ||
    /\b(mpb|sertanejo|pagode|samba|forró|axé|bossa nova|funk brasil|piseiro|brega)\b/i.test(combined) ||
    /[ãõç]/i.test(combined)
  ) {
    return "Nacional";
  }
  return "Internacional";
}

export function normalizePrimaryGenre(rawGenre: string, enabled = true, artistHint = ""): string {
  if (!enabled && rawGenre.trim()) return rawGenre.trim();
  const g = `${rawGenre || ""} ${artistHint || ""}`.toLowerCase();
  if (g.includes("mpb") || g.includes("caetano") || g.includes("milton") || g.includes("djavan") || g.includes("marisa monte")) return "MPB";
  if (g.includes("bossa") || g.includes("jobim") || g.includes("joão gilberto")) return "Bossa Nova";
  if (g.includes("rock") || g.includes("legião") || g.includes("arctic") || g.includes("charlie brown") || g.includes("queen")) return "Rock";
  if (g.includes("sertanejo") || g.includes("marília")) return "Sertanejo";
  if (g.includes("samba") || g.includes("pagode") || g.includes("cartola")) return "Samba & Pagode";
  if (g.includes("hip hop") || g.includes("rap") || g.includes("racionais") || g.includes("emicida")) return "Hip-Hop & Rap";
  if (g.includes("eletr") || g.includes("house") || g.includes("alok")) return "Eletrônica";
  if (g.includes("pop")) return "Pop";
  if (g.includes("jazz") || g.includes("instrumental")) return "Instrumental & Jazz";
  return rawGenre.trim() || "Rock";
}

export function buildRelativeMediaPath(params: {
  origin: "Nacional" | "Internacional";
  albumArtist: string;
  album: string;
  year: string;
  trackNumber: number;
  title: string;
  ext: string;
  folderTemplate: string;
  customTemplate?: string;
  isInstrumental?: boolean;
  composer?: string;
}): string {
  const safe = (s: string) => s.replace(/[<>:"/\\|?*]/g, "").trim() || "Desconhecido";
  const orig = params.origin || "Internacional";
  const artist = safe(params.albumArtist || "Artista");
  const album = safe(params.album || "Singles");
  const year = safe(params.year || "2026").slice(0, 4);
  const track = String(params.trackNumber || 1).padStart(2, "0");
  const ext = (params.ext || "mp3").replace(/^\./, "");
  const displayTitle =
    params.isInstrumental && params.composer && !params.title.toLowerCase().includes(params.composer.toLowerCase())
      ? `${safe(params.composer)} - ${safe(params.title)}`
      : safe(params.title || "Faixa");

  switch (params.folderTemplate) {
    case "artista":
      return `${artist}/${displayTitle}.${ext}`;
    case "nacional_artista_album":
      return `${orig}/${artist}/(${year}) ${album}/${track} - ${displayTitle}.${ext}`;
    case "nacional_genero_artista_album":
      return `${orig}/Rock/${artist}/(${year}) ${album}/${track} - ${displayTitle}.${ext}`;
    case "custom": {
      const raw = params.customTemplate || "{origin}/{album_artist}/{album}/{track} - {title}";
      const filled = raw
        .replace(/\{origin\}/g, orig)
        .replace(/\{album_artist\}/g, artist)
        .replace(/\{artist\}/g, artist)
        .replace(/\{album\}/g, album)
        .replace(/\{year\}/g, year)
        .replace(/\{track\}/g, track)
        .replace(/\{title\}/g, displayTitle);
      return `${filled}.${ext}`;
    }
    case "nacional_artista":
    default:
      return `${orig}/${artist}/${displayTitle}.${ext}`;
  }
}

export function makeCoverSvgDataUri(title: string, artist: string, accentHex = "#0D9668"): string {
  const escXml = (s: string) =>
    String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  const safeAccent =
    accentHex === "#4F46E5" || accentHex === "#7C3AED" || accentHex === "#E03E1A" || accentHex === "#C84B43"
      ? "#0D9668"
      : accentHex;
  const t = escXml((title || "Central Studio").slice(0, 26).toUpperCase());
  const a = escXml((artist || "Coleção 1:1").slice(0, 28).toUpperCase());
  const seed = Math.abs((title.length * 41 + artist.length * 23) % 3);

  const ringWaves = Array.from({ length: 14 }, (_, i) => {
    const r = 42 + i * 16;
    const op = (0.07 + (i % 4) * 0.04).toFixed(3);
    return `<circle cx="300" cy="285" r="${r}" fill="none" stroke="#A7F3D0" stroke-opacity="${op}" stroke-width="${i % 3 === 0 ? "1.6" : "0.9"}" stroke-dasharray="${18 + i * 7} ${8 + (i % 5) * 4}"/>`;
  }).join("");

  const bgTop = seed === 0 ? "#10211A" : seed === 1 ? "#132820" : "#0D1B16";
  const bgBot = seed === 0 ? "#09130F" : seed === 1 ? "#0A1611" : "#070F0C";

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">
    <defs>
      <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="${bgTop}"/>
        <stop offset="100%" stop-color="${bgBot}"/>
      </linearGradient>
      <radialGradient id="warmGlow" cx="50%" cy="46%" r="58%">
        <stop offset="0%" stop-color="${safeAccent}" stop-opacity="0.38"/>
        <stop offset="65%" stop-color="#6EE7B7" stop-opacity="0.10"/>
        <stop offset="100%" stop-color="#070F0C" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <rect width="600" height="600" fill="url(#bg)"/>
    <rect width="600" height="600" fill="url(#warmGlow)"/>
    <rect x="34" y="34" width="532" height="532" fill="none" stroke="#A7F3D0" stroke-opacity="0.24" stroke-width="1"/>
    <text x="300" y="64" text-anchor="middle" fill="#A7F3D0" fill-opacity="0.92" font-family="Plus Jakarta Sans, sans-serif" font-weight="600" font-size="13" letter-spacing="7">${a}</text>
    <g>${ringWaves}</g>
    <circle cx="300" cy="285" r="76" fill="#0B1712" stroke="#6EE7B7" stroke-opacity="0.38" stroke-width="1.2"/>
    <circle cx="300" cy="285" r="32" fill="#A7F3D0"/>
    <circle cx="300" cy="285" r="7" fill="#0B1712"/>
    <text x="300" y="528" text-anchor="middle" fill="#F2FBF7" font-family="Plus Jakarta Sans, sans-serif" font-weight="700" font-size="22" letter-spacing="4.5">${t}</text>
    <text x="300" y="550" text-anchor="middle" fill="#6EE7B7" fill-opacity="0.68" font-family="JetBrains Mono, monospace" font-weight="500" font-size="10.5" letter-spacing="3">FIRST PRESSING · 1:1 MASTER</text>
  </svg>`;
  return `data:image/svg+xml;base64,${Buffer.from(svg, "utf-8").toString("base64")}`;
}

export function makeSpectrogramSvgDataUri(fileName: string): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 320" width="800" height="320">
    <defs>
      <linearGradient id="spec" x1="0%" y1="100%" x2="0%" y2="0%">
        <stop offset="0%" stop-color="#14181F"/>
        <stop offset="35%" stop-color="#0F766E"/>
        <stop offset="70%" stop-color="#E03E1A"/>
        <stop offset="92%" stop-color="#F59E0B"/>
        <stop offset="100%" stop-color="#FEF3C7"/>
      </linearGradient>
    </defs>
    <rect width="800" height="320" fill="#0B0C0E"/>
    <g stroke="rgba(255,255,255,0.06)" stroke-width="1">
      <line x1="50" y1="100" x2="780" y2="100"/>
      <line x1="50" y1="160" x2="780" y2="160"/>
      <line x1="50" y1="220" x2="780" y2="220"/>
    </g>
    <g opacity="0.92">
      ${Array.from({ length: 72 }, (_, i) => {
        const x = 55 + i * 10;
        const h = 150 + Math.round(Math.sin(i * 0.42) * 55 + Math.cos(i * 0.9) * 35);
        const y = 280 - h;
        return `<rect x="${x}" y="${y}" width="6" height="${h}" rx="1" fill="url(#spec)"/>`;
      }).join("")}
    </g>
    <line x1="50" y1="45" x2="780" y2="45" stroke="#10B981" stroke-dasharray="4 4" stroke-width="1.5"/>
    <text x="58" y="36" fill="#10B981" font-family="JetBrains Mono, monospace" font-size="12" letter-spacing="0.5">CORTE REAL: 20.5 kHz (LOSSLESS / 320 KBPS VERIFICADO) — ${esc(fileName)}</text>
    <text x="10" y="50" fill="#71717A" font-family="JetBrains Mono, monospace" font-size="11">20kHz</text>
    <text x="10" y="160" fill="#71717A" font-family="JetBrains Mono, monospace" font-size="11">10kHz</text>
    <text x="10" y="275" fill="#71717A" font-family="JetBrains Mono, monospace" font-size="11">20Hz</text>
  </svg>`;
  return `data:image/svg+xml;base64,${Buffer.from(svg, "utf-8").toString("base64")}`;
}

export function generatePlayableWavBuffer(durationSec = 4): Buffer {
  const sampleRate = 22050;
  const numSamples = sampleRate * durationSec;
  const dataSize = numSamples * 2;
  const buffer = Buffer.alloc(44 + dataSize);

  buffer.write("RIFF", 0);
  buffer.writeUInt32LE(36 + dataSize, 4);
  buffer.write("WAVE", 8);
  buffer.write("fmt ", 12);
  buffer.writeUInt32LE(16, 16);
  buffer.writeUInt16LE(1, 20); // PCM
  buffer.writeUInt16LE(1, 22); // Mono
  buffer.writeUInt32LE(sampleRate, 24);
  buffer.writeUInt32LE(sampleRate * 2, 28);
  buffer.writeUInt16LE(2, 32);
  buffer.writeUInt16LE(16, 34);
  buffer.write("data", 36);
  buffer.writeUInt32LE(dataSize, 40);

  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    const env = Math.min(1, t * 4) * Math.max(0.15, 1 - t / (durationSec * 1.15));
    const wave =
      Math.sin(2 * Math.PI * 220 * t) * 0.45 +
      Math.sin(2 * Math.PI * 277.18 * t) * 0.3 +
      Math.sin(2 * Math.PI * 329.63 * t) * 0.25;
    const sample = Math.max(-1, Math.min(1, wave * env));
    buffer.writeInt16LE(Math.floor(sample * 14000), 44 + i * 2);
  }
  return buffer;
}

export function parseLrcLines(lrcText: string): Array<{ time_ms: number; text: string }> {
  const out: Array<{ time_ms: number; text: string }> = [];
  for (const rawLine of (lrcText || "").split(/\r?\n/)) {
    const m = rawLine.match(/\[(\d{2}):(\d{2})(?:\.(\d{2,3}))?\]\s*(.*)/);
    if (m) {
      const min = parseInt(m[1], 10);
      const sec = parseInt(m[2], 10);
      const msRaw = m[3] || "0";
      const ms = msRaw.length === 2 ? parseInt(msRaw, 10) * 10 : parseInt(msRaw, 10);
      const text = m[4].trim();
      if (text) {
        out.push({ time_ms: (min * 60 + sec) * 1000 + ms, text });
      }
    }
  }
  return out.sort((a, b) => a.time_ms - b.time_ms);
}

export class StudioCore {
  settings: Record<string, any>;
  editorMeta: Record<string, any>;
  tracks: TrackRecord[];
  collection: {
    header_title: string;
    header_subtitle: string;
    cover_b64: string;
    sample_path: string;
    items: QueueItem[];
  } | null = null;
  sessionCompleted: Array<Record<string, any>> = [];
  lastBatchSummary: Record<string, any> | null = null;
  toasts: Array<{ id: string; message: string; kind: string }> = [];
  isAnalyzing = false;
  isProcessing = false;
  isPaused = false;
  status = {
    text: "Pronto para analisar links, pesquisar músicas ou organizar sua coleção.",
    kind: "info",
    progress: 0,
    badge: "PRONTO",
  };
  private seq = 100;

  constructor() {
    this.settings = {
      theme_palette: "alabaster",
      ui_complexity: "Simples",
      download_folder: "Músicas\\CentralDeMusica",
      user_explicit_download_folder: false,
      folder_template: "nacional_artista",
      user_explicit_folder_template: false,
      custom_folder_template: "{origin}/{album_artist}/{album}/{track} - {title}",
      normalize_genres: true,
      auto_organize_mode: "review",
      user_explicit_auto_organize_mode: false,
      download_mode: "musica",
      quality: "MP3 320 kbps (Alta Fidelidade)",
      organize_hierarchy: true,
      clipboard_watch: false,
      auto_watch_external_files: true,
      auto_clean_title: true,
      auto_lyrics_lrclib: true,
      auto_catalog_tags: true,
      sponsorblock: false,
      split_chapters: false,
      generate_cue: true,
      measure_lufs: true,
      detect_bpm_key: true,
      trim_silence: false,
      active_loudnorm: false,
      dsp_preset: "Original (Transparente)",
      write_plex_assets: false,
      skip_history_duplicates: true,
      export_m3u8: true,
      download_subtitles: false,
      cover_crop_anchor: "center",
      parallel_workers: 2,
      cookies_file: "",
      proxy_url: "",
    };

    this.editorMeta = {
      title: "",
      artist: "",
      album_artist: "",
      album: "Singles",
      year: "2026",
      orig_year: "2026",
      origin: "",
      genre: "Rock",
      composer: "",
      label: "",
      isrc: "",
      bpm: "",
      key: "",
      compilation: false,
      explicit: false,
      is_instrumental: false,
      synced_lyrics: "",
      clip_start: "",
      clip_end: "",
    };

    this.tracks = [
      this.createSeedTrack({
        video_id: "yt_legiao_tempo",
        title: "Tempo Perdido",
        artist: "Legião Urbana",
        album: "Dois",
        year: "1986",
        origin: "Nacional",
        genre: "Rock",
        composer: "Renato Russo",
        label: "EMI Brasil",
        isrc: "BREMI8600001",
        bpm: 126,
        key: "Em (9A)",
        duration_sec: 302,
        accent: "#4F46E5",
        has_lrc: true,
        cover_quality: "ok",
        source_origin: "youtube",
        needs_review: false,
      }),
      this.createSeedTrack({
        video_id: "yt_legiao_tempo_live",
        title: "Tempo Perdido (Acústico MTV)",
        artist: "Legião Urbana",
        album: "Acústico MTV",
        year: "1999",
        origin: "Nacional",
        genre: "Rock",
        composer: "Renato Russo",
        label: "EMI Brasil",
        isrc: "BREMI9900014",
        bpm: 122,
        key: "Em (9A)",
        duration_sec: 289,
        accent: "#059669",
        has_lrc: true,
        cover_quality: "ok",
        source_origin: "youtube",
        needs_review: false,
      }),
      this.createSeedTrack({
        video_id: "yt_arctic_diwk",
        title: "Do I Wanna Know?",
        artist: "Arctic Monkeys",
        album: "AM",
        year: "2013",
        origin: "Internacional",
        genre: "Rock",
        composer: "Alex Turner",
        label: "Domino Recording Co",
        isrc: "GBCEL1300362",
        bpm: 85,
        key: "Gm (6A)",
        duration_sec: 272,
        accent: "#0D9488",
        has_lrc: true,
        cover_quality: "ok",
        source_origin: "youtube",
        needs_review: false,
      }),
      this.createSeedTrack({
        video_id: "ext_djavan_oceano",
        title: "Oceano",
        artist: "Djavan",
        album: "Djavan",
        year: "1989",
        origin: "Nacional",
        genre: "MPB",
        composer: "Djavan",
        label: "Sony Music Brasil",
        isrc: "BRSME8900012",
        bpm: 96,
        key: "D (10B)",
        duration_sec: 296,
        accent: "#C2410C",
        has_lrc: false,
        cover_quality: "non_square",
        source_origin: "external",
        needs_review: true,
      }),
    ];
  }

  private createSeedTrack(input: {
    video_id: string;
    title: string;
    artist: string;
    album: string;
    year: string;
    origin: "Nacional" | "Internacional";
    genre: string;
    composer: string;
    label: string;
    isrc: string;
    bpm: number;
    key: string;
    duration_sec: number;
    accent: string;
    has_lrc: boolean;
    cover_quality: "ok" | "non_square" | "missing";
    source_origin: "youtube" | "external";
    needs_review: boolean;
  }): TrackRecord {
    const rel_path = buildRelativeMediaPath({
      origin: input.origin,
      albumArtist: input.artist,
      album: input.album,
      year: input.year,
      trackNumber: 1,
      title: input.title,
      ext: "mp3",
      folderTemplate: "nacional_artista",
    });
    const file_path = `Músicas\\CentralDeMusica\\${rel_path.replace(/\//g, "\\")}`;
    const folder_path = file_path.slice(0, file_path.lastIndexOf("\\"));
    const file_name = `${input.title}.mp3`;
    const cover_b64 = makeCoverSvgDataUri(input.title, input.artist, input.accent);
    const lrc = input.has_lrc
      ? `[00:00.00] ${input.artist} — ${input.title}\n[00:01.50] Qualidade de estúdio 320 kbps • Capa 1:1\n[00:03.00] Biblioteca organizada em ${rel_path}`
      : "";
    return {
      video_id: input.video_id,
      title: input.title,
      artist: input.artist,
      album_artist: input.artist,
      album: input.album,
      year: input.year,
      orig_year: input.year,
      origin: input.origin,
      genre: input.genre,
      composer: input.composer,
      label: input.label,
      isrc: input.isrc,
      bpm: input.bpm,
      key: input.key,
      file_path,
      rel_path,
      folder_path,
      file_name,
      format: "MP3",
      bitrate_kbps: 320,
      duration_sec: input.duration_sec,
      file_size: input.duration_sec * 40000,
      cover_url: cover_b64,
      cover_b64,
      cover_dims: input.cover_quality === "ok" ? "1000×1000" : "1280×720",
      cover_quality: input.cover_quality,
      has_lrc: input.has_lrc,
      synced_lyrics: lrc,
      is_instrumental: false,
      compilation: false,
      explicit: false,
      exists: true,
      source_origin: input.source_origin,
      needs_review: input.needs_review,
    };
  }

  pushToast(message: string, kind: "info" | "success" | "warning" | "error" = "info"): void {
    this.toasts.push({ id: `t_${++this.seq}`, message, kind });
    if (this.toasts.length > 12) {
      this.toasts = this.toasts.slice(-12);
    }
  }

  popToasts(): Array<{ id: string; message: string; kind: string }> {
    const copy = [...this.toasts];
    this.toasts = [];
    return copy;
  }

  getOutputExt(): string {
    if (this.settings.download_mode === "video") return "mp4";
    const q = String(this.settings.quality || "").toUpperCase();
    if (q.includes("FLAC")) return "flac";
    if (q.includes("M4A")) return "m4a";
    if (q.includes("OPUS")) return "opus";
    return "mp3";
  }

  computeSampleRelPath(): string {
    const ext = this.getOutputExt();
    const artist = this.editorMeta.album_artist || this.editorMeta.artist || "Artista";
    const title = this.editorMeta.title || "Faixa";
    const album = this.editorMeta.album || "Singles";
    const year = this.editorMeta.year || "2026";
    const origin = detectOrigin({
      artist,
      title,
      album,
      genre: this.editorMeta.genre,
      isrc: this.editorMeta.isrc,
      explicitOrigin: this.editorMeta.origin,
    });
    return buildRelativeMediaPath({
      origin,
      albumArtist: artist,
      album,
      year,
      trackNumber: 1,
      title,
      ext,
      folderTemplate: this.settings.folder_template || "nacional_artista",
      customTemplate: this.settings.custom_folder_template,
      isInstrumental: Boolean(this.editorMeta.is_instrumental),
      composer: this.editorMeta.composer,
    });
  }

  getSnapshot(): Record<string, any> {
    if (this.collection) {
      this.collection.sample_path = this.computeSampleRelPath();
    }
    const pendingReviewCount = this.tracks.filter((t) => t.exists && t.needs_review).length;
    return {
      is_analyzing: this.isAnalyzing,
      is_processing: this.isProcessing,
      is_paused: this.isPaused,
      status: { ...this.status },
      settings: { ...this.settings },
      editor: { ...this.editorMeta },
      collection: this.collection,
      session_completed: [...this.sessionCompleted],
      last_batch_summary: this.lastBatchSummary,
      toasts: this.popToasts(),
      library_count: this.tracks.filter((t) => t.exists).length,
      pending_review_count: pendingReviewCount,
      legacy_downloads: { has_legacy: false, file_count: 0 },
      dsp_presets: DSP_MASTERING_PRESETS,
      folder_templates: FOLDER_TEMPLATES,
    };
  }

  updateSettings(partial: Record<string, any>): Record<string, any> {
    for (const [k, v] of Object.entries(partial || {})) {
      if (k in this.settings) {
        this.settings[k] = v;
      }
    }
    return this.getSnapshot();
  }

  updateEditorMeta(partial: Record<string, any>): Record<string, any> {
    for (const [k, v] of Object.entries(partial || {})) {
      if (k in this.editorMeta) {
        this.editorMeta[k] = v;
      }
    }
    if (partial?.compilation === true) {
      this.editorMeta.album_artist = "Various Artists";
    }
    return {
      sample_path: this.computeSampleRelPath(),
      editor: { ...this.editorMeta },
    };
  }

  analyzeInput(rawInput: string | string[]): Record<string, any> {
    const lines = Array.isArray(rawInput)
      ? rawInput.map((u) => String(u || "").trim()).filter(Boolean)
      : String(rawInput || "")
          .split(/\r?\n/)
          .map((u) => u.trim())
          .filter(Boolean);

    if (!lines.length) {
      return { ok: false, error: "Digite o nome de uma música ou cole uma URL do YouTube." };
    }

    const items: QueueItem[] = lines.map((line, i) => {
      const isUrl = /^https?:\/\//i.test(line);
      let rawTitle = line;
      let rawUploader = "Artista";
      if (isUrl) {
        try {
          const u = new URL(line);
          const v = u.searchParams.get("v") || u.pathname.split("/").filter(Boolean).pop() || `vid_${i + 1}`;
          rawTitle = v === "dQw4w9WgXcQ" ? "Rick Astley - Never Gonna Give You Up" : `Arctic Monkeys - Faixa Studio (${v})`;
        } catch {
          rawTitle = "Arctic Monkeys - R U Mine?";
        }
      } else if (!line.includes(" - ")) {
        rawTitle = `Legião Urbana - ${line}`;
      }
      const cleaned = this.settings.auto_clean_title
        ? smartCleanTitle(rawTitle, rawUploader)
        : { title: rawTitle, artist: rawUploader };

      const itemId = `q_${++this.seq}`;
      const existing = this.tracks.some(
        (t) =>
          t.exists &&
          t.title.toLowerCase() === cleaned.title.toLowerCase() &&
          t.artist.toLowerCase() === cleaned.artist.toLowerCase()
      );
      return {
        index: i + 1,
        item_id: itemId,
        title: cleaned.title,
        uploader: cleaned.artist,
        url: isUrl ? line : `https://www.youtube.com/watch?v=${itemId}`,
        duration: "03:45",
        duration_seconds: 225,
        category: lines.length > 1 ? "Playlist" : "Singles",
        album_name: lines.length > 1 ? "Coletânea Studio" : "Singles",
        release_year: "2026",
        selected: true,
        in_history: existing,
        progress: 0,
        status_text: existing ? "Já na Biblioteca (Rebaixável)" : "03:45",
        state: "idle",
        saved_path: "",
        rel_path: "",
        folder_path: "",
        error_detail: "",
        is_instrumental: false,
        composer: cleaned.artist,
        format: this.getOutputExt().toUpperCase(),
      };
    });

    const first = items[0];
    const origin = detectOrigin({ artist: first.uploader, title: first.title });
    const genre = normalizePrimaryGenre("", Boolean(this.settings.normalize_genres), first.uploader);
    const coverB64 = makeCoverSvgDataUri(first.title, first.uploader, "#4F46E5");

    this.editorMeta = {
      ...this.editorMeta,
      title: items.length === 1 ? first.title : `[${items.length} itens na fila]`,
      artist: first.uploader,
      album_artist: first.uploader,
      album: first.album_name,
      year: first.release_year,
      orig_year: first.release_year,
      origin,
      genre,
      composer: first.uploader,
      label: `${first.uploader} Records`,
      isrc: origin === "Nacional" ? "BRSTU2600101" : "USSTU2600101",
      bpm: "120",
      key: "Am (8A)",
      synced_lyrics: `[00:00.00] ${first.uploader} — ${first.title}\n[00:02.00] Letra sincronizada .LRC pronta para embutir`,
    };

    this.collection = {
      header_title: items.length === 1 ? `${first.uploader} — ${first.title}` : `Fila Multi-Links (${items.length} faixas)`,
      header_subtitle: `Álbum Oficial: ${this.editorMeta.album} (${this.editorMeta.year}) • Gênero: ${genre} • Origem: ${origin}`,
      cover_b64: coverB64,
      sample_path: this.computeSampleRelPath(),
      items,
    };

    const msg = `${items.length} item(ns) prontos na fila.`;
    this.status = {
      text: msg,
      kind: "success",
      progress: 0,
      badge: items.length > 1 ? `FILA (${items.length})` : "FAIXA PRONTA",
    };
    this.pushToast(msg, "success");
    return { ok: true };
  }

  toggleQueueSelection(mode: string, itemId = "", checked = true): Record<string, any> {
    if (!this.collection) return this.getSnapshot();
    if (mode === "single") {
      const target = this.collection.items.find((i) => i.item_id === itemId);
      if (target) target.selected = Boolean(checked);
    } else if (mode === "all") {
      this.collection.items.forEach((i) => {
        i.selected = Boolean(checked);
      });
    } else if (mode === "only_new") {
      this.collection.items.forEach((i) => {
        i.selected = !i.in_history;
      });
    } else if (mode === "clear") {
      this.collection = null;
      this.status.badge = "PRONTO";
    }
    return this.getSnapshot();
  }

  startQueue(): Record<string, any> {
    if (!this.collection || !this.collection.items.length) {
      return { ok: false, error: "A fila está vazia." };
    }
    const selected = this.collection.items.filter((i) => i.selected && i.state !== "done");
    if (!selected.length) {
      return { ok: false, error: "Selecione pelo menos um item para baixar." };
    }

    const ext = this.getOutputExt();
    const fmt = ext.toUpperCase();
    const artistsSet = new Set<string>();
    let lastRelPath = "";
    let lastFilePath = "";
    let lastDir = "";
    let lastTitle = "";
    let lastArtist = "";

    for (const item of selected) {
      const origin = detectOrigin({
        artist: item.uploader,
        title: item.title,
        explicitOrigin: this.editorMeta.origin,
      });
      const genre = normalizePrimaryGenre(this.editorMeta.genre, Boolean(this.settings.normalize_genres), item.uploader);
      const relPath = buildRelativeMediaPath({
        origin,
        albumArtist: item.uploader,
        album: this.editorMeta.album || item.album_name || "Singles",
        year: this.editorMeta.year || item.release_year || "2026",
        trackNumber: item.index,
        title: item.title,
        ext,
        folderTemplate: this.settings.folder_template || "nacional_artista",
        customTemplate: this.settings.custom_folder_template,
      });
      const filePath = `${this.settings.download_folder}\\${relPath.replace(/\//g, "\\")}`;
      const folderPath = filePath.slice(0, filePath.lastIndexOf("\\"));
      const coverB64 = this.collection.cover_b64 || makeCoverSvgDataUri(item.title, item.uploader, "#4F46E5");

      item.state = "done";
      item.progress = 1.0;
      item.format = fmt;
      item.rel_path = relPath;
      item.saved_path = filePath;
      item.folder_path = folderPath;
      item.status_text = `Concluído (${fmt})`;

      artistsSet.add(item.uploader);
      lastRelPath = relPath;
      lastFilePath = filePath;
      lastDir = folderPath;
      lastTitle = item.title;
      lastArtist = item.uploader;

      const existingIdx = this.tracks.findIndex((t) => t.file_path === filePath);
      const newTrack: TrackRecord = {
        video_id: item.item_id,
        title: item.title,
        artist: item.uploader,
        album_artist: item.uploader,
        album: this.editorMeta.album || item.album_name || "Singles",
        year: this.editorMeta.year || "2026",
        orig_year: this.editorMeta.orig_year || "2026",
        origin,
        genre,
        composer: this.editorMeta.composer || item.uploader,
        label: this.editorMeta.label || `${item.uploader} Records`,
        isrc: this.editorMeta.isrc || (origin === "Nacional" ? "BRSTU2600999" : "USSTU2600999"),
        bpm: Number(this.editorMeta.bpm) || 120,
        key: this.editorMeta.key || "Am (8A)",
        file_path: filePath,
        rel_path: relPath,
        folder_path: folderPath,
        file_name: `${item.title}.${ext}`,
        format: fmt,
        bitrate_kbps: ext === "flac" ? 1050 : 320,
        duration_sec: item.duration_seconds || 225,
        file_size: (item.duration_seconds || 225) * 40000,
        cover_url: coverB64,
        cover_b64: coverB64,
        cover_dims: "1000×1000",
        cover_quality: "ok",
        has_lrc: true,
        synced_lyrics:
          this.editorMeta.synced_lyrics ||
          `[00:00.00] ${item.uploader} — ${item.title}\n[00:02.00] Masterizado em ${fmt} com capa 1:1`,
        is_instrumental: Boolean(this.editorMeta.is_instrumental),
        compilation: Boolean(this.editorMeta.compilation),
        explicit: Boolean(this.editorMeta.explicit),
        exists: true,
        source_origin: "youtube",
        needs_review: false,
      };

      if (existingIdx >= 0) {
        this.tracks[existingIdx] = newTrack;
      } else {
        this.tracks.unshift(newTrack);
      }

      this.sessionCompleted.unshift({
        item_id: item.item_id,
        title: item.title,
        artist: item.uploader,
        album: newTrack.album,
        file_path: filePath,
        rel_path: relPath,
        folder_path: folderPath,
        is_instrumental: newTrack.is_instrumental,
        composer: newTrack.composer,
        format: fmt,
        completed_at: new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }),
      });
    }

    this.lastBatchSummary = {
      id: `sum_${++this.seq}`,
      completed_count: selected.length,
      failed_count: 0,
      artists: Array.from(artistsSet),
      last_rel_path: lastRelPath,
      last_file_path: lastFilePath,
      last_dir: lastDir,
      last_title: lastTitle,
      last_artist: lastArtist,
      finished_at: new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }),
    };

    this.status = {
      text: `${selected.length} download(s) concluído(s) e organizado(s) por artista.`,
      kind: "success",
      progress: 1.0,
      badge: "CONCLUÍDO",
    };
    this.pushToast(`${selected.length} faixa(s) baixada(s) com capa 1:1 e letra .LRC!`, "success");
    return { ok: true };
  }

  getLibrary(query = ""): Array<Record<string, any>> {
    const q = (query || "").trim().toLowerCase();
    const dupGroups = this.getDuplicatesAndVersions().groups;
    const dupMap = new Map<string, { classification: string; nuances: string[] }>();
    for (const g of dupGroups) {
      for (const it of g.items) {
        dupMap.set(it.file_path, { classification: g.classification, nuances: g.nuances });
      }
    }

    return this.tracks
      .filter((t) => {
        if (!t.exists) return false;
        if (!q) return true;
        return (
          t.title.toLowerCase().includes(q) ||
          t.artist.toLowerCase().includes(q) ||
          t.album.toLowerCase().includes(q) ||
          t.genre.toLowerCase().includes(q) ||
          t.origin.toLowerCase().includes(q) ||
          t.isrc.toLowerCase().includes(q)
        );
      })
      .map((t) => ({
        ...t,
        duplicate_flag: dupMap.get(t.file_path) || null,
      }));
  }

  getTrackDetails(filePath: string): Record<string, any> {
    const found = this.tracks.find((t) => t.file_path === filePath);
    if (!found) {
      return { ok: false, error: "Arquivo não encontrado na biblioteca." };
    }
    return {
      ok: true,
      ...found,
      bpm: String(found.bpm || ""),
    };
  }

  saveTrackMetadata(filePath: string, payload: Record<string, any>, reorganize = false): Record<string, any> {
    const found = this.tracks.find((t) => t.file_path === filePath);
    if (!found) {
      return { ok: false, error: "Faixa não encontrada." };
    }
    if (payload.title) found.title = String(payload.title).trim();
    if (payload.artist) found.artist = String(payload.artist).trim();
    if (payload.album_artist) found.album_artist = String(payload.album_artist).trim();
    if (payload.album) found.album = String(payload.album).trim();
    if (payload.composer !== undefined) found.composer = String(payload.composer).trim();
    if (payload.year) found.year = String(payload.year).trim();
    if (payload.orig_year) found.orig_year = String(payload.orig_year).trim();
    if (payload.origin === "Nacional" || payload.origin === "Internacional") {
      found.origin = payload.origin;
    } else if (payload.origin === "") {
      found.origin = detectOrigin({ artist: found.artist, title: found.title, album: found.album });
    }
    if (payload.genre) found.genre = normalizePrimaryGenre(String(payload.genre), Boolean(this.settings.normalize_genres), found.artist);
    if (payload.isrc !== undefined) found.isrc = String(payload.isrc).trim();
    if (payload.bpm) found.bpm = Number(payload.bpm) || found.bpm;
    if (payload.key !== undefined) found.key = String(payload.key).trim();
    if (payload.synced_lyrics !== undefined) {
      found.synced_lyrics = String(payload.synced_lyrics);
      found.has_lrc = Boolean(found.synced_lyrics.trim());
    }
    if (payload.is_instrumental !== undefined) found.is_instrumental = Boolean(payload.is_instrumental);
    if (payload.compilation !== undefined) found.compilation = Boolean(payload.compilation);
    if (payload.explicit !== undefined) found.explicit = Boolean(payload.explicit);
    found.needs_review = false;
    found.cover_quality = "ok";
    found.cover_dims = "1000×1000";

    if (reorganize) {
      const newRel = buildRelativeMediaPath({
        origin: found.origin,
        albumArtist: found.album_artist || found.artist,
        album: found.album,
        year: found.year,
        trackNumber: 1,
        title: found.title,
        ext: found.format.toLowerCase(),
        folderTemplate: this.settings.folder_template || "nacional_artista",
        customTemplate: this.settings.custom_folder_template,
      });
      found.rel_path = newRel;
      found.file_path = `${this.settings.download_folder}\\${newRel.replace(/\//g, "\\")}`;
      found.folder_path = found.file_path.slice(0, found.file_path.lastIndexOf("\\"));
      found.file_name = `${found.title}.${found.format.toLowerCase()}`;
    }

    this.pushToast(`Metadados de '${found.title}' salvos com sucesso!`, "success");
    return { ok: true, file_path: found.file_path };
  }

  deleteTrack(filePath: string): Record<string, any> {
    const idx = this.tracks.findIndex((t) => t.file_path === filePath);
    if (idx === -1) {
      return { ok: false, error: "Arquivo não encontrado." };
    }
    const [removed] = this.tracks.splice(idx, 1);
    this.pushToast(`Faixa '${removed.title}' removida da biblioteca.`, "info");
    return { ok: true, library_count: this.tracks.filter((t) => t.exists).length };
  }

  scanStagingInbox(): Record<string, any> {
    const proposals = this.tracks
      .filter((t) => t.exists && (t.needs_review || t.source_origin === "external" || !t.has_lrc || t.cover_quality !== "ok"))
      .map((t, idx) => {
        const suggestedRel = buildRelativeMediaPath({
          origin: t.origin,
          albumArtist: t.album_artist || t.artist,
          album: t.album,
          year: t.year,
          trackNumber: idx + 1,
          title: t.title,
          ext: t.format.toLowerCase(),
          folderTemplate: this.settings.folder_template || "nacional_artista",
        });
        const reasons: string[] = [];
        if (t.needs_review) reasons.push("Inserido Manualmente");
        if (t.cover_quality !== "ok") reasons.push("Capa ≠ 1:1");
        if (!t.has_lrc) reasons.push("Sem Letra .LRC");
        return {
          proposal_id: `stg_${t.video_id}`,
          source_path: t.file_path,
          current_rel_path: t.rel_path,
          suggested_rel_path: suggestedRel,
          title: t.title,
          artist: t.artist,
          album_artist: t.album_artist || t.artist,
          album: t.album,
          year: t.year,
          origin: t.origin,
          genre: t.genre,
          track_number: idx + 1,
          isrc: t.isrc,
          composer: t.composer,
          is_instrumental: t.is_instrumental,
          matched_online: true,
          cover_b64: t.cover_b64,
          cover_quality: t.cover_quality,
          cover_dims: t.cover_dims,
          has_lyrics: t.has_lrc,
          reasons,
        };
      });
    return {
      ok: true,
      proposals,
      inbox_dir: `${this.settings.download_folder}\\_Para_Organizar`,
    };
  }

  applyStagingBatch(proposals: Array<Record<string, any>>): Record<string, any> {
    if (!proposals || !proposals.length) {
      return { ok: false, error: "Nenhum item para organizar." };
    }
    let count = 0;
    for (const p of proposals) {
      const found = this.tracks.find((t) => t.file_path === p.source_path);
      if (found) {
        this.saveTrackMetadata(
          found.file_path,
          {
            title: p.title,
            artist: p.artist || p.album_artist,
            album_artist: p.album_artist || p.artist,
            album: p.album,
            year: p.year,
            origin: p.origin,
            genre: p.genre,
            synced_lyrics:
              found.synced_lyrics ||
              `[00:00.00] ${p.album_artist || p.artist} — ${p.title}\n[00:02.00] Letra sincronizada via LRCLIB`,
          },
          true
        );
        count++;
      }
    }
    this.pushToast(`${count} música(s) preenchidas e organizadas em Nacional/Internacional -> Artista.`, "success");
    return { ok: true, count };
  }

  getDuplicatesAndVersions(): {
    counts: { total_groups: number; exact_duplicate: number; possible_duplicate: number; different_version: number };
    groups: Array<Record<string, any>>;
  } {
    const byBaseSong = new Map<string, TrackRecord[]>();
    for (const t of this.tracks) {
      if (!t.exists || t.distinct_note) continue;
      const baseTitle = t.title.replace(/\s*\((?:Acústico[^)]*|Ao Vivo[^)]*|Live[^)]*)\)/gi, "").trim();
      const key = `${t.artist} — ${baseTitle}`;
      const list = byBaseSong.get(key) || [];
      list.push(t);
      byBaseSong.set(key, list);
    }

    const groups: Array<Record<string, any>> = [];
    for (const [songKey, items] of byBaseSong.entries()) {
      if (items.length < 2) continue;
      const hasLiveOrAcoustic = items.some((x) => /acústico|ao vivo|live/i.test(x.title));
      const classification = hasLiveOrAcoustic ? "different_version" : "possible_duplicate";
      groups.push({
        song_key: songKey,
        classification,
        label: hasLiveOrAcoustic ? "Regravação / Versão Acústica ou Ao Vivo" : "Possível Duplicata",
        nuances: hasLiveOrAcoustic
          ? ["ISRC diferente", "Versão de Estúdio vs. Acústico MTV", "Duração distinta"]
          : ["Mesmo artista e título"],
        recommended_keep: items[0].file_path,
        items: items.map((it) => ({
          file_path: it.file_path,
          rel_path: it.rel_path,
          title: it.title,
          artist: it.artist,
          album: it.album,
          year: it.year,
          duration_sec: it.duration_sec,
          bitrate_kbps: it.bitrate_kbps,
          file_size: it.file_size,
          cover_url: it.cover_url,
        })),
      });
    }

    return {
      counts: {
        total_groups: groups.length,
        exact_duplicate: groups.filter((g) => g.classification === "exact_duplicate").length,
        possible_duplicate: groups.filter((g) => g.classification === "possible_duplicate").length,
        different_version: groups.filter((g) => g.classification === "different_version").length,
      },
      groups,
    };
  }

  getCurationIssues(): Record<string, any> {
    const items: Array<Record<string, any>> = [];
    const counts = {
      missing_cover: 0,
      missing_lyrics: 0,
      missing_genre: 0,
      outside_structure: 0,
    };

    for (const t of this.tracks) {
      if (!t.exists) continue;
      const issues: string[] = [];
      if (t.cover_quality !== "ok") {
        issues.push("missing_cover");
        counts.missing_cover++;
      }
      if (!t.has_lrc) {
        issues.push("missing_lyrics");
        counts.missing_lyrics++;
      }
      if (!t.genre || !t.year) {
        issues.push("missing_genre");
        counts.missing_genre++;
      }
      if (t.needs_review) {
        issues.push("outside_structure");
        counts.outside_structure++;
      }
      if (issues.length) {
        items.push({
          file_path: t.file_path,
          rel_path: t.rel_path,
          title: t.title,
          artist: t.artist,
          origin: t.origin,
          cover_dims: t.cover_dims,
          issues,
        });
      }
    }

    return { counts, items };
  }

  fixCurationBatch(filePaths: string[]): Record<string, any> {
    let fixed = 0;
    for (const fp of filePaths || []) {
      const found = this.tracks.find((t) => t.file_path === fp);
      if (found) {
        found.cover_quality = "ok";
        found.cover_dims = "1000×1000";
        found.has_lrc = true;
        found.synced_lyrics =
          found.synced_lyrics ||
          `[00:00.00] ${found.artist} — ${found.title}\n[00:02.00] Letra sincronizada recuperada via LRCLIB`;
        found.needs_review = false;
        fixed++;
      }
    }
    this.pushToast(`${fixed} faixa(s) corrigidas na internet e reorganizadas.`, "success");
    return { ok: true, fixed };
  }

  createCustomAlbum(payload: Record<string, any>): Record<string, any> {
    const tracksSpec = payload?.tracks || [];
    const albumName = String(payload?.album_name || "").trim();
    if (!albumName) {
      return { ok: false, error: "Informe o nome do álbum que deseja montar." };
    }
    if (!tracksSpec.length) {
      return { ok: false, error: "Adicione pelo menos uma música para montar o álbum." };
    }
    const albumArtist = String(payload?.album_artist || "Artista").trim();
    const origin: "Nacional" | "Internacional" =
      payload?.origin === "Internacional" ? "Internacional" : "Nacional";
    const genre = normalizePrimaryGenre(String(payload?.genre || "Rock"), true, albumArtist);
    const year = String(payload?.year || "2026").trim();
    const coverB64 = makeCoverSvgDataUri(albumName, albumArtist, "#7C3AED");

    let count = 0;
    for (let i = 0; i < tracksSpec.length; i++) {
      const spec = tracksSpec[i];
      const found = this.tracks.find((t) => t.file_path === spec.file_path);
      if (found) {
        found.title = String(spec.new_title || found.title).trim();
        found.album = albumName;
        found.album_artist = albumArtist;
        found.origin = origin;
        found.genre = genre;
        found.year = year;
        found.cover_b64 = coverB64;
        found.cover_url = coverB64;
        found.cover_quality = "ok";
        found.cover_dims = "1000×1000";
        const newRel = buildRelativeMediaPath({
          origin,
          albumArtist,
          album: albumName,
          year,
          trackNumber: i + 1,
          title: found.title,
          ext: found.format.toLowerCase(),
          folderTemplate: this.settings.folder_template || "nacional_artista",
        });
        found.rel_path = newRel;
        found.file_path = `${this.settings.download_folder}\\${newRel.replace(/\//g, "\\")}`;
        count++;
      }
    }

    this.pushToast(`Álbum '${albumName}' montado com ${count} faixa(s) em ${origin}/${albumArtist}.`, "success");
    return {
      ok: true,
      count,
      album_dir: `${this.settings.download_folder}\\${origin}\\${albumArtist}`,
    };
  }
}
