export type QueueMediaType = "audio" | "video";
export type QueueItemState = "pending" | "active" | "paused" | "done" | "error";

export interface QueueItem {
  item_id: string;
  index: number;
  title: string;
  uploader: string;
  artist?: string;
  category: string;
  selected: boolean;
  state: QueueItemState;
  progress: number;
  status_text: string;
  in_history: boolean;
  media_type?: QueueMediaType;
  total_bytes?: number;
  downloaded_bytes?: number;
  speed_bps?: number;
  eta_seconds?: number | null;
  paused?: boolean;
  stage_label?: string;
  saved_path?: string;
  rel_path?: string;
  folder_path?: string;
  is_instrumental?: boolean;
  composer?: string;
  format?: string;
  error_detail?: string;
  cover_url?: string;
}

export interface MediaProfileSpec {
  mediaType: QueueMediaType;
  ext: string;
  formatLabel: string;
  estimatedBytes: number;
  targetSpeedBps: number;
}

export function resolveMediaProfile(downloadMode = "musica", quality = ""): MediaProfileSpec {
  const mode = String(downloadMode || "musica").toLowerCase();
  const qUpper = String(quality || "").toUpperCase();

  if (mode === "video" || qUpper.includes("1080P") || qUpper.includes("4K") || qUpper.includes("720P") || qUpper.includes("MP4")) {
    if (qUpper.includes("4K") || qUpper.includes("2160")) {
      return {
        mediaType: "video",
        ext: "mp4",
        formatLabel: "MP4 4K UHD",
        estimatedBytes: Math.round(142 * 1024 * 1024),
        targetSpeedBps: Math.round(22 * 1024 * 1024),
      };
    }
    if (qUpper.includes("720")) {
      return {
        mediaType: "video",
        ext: "mp4",
        formatLabel: "MP4 720p HD",
        estimatedBytes: Math.round(44 * 1024 * 1024),
        targetSpeedBps: Math.round(11.5 * 1024 * 1024),
      };
    }
    return {
      mediaType: "video",
      ext: "mp4",
      formatLabel: "MP4 1080p Full HD",
      estimatedBytes: Math.round(78 * 1024 * 1024),
      targetSpeedBps: Math.round(15.2 * 1024 * 1024),
    };
  }

  if (qUpper.includes("FLAC")) {
    return {
      mediaType: "audio",
      ext: "flac",
      formatLabel: "FLAC Lossless",
      estimatedBytes: Math.round(32 * 1024 * 1024),
      targetSpeedBps: Math.round(7.4 * 1024 * 1024),
    };
  }
  if (qUpper.includes("M4A") || qUpper.includes("AAC")) {
    return {
      mediaType: "audio",
      ext: "m4a",
      formatLabel: "M4A AAC 256 kbps",
      estimatedBytes: Math.round(8.4 * 1024 * 1024),
      targetSpeedBps: Math.round(3.1 * 1024 * 1024),
    };
  }
  if (qUpper.includes("OPUS")) {
    return {
      mediaType: "audio",
      ext: "opus",
      formatLabel: "OPUS 160 kbps",
      estimatedBytes: Math.round(5.6 * 1024 * 1024),
      targetSpeedBps: Math.round(2.6 * 1024 * 1024),
    };
  }
  return {
    mediaType: "audio",
    ext: "mp3",
    formatLabel: "MP3 320 kbps",
    estimatedBytes: Math.round(9.8 * 1024 * 1024),
    targetSpeedBps: Math.round(3.4 * 1024 * 1024),
  };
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
  existingLibrary: LibraryTrack[] = [],
  options: { downloadMode?: string; quality?: string } = {}
): {
  header_title: string;
  header_subtitle: string;
  items: QueueItem[];
} {
  const trimmed = (rawInput || "").trim();
  const isUrl = /^https?:\/\//i.test(trimmed);
  const isPlaylist = isUrl && /[?&]list=/i.test(trimmed);
  const profile = resolveMediaProfile(options.downloadMode || "musica", options.quality || "");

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
    : [{ uploader: artist, title, category: profile.mediaType === "video" || isUrl ? "Vídeo Único" : "Singles" }];

  const items: QueueItem[] = baseCandidates.map((c, idx) => {
    const matchedTrack = existingLibrary.find(
      (t) =>
        t.artist.toLowerCase() === c.uploader.toLowerCase() &&
        t.title.toLowerCase() === c.title.toLowerCase()
    );
    const inHist = Boolean(matchedTrack);
    const coverUrl =
      matchedTrack?.cover_url ||
      generateSvgCoverDataUri(c.title.toUpperCase(), `${c.uploader.toUpperCase()} • 1:1`, "#0D4E5E");
    const sizeScale = 0.88 + ((idx * 17) % 5) * 0.08;
    const totalBytes = Math.round(profile.estimatedBytes * sizeScale);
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
      status_text: inHist ? "Já na biblioteca · pronto" : "Na fila · pronto",
      in_history: inHist,
      media_type: profile.mediaType,
      total_bytes: totalBytes,
      downloaded_bytes: 0,
      speed_bps: 0,
      eta_seconds: null,
      paused: false,
      stage_label: profile.mediaType === "video" ? "Vídeo na fila" : "Áudio na fila",
      format: profile.formatLabel,
      cover_url: coverUrl,
    };
  });

  return {
    header_title: isPlaylist ? `Playlist: ${artist}` : `${artist} — ${title}`,
    header_subtitle: isPlaylist
      ? `${items.length} itens detectados · ${profile.formatLabel} · Capas 1:1 & .LRC`
      : `${profile.mediaType === "video" ? "Vídeo" : "Faixa"} detectado · ${profile.formatLabel} · Capa 1:1`,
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

export function generateSvgCoverDataUri(title: string, subtitle: string, accentHex = "#2FA39A"): string {
  const safeTitle = (title || "CENTRAL STUDIO").slice(0, 24).replace(/[<>&"]/g, "");
  const safeSub = (subtitle || "1000x1000 HI-FI EDITION").slice(0, 34).replace(/[<>&"]/g, "");
  const glowAccent = accentHex && /^#[0-9A-Fa-f]{6}$/.test(accentHex) ? accentHex : "#67C4BA";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" viewBox="0 0 600 600">
    <defs>
      <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#062321"/>
        <stop offset="50%" stop-color="#0B3B2E"/>
        <stop offset="100%" stop-color="#0D4E5E"/>
      </linearGradient>
      <radialGradient id="glow" cx="72%" cy="28%" r="65%">
        <stop offset="0%" stop-color="#67C4BA" stop-opacity="0.34"/>
        <stop offset="55%" stop-color="${glowAccent}" stop-opacity="0.16"/>
        <stop offset="100%" stop-color="#062321" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="accentBar" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stop-color="#67C4BA"/>
        <stop offset="55%" stop-color="#2FA39A"/>
        <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.35"/>
      </linearGradient>
    </defs>
    <rect width="600" height="600" fill="url(#bg)"/>
    <rect width="600" height="600" fill="url(#glow)"/>
    <!-- Swiss Editorial Grid Frame -->
    <rect x="34" y="34" width="532" height="532" rx="12" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="1.5"/>
    <line x1="34" y1="410" x2="566" y2="410" stroke="rgba(255,255,255,0.12)" stroke-width="1"/>
    <!-- Top Archival Metadata Header -->
    <text x="62" y="76" fill="rgba(255,255,255,0.68)" font-family="monospace" font-weight="600" font-size="15" letter-spacing="3">CS // MASTER ARCHIVE 1:1</text>
    <circle cx="526" cy="70" r="5" fill="#67C4BA"/>
    <!-- Architectural Acoustic Wave Sculpture -->
    <g transform="translate(62, 135)">
      <rect x="0" y="96" width="16" height="64" rx="8" fill="rgba(103,196,186,0.36)"/>
      <rect x="34" y="58" width="16" height="140" rx="8" fill="#67C4BA" fill-opacity="0.82"/>
      <rect x="68" y="24" width="16" height="208" rx="8" fill="#FFFFFF"/>
      <rect x="102" y="46" width="16" height="164" rx="8" fill="#2FA39A"/>
      <rect x="136" y="78" width="16" height="100" rx="8" fill="rgba(255,255,255,0.52)"/>
      <rect x="170" y="36" width="16" height="184" rx="8" fill="#67C4BA" fill-opacity="0.90"/>
      <rect x="204" y="12" width="16" height="232" rx="8" fill="#FFFFFF"/>
      <rect x="238" y="54" width="16" height="148" rx="8" fill="#2FA39A" fill-opacity="0.8"/>
      <rect x="272" y="88" width="16" height="80" rx="8" fill="rgba(255,255,255,0.38)"/>
      <circle cx="404" cy="126" r="68" fill="none" stroke="#67C4BA" stroke-opacity="0.45" stroke-width="1.5"/>
      <circle cx="404" cy="126" r="42" fill="none" stroke="rgba(255,255,255,0.22)" stroke-width="1.5"/>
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
  navGlider: { stiffness: 620, damping: 48, mass: 0.52, restDelta: 0.08 },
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

export interface CoverTiltResult {
  rotateX: number;
  rotateY: number;
  scale: number;
  glareX: number;
  glareY: number;
  glareOpacity: number;
  depthZ: number;
}

/**
 * Pure 3D perspective album cover tilt calculator with clamped pointer normalization,
 * depth lift, and specular sheen coordinates.
 */
export function computeCoverTiltTransform(
  clientX: number,
  clientY: number,
  rect: SphereHoverRect,
  options: { maxDeg?: number; hoverScale?: number; depthZ?: number } = {}
): CoverTiltResult {
  if (!rect || rect.width <= 0 || rect.height <= 0) {
    return { rotateX: 0, rotateY: 0, scale: 1, glareX: 50, glareY: 50, glareOpacity: 0, depthZ: 0 };
  }
  const maxDeg = Math.max(2, Math.min(18, options.maxDeg ?? 12));
  const hoverScale = Math.max(1, Math.min(1.12, options.hoverScale ?? 1.04));
  const depthZ = Math.max(0, Math.min(32, options.depthZ ?? 18));
  const angles = computeTiltAngles(clientX, clientY, rect, maxDeg);
  const radialDistance = Math.min(
    1,
    Math.hypot((angles.glareX - 50) / 50, (angles.glareY - 50) / 50)
  );
  const glareOpacity = Number((0.18 + radialDistance * 0.24).toFixed(3));
  return {
    rotateX: angles.rotateX,
    rotateY: angles.rotateY,
    scale: hoverScale,
    glareX: angles.glareX,
    glareY: angles.glareY,
    glareOpacity,
    depthZ,
  };
}

export type ResponsiveBreakpointTier =
  | "mobile-sm"
  | "mobile-lg"
  | "tablet"
  | "desktop"
  | "ultrawide";

/** Classifies viewport width against the Master Responsive Design breakpoint matrix */
export function classifyResponsiveTier(viewportWidth: number): ResponsiveBreakpointTier {
  const w = Number.isFinite(viewportWidth) ? Math.max(0, viewportWidth) : 375;
  if (w <= 375) return "mobile-sm";
  if (w <= 430) return "mobile-lg";
  if (w <= 1024) return "tablet";
  if (w <= 1440) return "desktop";
  return "ultrawide";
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

export interface SmartNavbarInput {
  scrollY: number;
  lastScrollY: number;
  currentlyVisible: boolean;
  deltaThreshold?: number;
  hideAfterY?: number;
  elevateAfterY?: number;
  pointerY?: number | null;
  proximityZone?: number;
  menuOpen?: boolean;
}

export interface SmartNavbarOutput {
  visible: boolean;
  elevated: boolean;
  nextLastScrollY: number;
}

/**
 * Pure Smart Auto-Hiding Navbar state machine:
 * - Visible & flush (not elevated) at y <= 12
 * - Ignores micro-jitter smaller than deltaThreshold (iOS bounce protection)
 * - Hides on downward scroll past hideAfterY unless mobile drawer is open
 * - Reveals immediately on upward scroll or top-edge mouse proximity with elevation shadow
 */
export function computeSmartNavbarState(input: SmartNavbarInput): SmartNavbarOutput {
  const y = Math.max(0, Number(input.scrollY) || 0);
  const prevY = Math.max(0, Number(input.lastScrollY) || 0);
  const threshold = Math.max(1, input.deltaThreshold ?? 8);
  const hideAfterY = Math.max(40, input.hideAfterY ?? 96);
  const elevateAfterY = Math.max(4, input.elevateAfterY ?? 18);
  const proximityZone = Math.max(0, input.proximityZone ?? 80);
  const elevated = y > elevateAfterY;

  if (input.menuOpen || y <= 12) {
    return { visible: true, elevated, nextLastScrollY: y };
  }

  if (input.pointerY != null && input.pointerY >= 0 && input.pointerY <= proximityZone) {
    return { visible: true, elevated, nextLastScrollY: y };
  }

  const delta = y - prevY;
  if (Math.abs(delta) < threshold) {
    return { visible: input.currentlyVisible, elevated, nextLastScrollY: prevY };
  }

  if (delta > 0 && y > hideAfterY) {
    return { visible: false, elevated, nextLastScrollY: y };
  }

  if (delta < 0) {
    return { visible: true, elevated, nextLastScrollY: y };
  }

  return { visible: input.currentlyVisible, elevated, nextLastScrollY: y };
}

/**
 * Returns the exact Cinema-style progressive lateral margin (in px) and max rail width (2560px)
 * matching px-3 sm:px-4 md:px-5 lg:px-6 xl:px-7 2xl:px-8 3xl:px-10.
 */
export function resolveCinemaContainerPadding(viewportWidth: number): {
  paddingPx: number;
  maxWidthPx: number;
  breakpoint: "base" | "sm" | "md" | "lg" | "xl" | "2xl" | "3xl" | "4xl";
} {
  const w = Number.isFinite(viewportWidth) ? Math.max(0, viewportWidth) : 375;
  const maxWidthPx = 2560;
  if (w >= 2560) return { paddingPx: 40, maxWidthPx, breakpoint: "4xl" };
  if (w >= 1920) return { paddingPx: 40, maxWidthPx, breakpoint: "3xl" };
  if (w >= 1536) return { paddingPx: 32, maxWidthPx, breakpoint: "2xl" };
  if (w >= 1280) return { paddingPx: 28, maxWidthPx, breakpoint: "xl" };
  if (w >= 1024) return { paddingPx: 24, maxWidthPx, breakpoint: "lg" };
  if (w >= 768) return { paddingPx: 20, maxWidthPx, breakpoint: "md" };
  if (w >= 640) return { paddingPx: 16, maxWidthPx, breakpoint: "sm" };
  return { paddingPx: 12, maxWidthPx, breakpoint: "base" };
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

/* ==========================================================================
   REAL-TIME AUDIO & VIDEO DOWNLOAD QUEUE TELEMETRY & SCHEDULER
   ========================================================================== */

export function formatTransferSpeed(bytesPerSec: number): string {
  const bps = Number(bytesPerSec);
  if (!Number.isFinite(bps) || bps <= 0) return "0 B/s";
  if (bps < 1024) return `${Math.round(bps)} B/s`;
  if (bps < 1024 * 1024) {
    const kbps = bps / 1024;
    return `${kbps >= 100 ? Math.round(kbps) : kbps.toFixed(1)} KB/s`;
  }
  const mbps = bps / (1024 * 1024);
  return `${mbps >= 100 ? mbps.toFixed(0) : mbps.toFixed(1)} MB/s`;
}

export function formatByteSize(bytes: number): string {
  const b = Number(bytes);
  if (!Number.isFinite(b) || b <= 0) return "0.0 MB";
  if (b >= 1024 * 1024 * 1024) return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
  if (b >= 1024) return `${Math.round(b / 1024)} KB`;
  return `${Math.round(b)} B`;
}

export function formatEtaClock(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "--:--";
  const rounded = Math.ceil(seconds);
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function estimateQueueEtaSeconds(remainingBytes: number, speedBps: number): number | null {
  if (!Number.isFinite(remainingBytes) || remainingBytes <= 0) return 0;
  if (!Number.isFinite(speedBps) || speedBps <= 0) return null;
  return Math.max(1, Math.ceil(remainingBytes / speedBps));
}

export interface QueueMetricsSummary {
  progress: number;
  speedBps: number;
  speedLabel: string;
  etaSeconds: number | null;
  etaLabel: string;
  downloadedBytes: number;
  totalBytes: number;
  activeCount: number;
  pausedCount: number;
  pendingCount: number;
  doneCount: number;
  errorCount: number;
  audioCount: number;
  videoCount: number;
  isPaused: boolean;
}

export function summarizeQueueMetrics(items: QueueItem[], globalPaused = false): QueueMetricsSummary {
  const list = Array.isArray(items) ? items : [];
  let downloadedBytes = 0;
  let totalBytes = 0;
  let speedBps = 0;
  let activeCount = 0;
  let pausedCount = 0;
  let pendingCount = 0;
  let doneCount = 0;
  let errorCount = 0;
  let audioCount = 0;
  let videoCount = 0;

  for (const it of list) {
    const mediaType: QueueMediaType =
      it.media_type === "video" ||
      String(it.format || "").toUpperCase().includes("MP4") ||
      it.category === "Vídeo Único"
        ? "video"
        : "audio";
    if (mediaType === "video") videoCount += 1;
    else audioCount += 1;

    if (it.state === "done") doneCount += 1;
    else if (it.state === "error") errorCount += 1;
    else if (it.state === "paused" || (it.state === "active" && (globalPaused || it.paused))) pausedCount += 1;
    else if (it.state === "active") activeCount += 1;
    else pendingCount += 1;

    if (it.selected || it.state === "done" || it.state === "active" || it.state === "paused") {
      const estTotal = Math.max(1, Number(it.total_bytes) || (mediaType === "video" ? 78 * 1024 * 1024 : 9.8 * 1024 * 1024));
      const dl = it.state === "done"
        ? estTotal
        : Math.min(estTotal, Math.max(0, Number(it.downloaded_bytes) || Math.round(estTotal * (Number(it.progress) || 0))));
      totalBytes += estTotal;
      downloadedBytes += dl;
    }

    if (!globalPaused && it.state === "active" && !it.paused) {
      speedBps += Math.max(0, Number(it.speed_bps) || 0);
    }
  }

  const progress = totalBytes > 0 ? Math.min(1, Math.max(0, downloadedBytes / totalBytes)) : 0;
  const remainingBytes = Math.max(0, totalBytes - downloadedBytes);
  const etaSeconds = globalPaused ? null : estimateQueueEtaSeconds(remainingBytes, speedBps);

  return {
    progress,
    speedBps,
    speedLabel: globalPaused ? "0 B/s" : formatTransferSpeed(speedBps),
    etaSeconds,
    etaLabel: globalPaused ? "Pausado" : formatEtaClock(etaSeconds),
    downloadedBytes,
    totalBytes,
    activeCount,
    pausedCount,
    pendingCount,
    doneCount,
    errorCount,
    audioCount,
    videoCount,
    isPaused: Boolean(globalPaused),
  };
}

export interface QueueStepResult {
  items: QueueItem[];
  summary: QueueMetricsSummary;
  newlyCompletedIds: string[];
  allFinished: boolean;
}

export function stepQueueItemsProgress(
  items: QueueItem[],
  options: {
    parallelWorkers?: number;
    dtSeconds?: number;
    tickSeed?: number;
    globalPaused?: boolean;
    baseSpeedMultiplier?: number;
  } = {}
): QueueStepResult {
  const parallelWorkers = Math.max(1, Math.min(6, Math.round(options.parallelWorkers ?? 2)));
  const dtSeconds = Math.max(0.05, Math.min(2, Number(options.dtSeconds ?? 0.25)));
  const tickSeed = Number(options.tickSeed ?? 0);
  const globalPaused = Boolean(options.globalPaused);
  const speedMult = Number(options.baseSpeedMultiplier ?? 1);
  const newlyCompletedIds: string[] = [];

  const nextItems: QueueItem[] = (items || []).map((orig) => ({ ...orig }));

  if (globalPaused) {
    for (const it of nextItems) {
      if (it.state === "active" || it.state === "paused") {
        it.state = "paused";
        it.speed_bps = 0;
        it.eta_seconds = null;
        it.stage_label = "Pausado";
        it.status_text = `Pausado em ${Math.round((it.progress || 0) * 100)}%`;
      }
    }
    const summary = summarizeQueueMetrics(nextItems, true);
    return { items: nextItems, summary, newlyCompletedIds, allFinished: false };
  }

  // Resume globally unpaused items unless individually paused
  for (const it of nextItems) {
    if (it.state === "paused" && !it.paused) {
      it.state = "active";
    }
  }

  let runningSlots = nextItems.filter((it) => it.state === "active" && !it.paused).length;
  for (const it of nextItems) {
    if (runningSlots >= parallelWorkers) break;
    if (it.selected && it.state === "pending" && !it.paused) {
      it.state = "active";
      runningSlots += 1;
    }
  }

  for (let i = 0; i < nextItems.length; i++) {
    const it = nextItems[i];
    const isVideo =
      it.media_type === "video" ||
      String(it.format || "").toUpperCase().includes("MP4") ||
      it.category === "Vídeo Único";
    it.media_type = isVideo ? "video" : "audio";
    const profile = resolveMediaProfile(isVideo ? "video" : "musica", it.format || "");
    const totalBytes = Math.max(1024, Number(it.total_bytes) || profile.estimatedBytes);
    it.total_bytes = totalBytes;

    if (it.paused && (it.state === "active" || it.state === "paused")) {
      it.state = "paused";
      it.speed_bps = 0;
      it.eta_seconds = null;
      it.stage_label = "Pausado";
      it.status_text = `Pausado em ${Math.round((it.progress || 0) * 100)}%`;
      continue;
    }

    if (it.state !== "active") {
      if (it.state === "done") {
        it.progress = 1;
        it.downloaded_bytes = totalBytes;
        it.speed_bps = 0;
        it.eta_seconds = 0;
      }
      continue;
    }

    const wave = 0.84 + 0.32 * (0.5 + 0.5 * Math.sin(tickSeed * 0.75 + i * 1.4));
    const instSpeed = Math.max(128 * 1024, Math.round(profile.targetSpeedBps * wave * speedMult));
    const prevBytes = Math.max(0, Number(it.downloaded_bytes) || Math.round(totalBytes * (Number(it.progress) || 0)));
    const nextBytes = Math.min(totalBytes, prevBytes + Math.round(instSpeed * dtSeconds));
    const progress = Math.min(1, nextBytes / totalBytes);

    it.downloaded_bytes = nextBytes;
    it.progress = progress;

    if (nextBytes >= totalBytes) {
      it.state = "done";
      it.progress = 1;
      it.downloaded_bytes = totalBytes;
      it.speed_bps = 0;
      it.eta_seconds = 0;
      it.paused = false;
      it.stage_label = "Concluído";
      it.status_text = "Concluído";
      newlyCompletedIds.push(it.item_id);
    } else {
      it.speed_bps = instSpeed;
      it.eta_seconds = estimateQueueEtaSeconds(totalBytes - nextBytes, instSpeed);
      if (progress < 0.72) {
        it.stage_label = isVideo ? "Baixando vídeo + áudio" : "Baixando áudio";
      } else if (progress < 0.91) {
        it.stage_label = isVideo ? "Muxing MP4 H.264" : "Normalizando -14 LUFS";
      } else {
        it.stage_label = "Capa 1:1 & tags";
      }
      it.status_text = `${it.stage_label} · ${formatTransferSpeed(instSpeed)}`;
    }
  }

  // Promote waiting items if a slot freed up on completion
  let activeNow = nextItems.filter((it) => it.state === "active" && !it.paused).length;
  for (const it of nextItems) {
    if (activeNow >= parallelWorkers) break;
    if (it.selected && it.state === "pending" && !it.paused) {
      it.state = "active";
      it.stage_label = it.media_type === "video" ? "Iniciando vídeo" : "Iniciando áudio";
      it.status_text = it.stage_label;
      activeNow += 1;
    }
  }

  const remainingSelected = nextItems.some(
    (it) => it.selected && (it.state === "pending" || it.state === "active" || it.state === "paused")
  );
  const summary = summarizeQueueMetrics(nextItems, false);
  return {
    items: nextItems,
    summary,
    newlyCompletedIds,
    allFinished: !remainingSelected,
  };
}

export const STUDIO_VIEW_ORDER = ["home", "library", "playlists", "manager", "settings"] as const;

export type ViewTransitionDirection = "forward" | "backward" | "none";

/** Computes deterministic horizontal transition direction across primary studio views */
export function computeViewTransitionDirection(
  prevView: string | null | undefined,
  nextView: string | null | undefined,
  order: readonly string[] = STUDIO_VIEW_ORDER
): ViewTransitionDirection {
  if (!prevView || !nextView || prevView === nextView) return "none";
  const prevIdx = order.indexOf(prevView);
  const nextIdx = order.indexOf(nextView);
  if (prevIdx < 0 || nextIdx < 0) return "none";
  if (nextIdx > prevIdx) return "forward";
  if (nextIdx < prevIdx) return "backward";
  return "none";
}

export interface NavGliderTarget {
  x: number;
  width: number;
  height: number;
}

/** Computes GPU translate3d offset & capsule width for sliding active nav glider */
export function computeNavGliderTarget(
  itemRect: { left: number; width: number; height?: number } | null | undefined,
  containerRect: { left: number; width: number } | null | undefined
): NavGliderTarget | null {
  if (!itemRect || !containerRect) return null;
  if (!(itemRect.width > 0) || !(containerRect.width > 0)) return null;
  const x = Math.max(0, Number((itemRect.left - containerRect.left).toFixed(2)));
  const width = Math.max(0, Number(Math.min(itemRect.width, containerRect.width - x).toFixed(2)));
  const height = itemRect.height && itemRect.height > 0 ? Number(itemRect.height.toFixed(2)) : 0;
  return { x, width, height };
}

export interface CapsuleGliderBounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * Computes exact 2D (x, y, width, height) spring glider bounds relative to a
 * container element, supporting both single-row segmented controls and wrapping
 * multi-row pill strips on narrow mobile screens.
 */
export function computeCapsuleGliderBounds(
  itemBox: { offsetLeft: number; offsetTop: number; offsetWidth: number; offsetHeight: number } | null | undefined,
  containerBox?: { clientLeft?: number; clientTop?: number } | null | undefined
): CapsuleGliderBounds | null {
  if (!itemBox || !(itemBox.offsetWidth > 0) || !(itemBox.offsetHeight > 0)) return null;
  const borderLeft = containerBox?.clientLeft ?? 0;
  const borderTop = containerBox?.clientTop ?? 0;
  return {
    x: Number(Math.max(0, itemBox.offsetLeft - borderLeft).toFixed(2)),
    y: Number(Math.max(0, itemBox.offsetTop - borderTop).toFixed(2)),
    width: Number(itemBox.offsetWidth.toFixed(2)),
    height: Number(itemBox.offsetHeight.toFixed(2)),
  };
}

/**
 * Computes bounded stagger delays (in seconds) so large grids never create a
 * sluggish animation tail while small batches feel crisp and rhythmic.
 */
export function computeBoundedStaggerDelays(
  count: number,
  options: { maxItems?: number; stepSec?: number; maxTotalSec?: number } = {}
): number[] {
  const n = Math.max(0, Math.floor(Number(count) || 0));
  if (n === 0) return [];
  const maxItems = Math.max(1, Math.floor(options.maxItems ?? 18));
  const stepSec = Math.max(0.005, Number(options.stepSec ?? 0.018));
  const maxTotalSec = Math.max(stepSec, Number(options.maxTotalSec ?? 0.14));
  const cappedCount = Math.min(n, maxItems);
  const effectiveStep =
    cappedCount > 1 ? Math.min(stepSec, maxTotalSec / (cappedCount - 1)) : 0;

  return Array.from({ length: cappedCount }, (_, i) =>
    Number((i * effectiveStep).toFixed(4))
  );
}

export interface GliderVelocityDeform {
  scaleX: number;
  scaleY: number;
}

/**
 * Computes subtle, clamped GPU squash-and-stretch deformation from glider
 * spring velocity (px/sec) so active capsules exhibit liquid 120Hz inertia.
 */
export function computeGliderVelocityDeform(
  velocityX: number,
  maxStretch = 0.045
): GliderVelocityDeform {
  const cap = Math.max(0.01, Math.min(0.12, Number(maxStretch) || 0.045));
  const speed = Math.abs(Number(velocityX) || 0);
  if (speed < 8) {
    return { scaleX: 1, scaleY: 1 };
  }
  const normalized = Math.min(1, speed / 2200);
  const eased = 1 - Math.pow(1 - normalized, 2);
  const stretch = eased * cap;
  return {
    scaleX: Number((1 + stretch).toFixed(4)),
    scaleY: Number((1 - stretch * 0.45).toFixed(4)),
  };
}
