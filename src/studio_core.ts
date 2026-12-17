export interface QueueItem {
  item_id: string;
  index: number;
  title: string;
  uploader: string;
  artist?: string;
  category: string;
  selected: boolean;
  state: "pending" | "active" | "done" | "error";
  progress: number;
  status_text: string;
  in_history: boolean;
  saved_path?: string;
  rel_path?: string;
  folder_path?: string;
  is_instrumental?: boolean;
  composer?: string;
  format?: string;
  error_detail?: string;
}

export interface LibraryTrack {
  file_path: string;
  file_name: string;
  title: string;
  artist: string;
  album_artist: string;
  album: string;
  composer: string;
  year: string;
  orig_year: string;
  origin: "Nacional" | "Internacional";
  genre: string;
  isrc: string;
  bpm: string;
  key: string;
  format: string;
  bitrate_kbps: number;
  duration_sec: number;
  has_lrc: boolean;
  synced_lyrics: string;
  cover_url: string;
  cover_dims: string;
  cover_quality: "ok" | "non_square" | "missing";
  source_origin: "download" | "external";
  needs_review: boolean;
  exists: boolean;
  publisher?: string;
  copyright?: string;
  track_number?: string;
  disc_number?: string;
  encoder?: string;
  comment?: string;
  custom_txxx?: Array<{ desc: string; value: string }>;
  duplicate_flag?: {
    classification: "exact_duplicate" | "possible_duplicate" | "different_version";
    nuances: string[];
  } | null;
}

export const FOLDER_TEMPLATES: Record<string, string> = {
  nacional_artista: "[Nacional / Internacional] / Artista / Faixa",
  nacional_artista_album: "[Nacional / Internacional] / Artista / Álbum / Faixa",
  genre_artist_album: "Gênero / Artista / Álbum / Faixa",
  artist_only: "Artista / Faixa",
};

export const DSP_PRESETS: string[] = [
  "Original (Transparente)",
  "EBU R128 Streaming (-14.0 LUFS)",
  "Vinyl Mastering Warmth (-12.5 LUFS)",
  "Club / DJ Headroom (-9.5 LUFS)",
];

const NATIONAL_ARTISTS = [
  "legião urbana",
  "charlie brown jr",
  "racionais",
  "caetano veloso",
  "gilberto gil",
  "chico buarque",
  "djavan",
  "milton nascimento",
  "elis regina",
  "tim maia",
  "jorge ben",
  "seu jorge",
  "o rappa",
  "skank",
  "jota quest",
  "paralamas",
  "titãs",
  "marisa monte",
  "anitta",
  "alok",
  "natiruts",
  "criolo",
  "emicida",
];

export function inferOriginFromArtist(artist: string, title = ""): "Nacional" | "Internacional" {
  const combined = `${artist} ${title}`.toLowerCase();
  if (NATIONAL_ARTISTS.some((k) => combined.includes(k))) {
    return "Nacional";
  }
  if (/[ãõçáéíóúâêô]/i.test(combined)) {
    return "Nacional";
  }
  return "Internacional";
}

export function buildTargetRelativePath(
  templateKey: string,
  meta: {
    origin?: string;
    artist?: string;
    album?: string;
    title?: string;
    composer?: string;
    is_instrumental?: boolean;
    genre?: string;
  },
  ext = "mp3"
): string {
  const cleanExt = ext.replace(/^\./, "").toLowerCase() || "mp3";
  const artist = (meta.artist || "Artista Desconhecido").trim();
  const title = (meta.title || "Faixa Sem Título").trim();
  const album = (meta.album || "Singles").trim();
  const genre = (meta.genre || "Pop & Rock").trim();
  const origin = meta.origin || inferOriginFromArtist(artist, title);
  const fileLead = meta.is_instrumental && meta.composer ? `${meta.composer.trim()} - ${title}` : `${artist} - ${title}`;

  switch (templateKey) {
    case "nacional_artista_album":
      return `${origin}/${artist}/${album}/${fileLead}.${cleanExt}`;
    case "genre_artist_album":
      return `${genre}/${artist}/${album}/${fileLead}.${cleanExt}`;
    case "artist_only":
      return `${artist}/${fileLead}.${cleanExt}`;
    case "nacional_artista":
    default:
      return `${origin}/${artist}/${fileLead}.${cleanExt}`;
  }
}

