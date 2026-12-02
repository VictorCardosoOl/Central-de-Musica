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

