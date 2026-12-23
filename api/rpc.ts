import type { IncomingMessage, ServerResponse } from "node:http";
import {
  FOLDER_TEMPLATES,
  DSP_PRESETS,
  APP_RELEASE_META,
  LibraryTrack,
  QueueItem,
  inferOriginFromArtist,
  buildTargetRelativePath,
  parseOmniboxQuery,
  parseLrcLines,
  generateSvgCoverDataUri,
  summarizeQueueMetrics,
} from "../apps/web/core/studio_core.js";

function buildAmbientChordWavDataUri(durationSec = 10, sampleRate = 11025): string {
  const numSamples = durationSec * sampleRate;
  const bytesPerSample = 2;
  const dataSize = numSamples * bytesPerSample;
  const buf = Buffer.alloc(44 + dataSize);

  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8);
  buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * bytesPerSample, 28);
  buf.writeUInt16LE(bytesPerSample, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(dataSize, 40);

  const chords = [
    { bass: 82.41, notes: [220.0, 261.63, 329.63, 392.0] },
    { bass: 87.31, notes: [174.61, 220.0, 261.63, 349.23] },
  ];

  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    const chord = chords[Math.floor(t / 5) % chords.length];
    const env = Math.min(1, (t % 5) / 0.2) * Math.min(1, (5 - (t % 5)) / 0.25);
    let sample = Math.sin(2 * Math.PI * chord.bass * t) * 0.22;
    for (const f of chord.notes) {
      sample += Math.sin(2 * Math.PI * f * t) * 0.14;
      sample += Math.sin(2 * Math.PI * f * 2 * t) * 0.045;
    }
    const val = Math.max(-1, Math.min(1, sample * env * 0.85));
    buf.writeInt16LE(Math.floor(val * 22000), 44 + i * 2);
  }
  return `data:audio/wav;base64,${buf.toString("base64")}`;
}

const DEMO_WAV_DATA_URI = buildAmbientChordWavDataUri(10, 11025);

const DEFAULT_LRC = `[00:00.50] ♪ Central Studio — Masterização Hi-Fi EBU R128
[00:04.00] Ondas harmônicas em 44.1 kHz / 320 kbps
[00:08.50] Capas 1:1 verificadas em 1000×1000 pixels
[00:13.00] Letras sincronizadas .LRC em tempo real
[00:18.00] Curadoria fonográfica Nacional & Internacional`;