export function parseOmniboxQuery(
  rawInput: string,
  existingLibrary: LibraryTrack[] = []
): {
  header_title: string;
  header_subtitle: string;
  items: QueueItem[];
} {
  const trimmed = (rawInput || "").trim();
  const isUrl = /^https?:\/\//i.test(trimmed);
  const isPlaylist = isUrl && /[?&]list=/i.test(trimmed);

  let artist = "Arctic Monkeys";
  let title = "Do I Wanna Know? (Official Master)";
  if (!isUrl && trimmed) {
    if (trimmed.includes(" - ") || trimmed.includes(" — ")) {
      const parts = trimmed.split(/\s+[-—]\s+/);
      artist = parts[0].trim() || artist;
      title = parts.slice(1).join(" - ").trim() || title;
    } else {
      title = trimmed;
      artist = inferOriginFromArtist("", trimmed) === "Nacional" ? "Legião Urbana" : "Daft Punk";
    }
  } else if (isUrl) {
    try {
      const u = new URL(trimmed);
      const v = u.searchParams.get("v");
      title = v ? `YouTube Studio Master (${v.slice(0, 6)})` : "YouTube Hi-Fi Session";
    } catch {
      title = "YouTube Hi-Fi Session";
    }
  }

  const baseCandidates = isPlaylist
    ? [
        { uploader: artist, title: `${title} — Faixa 01`, category: "Playlist" },
        { uploader: artist, title: `${title} — Faixa 02 (Acoustic Version)`, category: "Playlist" },
        { uploader: artist, title: `${title} — Faixa 03 (Remaster)`, category: "Playlist" },
      ]
    : [{ uploader: artist, title, category: isUrl ? "Vídeo Único" : "Singles" }];

  const items: QueueItem[] = baseCandidates.map((c, idx) => {
    const inHist = existingLibrary.some(
      (t) =>
        t.artist.toLowerCase() === c.uploader.toLowerCase() &&
        t.title.toLowerCase() === c.title.toLowerCase()
    );
    return {
      item_id: `q_${Date.now()}_${idx + 1}`,
      index: idx + 1,
      title: c.title,
      uploader: c.uploader,
      artist: c.uploader,
      category: c.category,
      selected: true,
      state: "pending",
      progress: 0,
      status_text: inHist ? "Já na biblioteca • pronto" : "Pronto para baixar",
      in_history: inHist,
      format: "MP3 320 kbps",
    };
  });

  return {
    header_title: isPlaylist ? `Playlist: ${artist}` : `${artist} — ${title}`,
    header_subtitle: isPlaylist
      ? `${items.length} faixas detectadas • Capas 1:1 & Letras .LRC`
      : "Faixa única detectada • Recorte de capa 1:1 (1000×1000) & EBU R128",
    items,
  };
}

export function parseLrcLines(rawLrc: string): Array<[number, string]> {
  if (!rawLrc || !rawLrc.trim()) return [];
  const result: Array<[number, string]> = [];
  const lines = rawLrc.split(/\r?\n/);
  const regex = /^\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)$/;
  for (const line of lines) {
    const m = line.trim().match(regex);
    if (!m) continue;
    const min = parseInt(m[1], 10);
    const sec = parseInt(m[2], 10);
    const fracRaw = m[3] || "0";
    const ms =
      fracRaw.length === 1
        ? parseInt(fracRaw, 10) * 100
        : fracRaw.length === 2
        ? parseInt(fracRaw, 10) * 10
        : parseInt(fracRaw, 10);
    const totalMs = (min * 60 + sec) * 1000 + ms;
    const text = m[4].trim();
    if (text) {
      result.push([totalMs, text]);
    }
  }
  return result.sort((a, b) => a[0] - b[0]);
}

export function generateSvgCoverDataUri(title: string, subtitle: string, _accentHex = "#FAFAFA"): string {
  const safeTitle = (title || "CENTRAL STUDIO").slice(0, 24).replace(/[<>&"]/g, "");
  const safeSub = (subtitle || "1000x1000 HI-FI EDITION").slice(0, 34).replace(/[<>&"]/g, "");
  const monoAccent = "#E4E4E7";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" viewBox="0 0 600 600">
    <defs>
      <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#09090B"/>
        <stop offset="52%" stop-color="#18181B"/>
        <stop offset="100%" stop-color="#09090B"/>
      </linearGradient>
      <radialGradient id="glow" cx="72%" cy="28%" r="65%">
        <stop offset="0%" stop-color="${monoAccent}" stop-opacity="0.22"/>
        <stop offset="55%" stop-color="${monoAccent}" stop-opacity="0.06"/>
        <stop offset="100%" stop-color="${monoAccent}" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="accentBar" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stop-color="#FFFFFF"/>
        <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.20"/>
      </linearGradient>
    </defs>
    <rect width="600" height="600" fill="url(#bg)"/>
    <rect width="600" height="600" fill="url(#glow)"/>
    <!-- Swiss Editorial Grid Frame -->
    <rect x="34" y="34" width="532" height="532" rx="12" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="1.5"/>
    <line x1="34" y1="410" x2="566" y2="410" stroke="rgba(255,255,255,0.10)" stroke-width="1"/>
    <!-- Top Archival Metadata Header -->
    <text x="62" y="76" fill="rgba(255,255,255,0.55)" font-family="monospace" font-weight="600" font-size="15" letter-spacing="3">CS // MASTER ARCHIVE 1:1</text>
    <circle cx="526" cy="70" r="5" fill="#FFFFFF"/>
    <!-- Architectural Acoustic Wave Sculpture -->
    <g transform="translate(62, 135)">
      <rect x="0" y="96" width="16" height="64" rx="8" fill="rgba(255,255,255,0.22)"/>
      <rect x="34" y="58" width="16" height="140" rx="8" fill="#A1A1AA" fill-opacity="0.75"/>
      <rect x="68" y="24" width="16" height="208" rx="8" fill="#FFFFFF"/>
      <rect x="102" y="46" width="16" height="164" rx="8" fill="#D4D4D8"/>
      <rect x="136" y="78" width="16" height="100" rx="8" fill="rgba(255,255,255,0.45)"/>
      <rect x="170" y="36" width="16" height="184" rx="8" fill="#E4E4E7" fill-opacity="0.88"/>
      <rect x="204" y="12" width="16" height="232" rx="8" fill="#FFFFFF"/>
      <rect x="238" y="54" width="16" height="148" rx="8" fill="#A1A1AA" fill-opacity="0.7"/>
      <rect x="272" y="88" width="16" height="80" rx="8" fill="rgba(255,255,255,0.3)"/>
      <circle cx="404" cy="126" r="68" fill="none" stroke="#FFFFFF" stroke-opacity="0.32" stroke-width="1.5"/>
      <circle cx="404" cy="126" r="42" fill="none" stroke="rgba(255,255,255,0.18)" stroke-width="1.5"/>
      <circle cx="404" cy="126" r="8" fill="#FFFFFF"/>
    </g>
    <!-- Bottom Sleeve Typography -->
    <rect x="62" y="440" width="68" height="3" rx="1.5" fill="url(#accentBar)"/>
    <text x="62" y="492" fill="#FFFFFF" font-family="sans-serif" font-weight="800" font-size="34" letter-spacing="-0.5">${safeTitle}</text>
    <text x="62" y="528" fill="rgba(255,255,255,0.72)" font-family="monospace" font-weight="600" font-size="16" letter-spacing="1.2">${safeSub}</text>
  </svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

export interface SphereHoverRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface SphereHoverGeometry {
  x: number;
  y: number;
  farthestRadius: number;
  diameter: number;
}

/**
 * Computes exact cursor-centered spherical gradient geometry inside a button.
 * The cursor (x, y) is always the exact origin of the sphere, and the diameter
 * scales to the farthest corner so the radial fade reaches pure white smoothly
 * across the entire button body regardless of entry edge.
 */
export function computeSphereHoverGeometry(
  clientX: number,
  clientY: number,
  rect: SphereHoverRect
): SphereHoverGeometry | null {
  if (!rect || rect.width <= 0 || rect.height <= 0) {
    return null;
  }
  const x = Math.max(0, Math.min(rect.width, clientX - rect.left));
  const y = Math.max(0, Math.min(rect.height, clientY - rect.top));
  const dx = Math.max(x, rect.width - x);
  const dy = Math.max(y, rect.height - y);
  const farthestRadius = Math.hypot(dx, dy);
  const diameter = Math.max(56, Math.ceil(farthestRadius * 2.36));
  return {
    x: Number(x.toFixed(1)),
    y: Number(y.toFixed(1)),
    farthestRadius: Number(farthestRadius.toFixed(2)),
    diameter,
  };
}

export interface SpringConfig {
  stiffness: number;
  damping: number;
  mass?: number;
  restDelta?: number;
}

export interface SpringState {
  value: number;
  velocity: number;
  done: boolean;
}

export const MOTION_SPRING_PRESETS: Record<string, SpringConfig> = {
  magnetic: { damping: 15, stiffness: 150, mass: 0.1, restDelta: 0.01 },
  tilt: { damping: 20, stiffness: 200, mass: 0.5, restDelta: 0.01 },
  scrollProgress: { stiffness: 100, damping: 30, mass: 1, restDelta: 0.001 },
  modalEnter: { stiffness: 300, damping: 30, mass: 1, restDelta: 0.01 },
};

/** Exact Exponential Out easing curve specified for Lenis smooth scroll */
export function lenisExpoOut(t: number): number {
  const clamped = Math.max(0, Math.min(1, t));
  return Math.min(1, 1.001 - Math.pow(2, -10 * clamped));
}

/** Deterministic damped harmonic spring integrator (semi-implicit Euler with sub-stepping for stability) */
export function stepSpringPhysics(
  state: { value: number; velocity: number },
  target: number,
  config: SpringConfig,
  dtSec: number
): SpringState {
  const mass = config.mass ?? 1;
  const restDelta = config.restDelta ?? 0.001;
  const clampedDt = Math.max(0.001, Math.min(0.05, dtSec));
  const subSteps = 4;
  const h = clampedDt / subSteps;

  let value = state.value;
  let velocity = state.velocity;

  for (let i = 0; i < subSteps; i++) {
    const force = -config.stiffness * (value - target) - config.damping * velocity;
    const accel = force / mass;
    velocity += accel * h;
    value += velocity * h;
  }

  const done = Math.abs(target - value) <= restDelta && Math.abs(velocity) <= restDelta * 10;
  if (done) {
    return { value: target, velocity: 0, done: true };
  }
  return { value, velocity, done: false };
}

/** Computes cursor magnetic offset from element center scaled by strength (0.2–0.4) */
export function computeMagneticOffset(
  clientX: number,
  clientY: number,
  rect: SphereHoverRect,
  strength = 0.28
): { x: number; y: number } {
  if (!rect || rect.width <= 0 || rect.height <= 0) return { x: 0, y: 0 };
  const middleX = clientX - (rect.left + rect.width / 2);
  const middleY = clientY - (rect.top + rect.height / 2);
  return {
    x: Number((middleX * strength).toFixed(2)),
    y: Number((middleY * strength).toFixed(2)),
  };
}

/** Computes normalized 3D tilt angles (-maxDeg..+maxDeg) and specular highlight position */
export function computeTiltAngles(
  clientX: number,
  clientY: number,
  rect: SphereHoverRect,
  maxDeg = 7
): { rotateX: number; rotateY: number; glareX: number; glareY: number } {
  if (!rect || rect.width <= 0 || rect.height <= 0) {
    return { rotateX: 0, rotateY: 0, glareX: 50, glareY: 50 };
  }
  const nx = Math.max(-0.5, Math.min(0.5, (clientX - rect.left) / rect.width - 0.5));
  const ny = Math.max(-0.5, Math.min(0.5, (clientY - rect.top) / rect.height - 0.5));
  return {
    rotateX: Number((-ny * 2 * maxDeg).toFixed(2)),
    rotateY: Number((nx * 2 * maxDeg).toFixed(2)),
    glareX: Number(((nx + 0.5) * 100).toFixed(1)),
    glareY: Number(((ny + 0.5) * 100).toFixed(1)),
  };
}

/** Determines whether a mobile vertical drag gesture should dismiss a ContentModal sheet */
export function shouldDismissDragSheet(offsetY: number, velocityY: number): boolean {
  return offsetY > 100 || velocityY > 200;
}

/** Computes contextual visibility for Floating CTA FAB (scrollY > 500) and BackToTop (near footer) */
export function computeFloatingControlVisibility(metrics: {
  scrollY: number;
  innerHeight: number;
  scrollHeight: number;
}): { showFab: boolean; showBackToTop: boolean } {
  const y = Math.max(0, Number(metrics.scrollY) || 0);
  const vh = Math.max(1, Number(metrics.innerHeight) || 0);
  const sh = Math.max(vh, Number(metrics.scrollHeight) || vh);
  const showFab = y > 500;
  const showBackToTop = sh > vh + 200 && y + vh >= sh - 150;
  return { showFab, showBackToTop };
}

export const APP_RELEASE_META = {
  version: "7.0.0",
  installerFile: "CentralStudioPro_7.0.0_Windows.zip",
  releasesUrl: "https://sfjgiuqydhfrwku0.public.blob.vercel-storage.com/CentralStudioPro_7.0.0_Windows.zip?download=1",
} as const;

export type ClientPlatform = "windows" | "ios" | "android" | "macos" | "linux" | "unknown";

export function detectClientPlatform(userAgent: string): ClientPlatform {
  const ua = (userAgent || "").toLowerCase();
  if (/iphone|ipad|ipod/.test(ua)) return "ios";
  if (ua.includes("android")) return "android";
  if (ua.includes("windows")) return "windows";
  if (ua.includes("mac os") || ua.includes("macintosh")) return "macos";
  if (ua.includes("linux")) return "linux";
  return "unknown";
}

export function getInstallStrategy(
  platform: ClientPlatform,
  opts: { hasDeferredPrompt: boolean; isStandalone: boolean }
): "already_installed" | "native_pwa_prompt" | "ios_share_sheet" | "windows_installer_or_pwa" | "browser_pwa_guide" {
  if (opts.isStandalone) return "already_installed";
  if (opts.hasDeferredPrompt) return "native_pwa_prompt";
  if (platform === "ios") return "ios_share_sheet";
  if (platform === "windows") return "windows_installer_or_pwa";
  return "browser_pwa_guide";
}

/* ==========================================================================
   WEB AUDIO SPECTRUM DSP (LOGARITHMIC BAND MAPPING + ATTACK/RELEASE SMOOTHING)
   ========================================================================== */

export interface SpectrumSmoothOptions {
  attackRate?: number;
  releaseRate?: number;
  peakFallRate?: number;
  spatialBlend?: number;
  floor?: number;
}

export interface SpectrumSmoothResult {
  bars: number[];
  peaks: number[];
  energy: number;
}

/**
 * Maps raw FFT magnitude bins (0..255 from AnalyserNode.getByteFrequencyData)
 * onto perceptually spaced logarithmic frequency bands (48 Hz .. 14.5 kHz)
 * with gentle acoustic tilt compensation for balanced visual energy.
 */
export function computeLogSpectrumBands(
  freqBins: ArrayLike<number>,
  barCount: number,
  sampleRate = 44100,
  fftSize = 256
): number[] {
  const count = Math.max(1, Math.floor(barCount));
  const binLen = freqBins ? freqBins.length : 0;
  if (binLen === 0) return new Array(count).fill(0);

  const nyquist = Math.max(4000, sampleRate / 2);
  const hzPerBin = nyquist / Math.max(1, fftSize / 2);
  const minHz = 48;
  const maxHz = Math.min(14500, nyquist * 0.92);
  const logRatio = Math.log(maxHz / minHz);

  const bands: number[] = new Array(count);
  for (let i = 0; i < count; i++) {
    const f0 = minHz * Math.exp((i / count) * logRatio);
    const f1 = minHz * Math.exp(((i + 1) / count) * logRatio);
    const b0 = Math.max(0, Math.min(binLen - 1, Math.floor(f0 / hzPerBin)));
    const b1 = Math.max(b0, Math.min(binLen - 1, Math.ceil(f1 / hzPerBin)));

    let peak = 0;
    let sum = 0;
    const span = b1 - b0 + 1;
    for (let b = b0; b <= b1; b++) {
      const v = Math.max(0, Math.min(255, Number(freqBins[b]) || 0)) / 255;
      sum += v;
      if (v > peak) peak = v;
    }
    const avg = sum / span;
    // Blend average + transient peak and apply subtle high-frequency tilt (+0% bass -> +26% air)
    const tilt = 1 + (i / Math.max(1, count - 1)) * 0.26;
    const curved = Math.pow(Math.min(1, (avg * 0.62 + peak * 0.38) * tilt), 0.92);
    bands[i] = Number(Math.max(0, Math.min(1, curved)).toFixed(4));
  }
  return bands;
}

/**
 * Smooths spectrum bars with fast exponential attack, silky release decay,
 * optional 3-tap spatial blending, and gravity-falling peak holds.
 */
export function smoothSpectrumBars(
  prevBars: ArrayLike<number>,
  prevPeaks: ArrayLike<number>,
  targetBars: ArrayLike<number>,
  dtSec: number,
  opts: SpectrumSmoothOptions = {}
): SpectrumSmoothResult {
  const count = targetBars.length;
  const dt = Math.max(0.001, Math.min(0.08, dtSec));
  const attackRate = opts.attackRate ?? 24;
  const releaseRate = opts.releaseRate ?? 7.5;
  const peakFallRate = opts.peakFallRate ?? 0.52;
  const spatialBlend = opts.spatialBlend ?? 0.14;
  const floor = opts.floor ?? 0.04;

  const attackAlpha = 1 - Math.exp(-attackRate * dt);
  const releaseAlpha = 1 - Math.exp(-releaseRate * dt);

  const raw: number[] = new Array(count);
  for (let i = 0; i < count; i++) {
    const prev = Math.max(0, Math.min(1, Number(prevBars[i]) || 0));
    const target = Math.max(floor, Math.min(1, Number(targetBars[i]) || 0));
    const alpha = target >= prev ? attackAlpha : releaseAlpha;
    raw[i] = prev + (target - prev) * alpha;
  }

  const bars: number[] = new Array(count);
  const peaks: number[] = new Array(count);
  let energySum = 0;

  for (let i = 0; i < count; i++) {
    const left = raw[Math.max(0, i - 1)];
    const center = raw[i];
    const right = raw[Math.min(count - 1, i + 1)];
    const smoothed =
      spatialBlend > 0 && count >= 3
        ? center * (1 - 2 * spatialBlend) + (left + right) * spatialBlend
        : center;
    const clamped = Math.max(floor, Math.min(1, smoothed));
    bars[i] = Number(clamped.toFixed(4));

    const prevPeak = Math.max(floor, Math.min(1, Number(prevPeaks[i]) || floor));
    const decayedPeak = Math.max(floor, prevPeak - peakFallRate * dt);
    peaks[i] = Number(Math.max(clamped, decayedPeak).toFixed(4));
    energySum += clamped;
  }

  return {
    bars,
    peaks,
    energy: count > 0 ? Number((energySum / count).toFixed(4)) : 0,
  };
}

/* ==========================================================================
   ID3v2.4 ADVANCED FRAME SCHEMA, VALIDATION & NORMALIZATION
   ========================================================================== */

export interface CustomId3Frame {
  desc: string;
  value: string;
}

export interface Id3v24FrameSpec {
  id: string;
  field: keyof LibraryTrack;
  label: string;
  group: "core" | "technical";
  placeholder: string;
}

export const ID3V24_FRAME_SPECS: readonly Id3v24FrameSpec[] = [
  { id: "TIT2", field: "title", label: "Título", group: "core", placeholder: "Título da faixa" },
  { id: "TPE1", field: "artist", label: "Artista", group: "core", placeholder: "Artista principal" },
  { id: "TPE2", field: "album_artist", label: "Artista do Álbum", group: "core", placeholder: "Artista do álbum" },
  { id: "TALB", field: "album", label: "Álbum", group: "core", placeholder: "Nome do álbum" },
  { id: "TCON", field: "genre", label: "Gênero", group: "core", placeholder: "Ex: MPB, Rock Nacional" },
  { id: "TDRC", field: "year", label: "Ano de Lançamento", group: "core", placeholder: "YYYY" },
  { id: "TCOM", field: "composer", label: "Compositor", group: "core", placeholder: "Nome do compositor" },
  { id: "TSRC", field: "isrc", label: "ISRC", group: "technical", placeholder: "Ex: BREMI8600001" },
  { id: "TBPM", field: "bpm", label: "BPM", group: "technical", placeholder: "Ex: 126" },
  { id: "TKEY", field: "key", label: "Tonalidade", group: "technical", placeholder: "Ex: Em (9A)" },
  { id: "TRCK", field: "track_number", label: "Faixa", group: "technical", placeholder: "Ex: 01/12" },
  { id: "TPOS", field: "disc_number", label: "Disco", group: "technical", placeholder: "Ex: 1/1" },
  { id: "TDOR", field: "orig_year", label: "Ano Original", group: "technical", placeholder: "YYYY" },
  { id: "TPUB", field: "publisher", label: "Selo / Gravadora", group: "technical", placeholder: "Ex: EMI-Odeon" },
  { id: "TCOP", field: "copyright", label: "Copyright", group: "technical", placeholder: "Ex: ℗ 1986 EMI" },
  { id: "TENC", field: "encoder", label: "Codificador", group: "technical", placeholder: "Ex: LAME 3.100" },
  { id: "COMM", field: "comment", label: "Nota Arquivística", group: "technical", placeholder: "Observações do master" },
] as const;

export interface Id3v24ValidationResult {
  ok: boolean;
  normalized: string;
  error?: string;
}

export function validateId3v24Frame(frameId: string, rawValue: string): Id3v24ValidationResult {
  const id = (frameId || "").trim().toUpperCase();
  const value = (rawValue || "").trim();

  if (!value) {
    if (id === "TIT2" || id === "TPE1") {
      return { ok: false, normalized: "", error: `${id}: campo obrigatório.` };
    }
    return { ok: true, normalized: "" };
  }

  switch (id) {
    case "TSRC": {
      const compact = value.replace(/[-\s]/g, "").toUpperCase();
      if (!/^[A-Z]{2}[A-Z0-9]{3}\d{7}$/.test(compact)) {
        return {
          ok: false,
          normalized: compact,
          error: "ISRC deve seguir 12 caracteres (ex: BREMI8600001).",
        };
      }
      return { ok: true, normalized: compact };
    }
    case "TBPM": {
      const num = Number(value);
      if (!Number.isFinite(num) || num < 20 || num > 320) {
        return {
          ok: false,
          normalized: value,
          error: "BPM deve ser um número entre 20 e 320.",
        };
      }
      return { ok: true, normalized: String(Math.round(num)) };
    }
    case "TDRC":
    case "TDOR": {
      if (!/^\d{4}(-\d{2}(-\d{2})?)?$/.test(value)) {
        return {
          ok: false,
          normalized: value,
          error: "Use ano YYYY ou data ISO YYYY-MM-DD.",
        };
      }
      return { ok: true, normalized: value };
    }
    case "TRCK":
    case "TPOS": {
      if (!/^\d{1,3}(\/\d{1,3})?$/.test(value)) {
        return {
          ok: false,
          normalized: value,
          error: "Use formato numérico N ou N/Total (ex: 06/12).",
        };
      }
      return { ok: true, normalized: value };
    }
    default:
      return { ok: true, normalized: value };
  }
}

export interface NormalizedId3v24Summary {
  standard: "ID3v2.4";
  frames: Array<{
    id: string;
    field: keyof LibraryTrack;
    label: string;
    group: "core" | "technical";
    value: string;
    placeholder: string;
  }>;
  customTxxx: CustomId3Frame[];
  populatedCount: number;
}

export function normalizeId3v24TrackFields(track: Partial<LibraryTrack> | null | undefined): NormalizedId3v24Summary {
  const safe = track || {};
  const frames = ID3V24_FRAME_SPECS.map((spec) => {
    const raw = safe[spec.field];
    const value = typeof raw === "string" ? raw : raw != null ? String(raw) : "";
    return {
      id: spec.id,
      field: spec.field,
      label: spec.label,
      group: spec.group,
      value,
      placeholder: spec.placeholder,
    };
  });

  const customTxxx: CustomId3Frame[] = Array.isArray(safe.custom_txxx)
    ? safe.custom_txxx
        .filter((f): f is CustomId3Frame => Boolean(f && String(f.desc || "").trim()))
        .map((f) => ({
          desc: String(f.desc).trim().toUpperCase().replace(/\s+/g, "_"),
          value: String(f.value ?? "").trim(),
        }))
    : [];

  const populatedFrames = frames.filter((f) => f.value.trim().length > 0).length;
  const binaryBonus = (safe.cover_dims ? 1 : 0) + (safe.has_lrc ? 1 : 0);

  return {
    standard: "ID3v2.4",
    frames,
    customTxxx,
    populatedCount: populatedFrames + customTxxx.length + binaryBonus,
  };
}

/* ==========================================================================
   M3U & PLS FILTERED PLAYLIST EXPORT GENERATORS
   ========================================================================== */

function stripControlLineBreaks(input: string): string {
  return String(input || "")
    .replace(/[\r\n]+/g, " ")
    .trim();
}

export function buildPlaylistFilename(format: "m3u" | "pls", filterSummary = ""): string {
  const ext = format === "pls" ? "pls" : "m3u";
  const slug = String(filterSummary || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);
  return `central-studio-${slug || "biblioteca"}.${ext}`;
}

export function generateM3uPlaylist(
  tracks: Array<Partial<LibraryTrack>>,
  options: { playlistName?: string } = {}
): string {
  const lines: string[] = ["#EXTM3U"];
  const safeName = stripControlLineBreaks(options.playlistName || "");
  if (safeName) {
    lines.push(`#PLAYLIST:${safeName}`);
  }
  for (const track of tracks || []) {
    const location = stripControlLineBreaks(track.file_path || track.file_name || "");
    if (!location) continue;
    const rawDur = Number(track.duration_sec);
    const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.round(rawDur) : -1;
    const artist = stripControlLineBreaks(track.artist || "Artista Desconhecido");
    const title = stripControlLineBreaks(track.title || track.file_name || "Faixa");
    lines.push(`#EXTINF:${dur},${artist} - ${title}`);
    lines.push(location);
  }
  return `${lines.join("\n")}\n`;
}

export function generatePlsPlaylist(
  tracks: Array<Partial<LibraryTrack>>
): string {
  const validTracks = (tracks || []).filter((t) =>
    Boolean(stripControlLineBreaks(t.file_path || t.file_name || ""))
  );
  const lines: string[] = ["[playlist]"];
  validTracks.forEach((track, idx) => {
    const n = idx + 1;
    const location = stripControlLineBreaks(track.file_path || track.file_name || "");
    const rawDur = Number(track.duration_sec);
    const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.round(rawDur) : -1;
    const artist = stripControlLineBreaks(track.artist || "Artista Desconhecido");
    const title = stripControlLineBreaks(track.title || track.file_name || "Faixa");
    lines.push(`File${n}=${location}`);
    lines.push(`Title${n}=${artist} - ${title}`);
    lines.push(`Length${n}=${dur}`);
  });
  lines.push(`NumberOfEntries=${validTracks.length}`);
  lines.push("Version=2");
  return `${lines.join("\n")}\n`;
}