const DEMO_LIBRARY: LibraryTrack[] = [
  {
    file_path: "Músicas\\CentralDeMusica\\Nacional\\Legião Urbana\\Legião Urbana - Tempo Perdido.mp3",
    file_name: "Legião Urbana - Tempo Perdido.mp3",
    title: "Tempo Perdido",
    artist: "Legião Urbana",
    album_artist: "Legião Urbana",
    album: "Dois",
    composer: "Renato Russo",
    year: "1986",
    orig_year: "1986",
    origin: "Nacional",
    genre: "Rock Nacional",
    isrc: "BREMI8600001",
    bpm: "126",
    key: "Em (9A)",
    format: "MP3 320 kbps",
    bitrate_kbps: 320,
    duration_sec: 302,
    has_lrc: true,
    synced_lyrics: `[00:00.50] Todos os dias quando acordo
[00:05.20] Não tenho mais o tempo que passou
[00:10.40] Mas tenho muito tempo
[00:15.00] Temos todo o tempo do mundo
[00:19.80] Todos os dias antes de dormir`,
    cover_url: generateSvgCoverDataUri("TEMPO PERDIDO", "LEGIÃO URBANA • DOIS (1986)", "#D97736"),
    cover_dims: "1000×1000",
    cover_quality: "ok",
    source_origin: "download",
    needs_review: false,
    exists: true,
    publisher: "EMI-Odeon",
    copyright: "℗ 1986 EMI-Odeon Brasil",
    track_number: "06/12",
    disc_number: "1/1",
    encoder: "Central Studio EBU R128 · LAME 3.100",
    comment: "Masterização arquivística -14.0 LUFS",
    custom_txxx: [
      { desc: "REPLAYGAIN_TRACK_GAIN", value: "-1.42 dB" },
      { desc: "CATALOGNUMBER", value: "EMI-064-422972" },
    ],
    duplicate_flag: null,
  },
  {
    file_path: "Músicas\\CentralDeMusica\\Internacional\\Daft Punk\\Daft Punk - Instant Crush.flac",
    file_name: "Daft Punk - Instant Crush.flac",
    title: "Instant Crush",
    artist: "Daft Punk",
    album_artist: "Daft Punk",
    album: "Random Access Memories",
    composer: "Thomas Bangalter, Guy-Manuel, Julian Casablancas",
    year: "2013",
    orig_year: "2013",
    origin: "Internacional",
    genre: "Electronic / Synthpop",
    isrc: "USQX91300105",
    bpm: "110",
    key: "F#m (11A)",
    format: "FLAC Lossless",
    bitrate_kbps: 1042,
    duration_sec: 337,
    has_lrc: true,
    synced_lyrics: `[00:00.50] I didn't want to be the one to forget
[00:05.50] I thought of everything I'd never regret
[00:11.00] A little time with you is all that I get
[00:16.50] That's all we need because it's all we can take`,
    cover_url: generateSvgCoverDataUri("INSTANT CRUSH", "DAFT PUNK • RAM (2013)", "#3B82F6"),
    cover_dims: "1000×1000",
    cover_quality: "ok",
    source_origin: "download",
    needs_review: false,
    exists: true,
    publisher: "Columbia / Daft Life",
    copyright: "℗ 2013 Daft Life Limited",
    track_number: "05/13",
    disc_number: "1/1",
    encoder: "FLAC 1.4.3 · 16-bit 44.1 kHz",
    comment: "Edição Lossless verificada (cutoff > 21 kHz)",
    custom_txxx: [
      { desc: "REPLAYGAIN_TRACK_GAIN", value: "-2.18 dB" },
      { desc: "ACOUSTID_STATUS", value: "VERIFIED_LOSSLESS" },
    ],
    duplicate_flag: null,
  },
  {
    file_path: "Músicas\\CentralDeMusica\\Nacional\\Djavan\\Djavan - Oceano.mp3",
    file_name: "Djavan - Oceano.mp3",
    title: "Oceano",
    artist: "Djavan",
    album_artist: "Djavan",
    album: "Djavan (1989)",
    composer: "Djavan",
    year: "1989",
    orig_year: "1989",
    origin: "Nacional",
    genre: "MPB",
    isrc: "BRSMB8900012",
    bpm: "94",
    key: "D (10B)",
    format: "MP3 320 kbps",
    bitrate_kbps: 320,
    duration_sec: 296,
    has_lrc: true,
    synced_lyrics: DEFAULT_LRC,
    cover_url: generateSvgCoverDataUri("OCEANO", "DJAVAN • MPB MASTER (1989)", "#0D9668"),
    cover_dims: "1000×1000",
    cover_quality: "ok",
    source_origin: "download",
    needs_review: false,
    exists: true,
    publisher: "Sony Music Brasil",
    copyright: "℗ 1989 CBS / Sony Music",
    track_number: "01/10",
    disc_number: "1/1",
    encoder: "Central Studio EBU R128 · LAME 3.100",
    comment: "Acervo MPB · Capa 1:1 restaurada",
    custom_txxx: [
      { desc: "REPLAYGAIN_TRACK_GAIN", value: "-0.85 dB" },
      { desc: "RELEASECOUNTRY", value: "BR" },
    ],
    duplicate_flag: null,
  },
  {
    file_path: "Músicas\\CentralDeMusica\\Internacional\\Arctic Monkeys\\Arctic Monkeys - Do I Wanna Know.mp3",
    file_name: "Arctic Monkeys - Do I Wanna Know.mp3",
    title: "Do I Wanna Know?",
    artist: "Arctic Monkeys",
    album_artist: "Arctic Monkeys",
    album: "AM",
    composer: "Alex Turner",
    year: "2013",
    orig_year: "2013",
    origin: "Internacional",
    genre: "Indie Rock",
    isrc: "GBCEL1300362",
    bpm: "85",
    key: "Gm (6A)",
    format: "MP3 320 kbps",
    bitrate_kbps: 320,
    duration_sec: 272,
    has_lrc: false,
    synced_lyrics: "",
    cover_url: generateSvgCoverDataUri("DO I WANNA KNOW?", "ARCTIC MONKEYS • AM (2013)", "#6366F1"),
    cover_dims: "1000×1000",
    cover_quality: "ok",
    source_origin: "external",
    needs_review: true,
    exists: true,
    publisher: "Domino Recording Co.",
    copyright: "℗ 2013 Domino Recording Co. Ltd.",
    track_number: "01/12",
    disc_number: "1/1",
    encoder: "LAME 3.100 CBR 320",
    comment: "Aguardando letra sincronizada .LRC",
    custom_txxx: [
      { desc: "REPLAYGAIN_TRACK_GAIN", value: "-1.95 dB" },
      { desc: "CATALOGNUMBER", value: "WIGLP317" },
    ],
    duplicate_flag: null,
  },
];

const DEMO_STAGING = [
  {
    file_path: "Músicas\\CentralDeMusica\\faixa_solta_acustico.mp3",
    file_name: "faixa_solta_acustico.mp3",
    current_rel_dir: "Músicas\\CentralDeMusica",
    target_rel_path: "Nacional/Charlie Brown Jr/Charlie Brown Jr - Céu Azul.mp3",
    title: "Céu Azul",
    artist: "Charlie Brown Jr",
    album: "Música Popular Caiçara",
    genre: "Rock Nacional",
    origin: "Nacional",
    year: "2012",
    cover_b64: generateSvgCoverDataUri("CÉU AZUL", "CHARLIE BROWN JR • 1:1", "#0EA5E9"),
    has_lrc: true,
    synced_lyrics: DEFAULT_LRC,
  },
];

const DEFAULT_SETTINGS: Record<string, unknown> = {
  download_mode: "musica",
  quality: "MP3 320 kbps — Máxima Compatibilidade",
  clipboard_watch: false,
  auto_watch_external_files: true,
  ui_complexity: "Simples",
  theme_palette: "alabaster",
  download_folder: "Músicas\\CentralDeMusica",
  parallel_workers: 2,
  dsp_preset: "Original (Transparente)",
  cookies_file: "",
  proxy_url: "",
  folder_template: "nacional_artista",
  auto_organize_mode: "autopilot",
  normalize_genres: true,
  cover_crop_anchor: "center",
  auto_tag: true,
  auto_cover: true,
  auto_lyrics: true,
  save_lrc_file: true,
  normalize_lufs: true,
  trim_silence: true,
  true_peak_guard: true,
  declip_restore: false,
  detect_bpm_key: true,
  verify_true_lossless: true,
  sponsorblock: true,
  split_chapters: false,
  auto_lyrics_lrclib: true,
  export_m3u8: true,
};

function sendJson(res: ServerResponse, status: number, payload: unknown) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.end(JSON.stringify(payload));
}

async function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(typeof chunk === "string" ? Buffer.from(chunk) : chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  if (req.method !== "POST") {
    return sendJson(res, 200, { ok: true, release: APP_RELEASE_META });
  }

  const body = await readBody(req);
  const method = String(body.method || "");
  const args = Array.isArray(body.args) ? body.args : [];

  switch (method) {
    case "get_snapshot": {
      const qm = summarizeQueueMetrics([]);
      return sendJson(res, 200, {
        settings: DEFAULT_SETTINGS,
        status: {
          badge: "PRONTO",
          kind: "info",
          text: "Pronto no navegador — baixe a edição Windows para gravação e FFmpeg locais.",
          progress: 0,
        },
        is_processing: false,
        is_analyzing: false,
        is_paused: false,
        editor: {
          title: DEMO_LIBRARY[0].title,
          artist: DEMO_LIBRARY[0].artist,
          album_artist: DEMO_LIBRARY[0].album_artist,
          album: DEMO_LIBRARY[0].album,
          composer: DEMO_LIBRARY[0].composer,
          year: DEMO_LIBRARY[0].year,
          orig_year: DEMO_LIBRARY[0].orig_year,
          origin: DEMO_LIBRARY[0].origin,
          genre: DEMO_LIBRARY[0].genre,
          isrc: DEMO_LIBRARY[0].isrc,
          bpm: DEMO_LIBRARY[0].bpm,
          key: DEMO_LIBRARY[0].key,
          clip_start: "",
          clip_end: "",
          synced_lyrics: DEFAULT_LRC,
          is_instrumental: false,
          compilation: false,
          explicit: false,
        },
        collection: null,
        session_completed: [],
        last_batch_summary: null,
        library_count: DEMO_LIBRARY.length,
        pending_review_count: DEMO_STAGING.length,
        dsp_presets: DSP_PRESETS,
        folder_templates: FOLDER_TEMPLATES,
        legacy_downloads: { has_legacy: false, file_count: 0 },
        queue_metrics: {
          ...qm,
          overall_progress: qm.progress,
          speed_bps: qm.speedBps,
          speed_label: qm.speedLabel,
          eta_seconds: qm.etaSeconds,
          eta_label: qm.etaLabel,
          downloaded_bytes: qm.downloadedBytes,
          total_bytes: qm.totalBytes,
          active_count: qm.activeCount,
          paused_count: qm.pausedCount,
          pending_count: qm.pendingCount,
          done_count: qm.doneCount,
          error_count: qm.errorCount,
          audio_count: qm.audioCount,
          video_count: qm.videoCount,
          is_paused: qm.isPaused,
        },
        toasts: [],
      });
    }

    case "get_library": {
      const q = String(args[0] || "").trim().toLowerCase();
      if (!q) return sendJson(res, 200, DEMO_LIBRARY);
      const filtered = DEMO_LIBRARY.filter(
        (t) =>
          t.title.toLowerCase().includes(q) ||
          t.artist.toLowerCase().includes(q) ||
          t.album.toLowerCase().includes(q) ||
          t.genre.toLowerCase().includes(q)
      );
      return sendJson(res, 200, filtered);
    }

    case "sync_library":
      return sendJson(res, 200, { ok: true, library_count: DEMO_LIBRARY.length });

    case "update_settings": {
      const patch = (args[0] && typeof args[0] === "object" ? args[0] : {}) as Record<string, unknown>;
      return sendJson(res, 200, { ok: true, settings: { ...DEFAULT_SETTINGS, ...patch } });
    }

    case "analyze_query": {
      const parsed = parseOmniboxQuery(String(args[0] || ""), DEMO_LIBRARY, {
        downloadMode: String(DEFAULT_SETTINGS.download_mode || "musica") as "musica" | "video",
        quality: String(DEFAULT_SETTINGS.quality || "MP3 320 kbps"),
      });
      const first: QueueItem | undefined = parsed.items[0];
      const origin = inferOriginFromArtist(first?.uploader || "", first?.title || "");
      const samplePath = buildTargetRelativePath(
        String(DEFAULT_SETTINGS.folder_template),
        { origin, artist: first?.uploader, title: first?.title },
        "mp3"
      );
      return sendJson(res, 200, {
        ok: true,
        count: parsed.items.length,
        header_title: parsed.header_title,
        header_subtitle: parsed.header_subtitle,
        sample_path: samplePath,
        cover_url: first?.cover_url || "",
        items: parsed.items,
      });
    }

    case "prepare_stream":
    case "prepare_playback": {
      const filePath = String(args[0] || "");
      const track = DEMO_LIBRARY.find((t) => t.file_path === filePath) || DEMO_LIBRARY[0];
      const lrcRaw = track.synced_lyrics || DEFAULT_LRC;
      const synced = parseLrcLines(lrcRaw);
      return sendJson(res, 200, {
        ok: true,
        url: DEMO_WAV_DATA_URI,
        stream_url: DEMO_WAV_DATA_URI,
        title: track.title,
        artist: track.artist,
        file_name: track.file_name,
        cover_url: track.cover_url,
        synced_lyrics: synced,
        plain_lyrics: synced.map(([, line]) => line),
      });
    }

    case "get_track_details":
    case "inspect_track": {
      const filePath = String(args[0] || "");
      const track = DEMO_LIBRARY.find((t) => t.file_path === filePath);
      if (!track) return sendJson(res, 200, { ok: false, error: "Faixa não encontrada." });
      return sendJson(res, 200, {
        ok: true,
        ...track,
        cover_b64: track.cover_url,
      });
    }

    case "autocomplete_staging_item":
    case "autocomplete_track_metadata": {
      const [, artist, title] = args;
      const origin = inferOriginFromArtist(String(artist || ""), String(title || ""));
      return sendJson(res, 200, {
        ok: true,
        source: "Deezer + MusicBrainz",
        title: String(title || "Faixa Masterizada"),
        artist: String(artist || "Artista Oficial"),
        album_artist: String(artist || "Artista Oficial"),
        album: `${String(title || "Single")} (Deluxe Edition)`,
        composer: String(artist || "Compositor Oficial"),
        year: "2025",
        orig_year: "2025",
        origin,
        genre: origin === "Nacional" ? "MPB / Rock Nacional" : "Indie / Electronic",
        isrc: "BRCS22500777",
        bpm: "122",
        cover_b64: generateSvgCoverDataUri(String(title || "STUDIO"), `${String(artist || "HI-FI")} • 1000×1000`, "#10B981"),
        cover_dims: "1000×1000",
      });
    }

    case "fetch_staging_lyrics":
    case "fetch_track_lyrics":
      return sendJson(res, 200, { ok: true, is_instrumental: false, lyrics: DEFAULT_LRC });

    case "save_track_metadata": {
      const [filePath, payload] = args;
      const track = DEMO_LIBRARY.find((t) => t.file_path === filePath) || DEMO_LIBRARY[0];
      const merged = payload && typeof payload === "object" ? { ...track, ...(payload as Record<string, unknown>) } : track;
      return sendJson(res, 200, { ok: true, track: merged });
    }

    case "inspect_tags": {
      const filePath = String(args[0] || "");
      const track = DEMO_LIBRARY.find((t) => t.file_path === filePath) || DEMO_LIBRARY[0];
      const tags: Record<string, string> = {
        "TIT2 (Título)": track.title,
        "TPE1 (Artista)": track.artist,
        "TPE2 (Artista do Álbum)": track.album_artist,
        "TALB (Álbum)": track.album,
        "TCOM (Compositor)": track.composer,
        "TDRC (Ano)": track.year,
        "TDOR (Ano Original)": track.orig_year,
        "TCON (Gênero)": track.genre,
        "TSRC (ISRC)": track.isrc,
        "TBPM (BPM)": track.bpm || "120",
        "TKEY (Tom / Camelot)": track.key || "Am (8A)",
        "TRCK (Faixa)": track.track_number || "01/01",
        "TPOS (Disco)": track.disc_number || "1/1",
        "TPUB (Selo / Gravadora)": track.publisher || "",
        "TCOP (Copyright)": track.copyright || "",
        "TENC (Codificador)": track.encoder || "Central Studio EBU R128",
        "COMM (Nota Arquivística)": track.comment || "",
        "APIC (Capa Embutida)": `${track.cover_dims} (1:1 Square JPEG)`,
        "USLT / SYLT (.LRC)": track.has_lrc ? "Sincronizada Embutida" : "Ausente",
        "Integrado LUFS": "-14.0 LUFS (True-Peak -1.0 dBTP)",
      };
      if (track.custom_txxx?.length) {
        for (const frame of track.custom_txxx) {
          tags[`TXXX:${frame.desc}`] = frame.value;
        }
      }
      return sendJson(res, 200, {
        ok: true,
        report: {
          standard: "ID3v2.4 + EBU R128",
          format: track.format,
          file_name: track.file_name,
          tags,
        },
      });
    }

    case "generate_spectrogram": {
      const filePath = String(args[0] || "");
      const track = DEMO_LIBRARY.find((t) => t.file_path === filePath) || DEMO_LIBRARY[0];
      const specSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="760" height="280" viewBox="0 0 760 280"><defs><linearGradient id="specLine" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#E85D43"/><stop offset="52%" stop-color="#D96B96"/><stop offset="100%" stop-color="#8A7AE8"/></linearGradient><linearGradient id="specGrad" x1="0" y1="1" x2="0" y2="0"><stop offset="0%" stop-color="#E85D43" stop-opacity="0.34"/><stop offset="52%" stop-color="#D96B96" stop-opacity="0.22"/><stop offset="100%" stop-color="#8A7AE8" stop-opacity="0.06"/></linearGradient></defs><rect width="760" height="280" fill="#F4F3F0"/><text x="20" y="28" fill="#0B0B0C" font-family="monospace" font-size="12" font-weight="600">FFMPEG ACOUSTIC SPECTROGRAM (0 Hz - 22.05 kHz) • TRUE LOSSLESS VERIFIED</text><line x1="20" y1="50" x2="740" y2="50" stroke="#E85D43" stroke-dasharray="4 4" stroke-opacity="0.55"/><text x="646" y="45" fill="#55555E" font-family="monospace" font-size="11">20.0 kHz Cutoff</text><rect x="20" y="55" width="720" height="185" fill="#FFFFFF" stroke="rgba(11,11,12,0.12)" rx="6"/><rect x="20" y="55" width="720" height="185" fill="url(#specGrad)" rx="6"/><path d="M20 218 C140 165, 240 112, 360 128 C490 146, 595 86, 740 118" fill="none" stroke="url(#specLine)" stroke-width="2.5"/></svg>`;
      return sendJson(res, 200, {
        ok: true,
        file_name: track.file_name,
        image_url: `data:image/svg+xml;utf8,${encodeURIComponent(specSvg)}`,
      });
    }

    case "scan_staging_inbox":
      return sendJson(res, 200, { ok: true, proposals: DEMO_STAGING });

    case "apply_staging_batch":
    case "apply_staging_proposals":
      return sendJson(res, 200, { ok: true });

    case "get_duplicates_and_versions":
      return sendJson(res, 200, {
        ok: true,
        counts: { exact_duplicate: 0, possible_duplicate: 0, different_version: 1 },
        groups: [
          {
            group_id: "dup_1",
            title: "Legião Urbana — Tempo Perdido",
            classification: "different_version",
            nuances: ["Estúdio Original (1986)", "Acústico Ao Vivo (1999)"],
            recommended_keep: DEMO_LIBRARY[0].file_path,
            tracks: [DEMO_LIBRARY[0]],
          },
        ],
      });

    case "mark_version_distinct":
      return sendJson(res, 200, { ok: true });

    case "get_curation_issues":
    case "get_curation_health": {
      const missingLyrics = DEMO_LIBRARY.filter((t) => !t.has_lrc);
      const missingCover = DEMO_LIBRARY.filter((t) => t.cover_quality !== "ok");
      const items = DEMO_LIBRARY.filter((t) => !t.has_lrc || t.cover_quality !== "ok").map((t) => ({
        file_path: t.file_path,
        title: t.title,
        artist: t.artist,
        album: t.album,
        year: t.year,
        format: t.format,
        bitrate_kbps: t.bitrate_kbps,
        cover_url: t.cover_url,
        issues: [!t.has_lrc ? "missing_lyrics" : "", t.cover_quality !== "ok" ? "missing_cover" : ""].filter(Boolean),
      }));
      return sendJson(res, 200, {
        ok: true,
        counts: {
          total: DEMO_LIBRARY.length,
          missing_cover: missingCover.length,
          missing_lyrics: missingLyrics.length,
          missing_genre: 0,
          outside_structure: 0,
          missing_year: 0,
        },
        items,
      });
    }

    case "batch_enrich_tracks":
    case "create_custom_album":
    case "build_custom_album":
    case "reorganize_library_structure":
    case "reorganize_whole_library":
      return sendJson(res, 200, { ok: true });

    case "pick_album_builder_cover":
    case "pick_builder_cover":
      return sendJson(res, 200, { ok: false });

    case "get_dashboard":
      return sendJson(res, 200, {
        ok: true,
        diagnostics: {
          checks: [
            { name: "Motor de Áudio & DSP (WebAudio + EBU R128)", detail: "Ativo • 3-Band Biquad EQ + FFT", status: "OK" },
            { name: "Catálogo & Indexador de Metadados", detail: `${DEMO_LIBRARY.length} faixas indexadas com capas 1:1`, status: "OK" },
            { name: "Provedores de Curadoria (Deezer / iTunes / LRCLIB)", detail: "Online • Vercel Edge", status: "OK" },
          ],
          recent_logs: [
            "[INFO] Central Studio Web App inicializado na Vercel.",
            "[INFO] Capas 1:1 (1000x1000) e frames ID3v2.4 validados.",
          ],
        },
      });

    case "get_artist_photos": {
      const names: string[] = Array.isArray(args[0]) ? args[0].map(String) : [];
      const out: Record<string, string> = {};
      names.forEach((n) => {
        const match = DEMO_LIBRARY.find(
          (t) => (t.album_artist || t.artist || "").toLowerCase() === n.toLowerCase()
        );
        if (match?.cover_url) out[n] = match.cover_url;
      });
      return sendJson(res, 200, out);
    }

    case "get_playlists_workspace":
      return sendJson(res, 200, {
        ok: true,
        playlists: [
          {
            id: "pl_demo_mix",
            name: "Seleção Hi-Fi Central Studio",
            source_url: "",
            file_paths: DEMO_LIBRARY.map((t) => t.file_path),
            track_count: DEMO_LIBRARY.length,
            saved_at: "Hoje",
          },
        ],
        library_count: DEMO_LIBRARY.length,
        itunes_detected: false,
        itunes_dir: "",
        playlists_dir: "Músicas\\CentralDeMusica\\Playlists",
      });

    case "export_custom_playlist":
      return sendJson(res, 200, {
        ok: true,
        web_fallback: true,
        message: "Exportação gerada diretamente no navegador.",
      });

    case "open_playlists_folder":
      return sendJson(res, 200, { ok: true, path: "Músicas\\CentralDeMusica\\Playlists" });

    case "check_for_updates":
      return sendJson(res, 200, {
        ok: true,
        update_available: false,
        current_version: APP_RELEASE_META.version,
        latest_version: APP_RELEASE_META.version,
      });

    case "parse_lrc":
      return sendJson(res, 200, { ok: true, lines: parseLrcLines(String(args[0] || "")) });

    default:
      return sendJson(res, 200, { ok: true, items: [], groups: [], counts: {} });
  }
}
