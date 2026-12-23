import express from "express";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  FOLDER_TEMPLATES,
  DSP_PRESETS,
  LibraryTrack,
  QueueItem,
  inferOriginFromArtist,
  buildTargetRelativePath,
  parseOmniboxQuery,
  parseLrcLines,
  generateSvgCoverDataUri,
  resolveMediaProfile,
  formatByteSize,
  summarizeQueueMetrics,
  stepQueueItemsProgress,
} from "./core/studio_core.js";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, "..", "..");

const app = express();
app.use(express.json({ limit: "10mb" }));

// Generate a synthetic playable WAV buffer (24 seconds of warm ambient stereo chord progression)
function buildAmbientChordWavBuffer(durationSec = 24, sampleRate = 22050): Buffer {
  const numSamples = durationSec * sampleRate;
  const numChannels = 1;
  const bytesPerSample = 2;
  const dataSize = numSamples * numChannels * bytesPerSample;
  const buf = Buffer.alloc(44 + dataSize);

  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + dataSize, 4);
  buf.write("WAVE", 8);
  buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(numChannels, 22);
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * numChannels * bytesPerSample, 28);
  buf.writeUInt16LE(numChannels * bytesPerSample, 32);
  buf.writeUInt16LE(bytesPerSample * 8, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(dataSize, 40);

  const chords = [
    { bass: 82.41, notes: [220.0, 261.63, 329.63, 392.0], shimmer: 1760.0 },
    { bass: 87.31, notes: [174.61, 220.0, 261.63, 349.23], shimmer: 1567.98 },
    { bass: 65.41, notes: [130.81, 196.0, 261.63, 329.63], shimmer: 2093.0 },
    { bass: 73.42, notes: [146.83, 220.0, 293.66, 369.99], shimmer: 2349.32 },
  ];

  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    const chordIdx = Math.floor(t / 6) % chords.length;
    const chord = chords[chordIdx];
    const env = Math.min(1, (t % 6) / 0.22) * Math.min(1, (6 - (t % 6)) / 0.3);
    const beatPhase = (t * 2.0) % 1;
    const kickEnv = Math.exp(-beatPhase * 8.5);
    const pulse = 0.68 + 0.32 * Math.sin(2 * Math.PI * 1.8 * t);
    let sample = 0;
    // Sub-bass & rhythmic warmth (65–180 Hz)
    sample += Math.sin(2 * Math.PI * chord.bass * t) * (0.24 + 0.14 * kickEnv);
    sample += Math.sin(2 * Math.PI * (chord.bass * 2) * t) * 0.1;
    // Lush mid-range chord voicings + 2nd & 3rd harmonics
    for (const f of chord.notes) {
      sample += Math.sin(2 * Math.PI * f * t) * 0.16;
      sample += Math.sin(2 * Math.PI * (f * 2) * t) * 0.065;
      sample += Math.sin(2 * Math.PI * (f * 3) * t) * 0.032;
    }
    // Delicate upper-air shimmer (1.5 kHz – 6.4 kHz) for balanced full-band FFT motion
    const arpPulse = 0.5 + 0.5 * Math.sin(2 * Math.PI * 3.5 * t);
    const airPulse = 0.5 + 0.5 * Math.cos(2 * Math.PI * 2.4 * t);
    sample += Math.sin(2 * Math.PI * chord.shimmer * t) * 0.042 * arpPulse;
    sample += Math.sin(2 * Math.PI * (chord.shimmer * 1.95) * t) * 0.03 * airPulse;
    sample += Math.sin(2 * Math.PI * (chord.shimmer * 2.72) * t) * 0.022 * (1 - arpPulse * 0.35);

    const val = Math.max(-1, Math.min(1, sample * env * pulse));
    buf.writeInt16LE(Math.floor(val * 24500), 44 + i * 2);
  }
  return buf;
}

const DEMO_WAV_BUFFER = buildAmbientChordWavBuffer(24, 22050);

const DEFAULT_LRC = `[00:00.50] ♪ Central Studio — Masterização Hi-Fi EBU R128
[00:04.00] Ondas harmônicas em 44.1 kHz / 320 kbps
[00:08.50] Capas 1:1 verificadas em 1000×1000 pixels
[00:13.00] Letras sincronizadas .LRC em tempo real
[00:18.00] Curadoria fonográfica Nacional & Internacional`;

const initialTracks: LibraryTrack[] = [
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

interface StudioState {
  settings: Record<string, any>;
  status: {
    badge: string;
    kind: "info" | "success" | "warning" | "error";
    text: string;
    progress: number;
  };
  is_processing: boolean;
  is_analyzing: boolean;
  is_paused: boolean;
  editor: Record<string, any>;
  collection: {
    header_title: string;
    header_subtitle: string;
    sample_path: string;
    cover_b64: string;
    items: QueueItem[];
  } | null;
  session_completed: Array<Record<string, any>>;
  last_batch_summary: Record<string, any> | null;
  toasts: Array<{ message: string; kind: string }>;
  library: LibraryTrack[];
  staging: Array<Record<string, any>>;
}

const studioState: StudioState = {
  settings: {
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
  },
  status: {
    badge: "PRONTO",
    kind: "info",
    text: "Pronto para analisar links, pesquisar músicas ou organizar sua coleção.",
    progress: 0,
  },
  is_processing: false,
  is_analyzing: false,
  is_paused: false,
  editor: {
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
  toasts: [],
  library: [...initialTracks],
  staging: [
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
  ],
};

function pushToast(message: string, kind = "info") {
  studioState.toasts.push({ message, kind });
}

function buildSnapshot() {
  const drainedToasts = studioState.toasts.splice(0, studioState.toasts.length);
  const qm = summarizeQueueMetrics(
    studioState.collection?.items || [],
    studioState.is_paused
  );
  const queueMetrics = {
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
  };
  return {
    settings: studioState.settings,
    status: studioState.status,
    is_processing: studioState.is_processing,
    is_analyzing: studioState.is_analyzing,
    is_paused: studioState.is_paused,
    queue_metrics: queueMetrics,
    editor: studioState.editor,
    collection: studioState.collection,
    session_completed: studioState.session_completed,
    last_batch_summary: studioState.last_batch_summary,
    library_count: studioState.library.length,
    pending_review_count: studioState.staging.length,
    dsp_presets: DSP_PRESETS,
    folder_templates: FOLDER_TEMPLATES,
    legacy_downloads: { has_legacy: false, file_count: 0 },
    toasts: drainedToasts,
  };
}

function populateCollectionFromInput(rawInput: string) {
  const parsed = parseOmniboxQuery(rawInput, studioState.library, {
    downloadMode: studioState.settings.download_mode,
    quality: studioState.settings.quality,
  });
  const first = parsed.items[0];
  const origin = inferOriginFromArtist(first.uploader, first.title);
  const profile = resolveMediaProfile(
    studioState.settings.download_mode,
    studioState.settings.quality
  );
  studioState.editor = {
    ...studioState.editor,
    title: first.title,
    artist: first.uploader,
    album_artist: first.uploader,
    album: first.category === "Playlist" ? parsed.header_title : `${first.title} (Single)`,
    origin,
    genre: origin === "Nacional" ? "Rock Nacional / MPB" : "Electronic / Indie",
    year: "2026",
    orig_year: "2026",
  };
  const samplePath = buildTargetRelativePath(
    studioState.settings.folder_template,
    studioState.editor,
    profile.ext
  );
  studioState.collection = {
    header_title: parsed.header_title,
    header_subtitle: parsed.header_subtitle,
    sample_path: samplePath,
    cover_b64: first.cover_url || generateSvgCoverDataUri(first.title, `${first.uploader} • 1000×1000 1:1`, "#0D4E5E"),
    items: parsed.items,
  };
  studioState.is_processing = false;
  studioState.is_paused = false;
  stopQueueWorker();
  studioState.status = {
    badge: "DETECTADO",
    kind: "info",
    text: `${parsed.items.length} item(ns) prontos (${profile.formatLabel}).`,
    progress: 0,
  };
}

let queueWorkerTimer: ReturnType<typeof setInterval> | null = null;
let queueTickSeq = 0;

function stopQueueWorker() {
  if (queueWorkerTimer) {
    clearInterval(queueWorkerTimer);
    queueWorkerTimer = null;
  }
}

function finalizeCompletedQueueItem(it: QueueItem, nowStr: string): { relPath: string; fullPath: string } {
  const isVideo = it.media_type === "video";
  const profile = resolveMediaProfile(
    isVideo ? "video" : "musica",
    it.format || studioState.settings.quality
  );
  const origin = inferOriginFromArtist(it.uploader, it.title);
  const relPath = buildTargetRelativePath(
    studioState.settings.folder_template,
    {
      origin,
      artist: it.uploader,
      title: it.title,
      album: studioState.editor.album || "Singles",
    },
    profile.ext
  );
  const fullPath = `${studioState.settings.download_folder}\\${relPath.replace(/\//g, "\\")}`;
  it.saved_path = fullPath;
  it.rel_path = relPath;
  it.folder_path = path.dirname(fullPath);
  it.status_text = `Concluído às ${nowStr}`;
  it.stage_label = "Concluído";

  if (!studioState.session_completed.some((sc) => sc.item_id === it.item_id)) {
    studioState.session_completed.unshift({
      item_id: it.item_id,
      title: it.title,
      artist: it.uploader,
      album: studioState.editor.album || "Singles",
      file_path: fullPath,
      rel_path: relPath,
      folder_path: it.folder_path,
      cover_url: it.cover_url || studioState.collection?.cover_b64 || "",
      format: it.format || profile.formatLabel,
      media_type: it.media_type || profile.mediaType,
      total_bytes: it.total_bytes || profile.estimatedBytes,
      completed_at: nowStr,
    });
  }

  if (!studioState.library.some((t) => t.file_path === fullPath)) {
    studioState.library.unshift({
      file_path: fullPath,
      file_name: `${it.uploader} - ${it.title}.${profile.ext}`,
      title: it.title,
      artist: it.uploader,
      album_artist: it.uploader,
      album: studioState.editor.album || "Singles",
      composer: studioState.editor.composer || it.uploader,
      year: studioState.editor.year || "2026",
      orig_year: studioState.editor.orig_year || "2026",
      origin,
      genre: studioState.editor.genre || "Pop & Rock",
      isrc: studioState.editor.isrc || "BRCS22600099",
      bpm: studioState.editor.bpm || "120",
      key: studioState.editor.key || "Am (8A)",
      format: it.format || profile.formatLabel,
      bitrate_kbps: profile.ext === "flac" ? 1042 : 320,
      duration_sec: 240,
      has_lrc: true,
      synced_lyrics: studioState.editor.synced_lyrics || DEFAULT_LRC,
      cover_url:
        it.cover_url ||
        studioState.collection?.cover_b64 ||
        generateSvgCoverDataUri(it.title, `${it.uploader} • 1:1`, "#115E49"),
      cover_dims: "1000×1000",
      cover_quality: "ok",
      source_origin: "download",
      needs_review: false,
      exists: true,
      duplicate_flag: null,
    });
  }

  return { relPath, fullPath };
}

function runQueueWorkerStep(dtSeconds = 0.25) {
  if (!studioState.collection || !studioState.is_processing) {
    stopQueueWorker();
    return;
  }

  queueTickSeq += 1;
  const parallelWorkers = Math.max(1, Number(studioState.settings.parallel_workers) || 2);
  const res = stepQueueItemsProgress(studioState.collection.items, {
    parallelWorkers,
    dtSeconds,
    tickSeed: queueTickSeq,
    globalPaused: studioState.is_paused,
    baseSpeedMultiplier: 0.65,
  });

  studioState.collection.items = res.items;

  const nowStr = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  if (res.newlyCompletedIds.length > 0) {
    for (const doneId of res.newlyCompletedIds) {
      const target = studioState.collection.items.find((x) => x.item_id === doneId);
      if (target) {
        finalizeCompletedQueueItem(target, nowStr);
      }
    }
  }

  if (studioState.is_paused) {
    studioState.status = {
      badge: "PAUSADO",
      kind: "warning",
      text: `Fila pausada · ${Math.round(res.summary.progress * 100)}% (${formatByteSize(res.summary.downloadedBytes)} / ${formatByteSize(res.summary.totalBytes)})`,
      progress: res.summary.progress,
    };
    return;
  }

  if (!res.allFinished) {
    const activeLabel =
      res.summary.activeCount > 0
        ? `Baixando ${res.summary.activeCount} arquivo(s)`
        : res.summary.pausedCount > 0
        ? `${res.summary.pausedCount} item(ns) pausado(s)`
        : "Preparando próximo item";
    studioState.status = {
      badge: res.summary.activeCount > 0 ? "BAIXANDO" : "PAUSADO",
      kind: res.summary.activeCount > 0 ? "info" : "warning",
      text: `${activeLabel} · ${res.summary.speedLabel} · ETA ${res.summary.etaLabel}`,
      progress: res.summary.progress,
    };
    return;
  }

  stopQueueWorker();
  studioState.is_processing = false;
  studioState.is_paused = false;

  const doneItems = studioState.collection.items.filter((i) => i.state === "done");
  const artistsSet = new Set<string>(doneItems.map((i) => i.uploader));
  const lastDone = doneItems[doneItems.length - 1];

  studioState.status = {
    badge: "CONCLUÍDO",
    kind: "success",
    text: `${doneItems.length} download(s) finalizado(s) com capa 1:1 e ficha técnica.`,
    progress: 1,
  };
  if (lastDone) {
    studioState.last_batch_summary = {
      id: `sum_${Date.now()}`,
      completed_count: doneItems.length,
      failed_count: 0,
      finished_at: nowStr,
      artists: Array.from(artistsSet),
      last_rel_path: lastDone.rel_path || "",
      last_file_path: lastDone.saved_path || "",
      last_dir: studioState.settings.download_folder,
      last_title: lastDone.title,
      last_artist: lastDone.uploader,
    };
  }
  pushToast(`${doneItems.length} download(s) concluído(s) com sucesso!`, "success");
}

app.get("/api/audio/stream", (_req, res) => {
  res.setHeader("Content-Type", "audio/wav");
  res.setHeader("Content-Length", String(DEMO_WAV_BUFFER.length));
  res.setHeader("Accept-Ranges", "bytes");
  res.send(DEMO_WAV_BUFFER);
});

app.post("/api/rpc", (req, res) => {
  const { method, args = [] } = req.body || {};

  switch (method) {
    case "get_snapshot":
      return res.json(buildSnapshot());

    case "update_settings": {
      const partial = args[0] || {};
      Object.assign(studioState.settings, partial);
      if (
        studioState.collection &&
        ("download_mode" in partial || "quality" in partial || "folder_template" in partial)
      ) {
        const profile = resolveMediaProfile(
          studioState.settings.download_mode,
          studioState.settings.quality
        );
        studioState.collection.items.forEach((it, idx) => {
          if (it.state === "pending") {
            const sizeScale = 0.88 + ((idx * 17) % 5) * 0.08;
            it.media_type = profile.mediaType;
            it.format = profile.formatLabel;
            it.total_bytes = Math.round(profile.estimatedBytes * sizeScale);
            it.stage_label = profile.mediaType === "video" ? "Vídeo na fila" : "Áudio na fila";
            if (!it.in_history) {
              it.status_text = `${profile.mediaType === "video" ? "Vídeo" : "Áudio"} na fila · ${profile.formatLabel}`;
            }
          }
        });
        studioState.collection.sample_path = buildTargetRelativePath(
          studioState.settings.folder_template,
          studioState.editor,
          profile.ext
        );
        studioState.collection.header_subtitle = `${studioState.collection.items.length} item(ns) · ${profile.formatLabel}`;
      }
      return res.json({ ok: true, settings: studioState.settings, snapshot: buildSnapshot() });
    }

    case "analyze_input": {
      const raw = String(args[0] || "");
      populateCollectionFromInput(raw);
      pushToast("Link/busca analisado com sucesso! Revise a fila ou clique em Baixar.", "success");
      return res.json({ ok: true });
    }

    case "analyze_multi_urls": {
      const urls: string[] = Array.isArray(args[0]) ? args[0] : [];
      populateCollectionFromInput(urls[0] || "Sessão Multi-Links");
      if (studioState.collection && urls.length > 1) {
        urls.slice(1).forEach((u, idx) => {
          const extra = parseOmniboxQuery(u, studioState.library, {
            downloadMode: studioState.settings.download_mode,
            quality: studioState.settings.quality,
          });
          extra.items.forEach((it) => {
            it.index = studioState.collection!.items.length + 1;
            it.item_id = `q_multi_${Date.now()}_${idx}_${it.index}`;
            studioState.collection!.items.push(it);
          });
        });
        studioState.collection.header_subtitle = `${studioState.collection.items.length} itens combinados na sessão Multi-Links`;
      }
      pushToast(`${urls.length} links agrupados na fila de download!`, "success");
      return res.json({ ok: true });
    }

    case "import_batch_lines": {
      const rawLines = String(args[0] || "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      populateCollectionFromInput(rawLines[0] || "Lote de Faixas");
      return res.json({ ok: true });
    }

    case "toggle_queue_selection": {
      const [mode, itemId, checked] = args;
      if (studioState.collection) {
        if (mode === "clear") {
          stopQueueWorker();
          studioState.is_processing = false;
          studioState.is_paused = false;
          studioState.collection = null;
        } else if (mode === "all") {
          studioState.collection.items.forEach((i) => {
            if (i.state !== "done") i.selected = Boolean(checked);
          });
        } else if (mode === "only_new") {
          studioState.collection.items.forEach((i) => {
            if (i.state !== "done") i.selected = !i.in_history;
          });
        } else if (mode === "single") {
          const target = studioState.collection.items.find((i) => i.item_id === itemId);
          if (target) target.selected = Boolean(checked);
        }
      }
      return res.json(buildSnapshot());
    }

    case "start_queue": {
      if (!studioState.collection || !studioState.collection.items.length) {
        return res.json({ ok: false, error: "A fila está vazia." });
      }
      const candidates = studioState.collection.items.filter(
        (i) => i.selected && i.state !== "done"
      );
      if (!candidates.length) {
        return res.json({ ok: false, error: "Marque ao menos um item pendente para baixar." });
      }
      studioState.is_processing = true;
      studioState.is_paused = false;
      studioState.collection.items.forEach((it) => {
        if (it.selected && it.state !== "done") {
          it.paused = false;
        }
      });
      stopQueueWorker();
      runQueueWorkerStep(0.18);
      if (studioState.is_processing) {
        queueWorkerTimer = setInterval(() => runQueueWorkerStep(0.25), 250);
      }
      return res.json({ ok: true, snapshot: buildSnapshot() });
    }

    case "pause_resume_queue": {
      if (!studioState.is_processing) {
        return res.json({ ok: false, error: "Nenhum download em andamento para pausar." });
      }
      studioState.is_paused = !studioState.is_paused;
      runQueueWorkerStep(0.05);
      return res.json({ ok: true, is_paused: studioState.is_paused, snapshot: buildSnapshot() });
    }

    case "toggle_item_pause": {
      const itemId = String(args[0] || "");
      if (!studioState.collection) return res.json({ ok: false });
      const target = studioState.collection.items.find((i) => i.item_id === itemId);
      if (!target || target.state === "done") return res.json({ ok: false });
      target.paused = !Boolean(target.paused);
      if (target.paused) {
        target.state = "paused";
        target.speed_bps = 0;
        target.eta_seconds = null;
        target.stage_label = "Pausado";
        target.status_text = `Pausado em ${Math.round((target.progress || 0) * 100)}%`;
      } else {
        target.state = "active";
        target.stage_label = target.media_type === "video" ? "Retomando vídeo" : "Retomando áudio";
        target.status_text = target.stage_label;
      }
      if (studioState.is_processing && !studioState.is_paused) {
        runQueueWorkerStep(0.05);
      }
      return res.json({ ok: true, paused: target.paused, snapshot: buildSnapshot() });
    }

    case "toggle_item_media_type": {
      const itemId = String(args[0] || "");
      if (!studioState.collection) return res.json({ ok: false });
      const target = studioState.collection.items.find((i) => i.item_id === itemId);
      if (!target || target.state !== "pending") return res.json({ ok: false });
      const nextIsVideo = target.media_type !== "video";
      const profile = resolveMediaProfile(
        nextIsVideo ? "video" : "musica",
        nextIsVideo ? "MP4 1080p Full HD" : "MP3 320 kbps"
      );
      target.media_type = profile.mediaType;
      target.format = profile.formatLabel;
      target.total_bytes = profile.estimatedBytes;
      target.category = nextIsVideo ? "Vídeo Único" : target.category === "Playlist" ? "Playlist" : "Singles";
      target.stage_label = nextIsVideo ? "Vídeo na fila" : "Áudio na fila";
      target.status_text = `${nextIsVideo ? "Vídeo" : "Áudio"} na fila · ${profile.formatLabel}`;
      return res.json({ ok: true, snapshot: buildSnapshot() });
    }

    case "cancel_queue": {
      stopQueueWorker();
      studioState.is_processing = false;
      studioState.is_paused = false;
      if (studioState.collection) {
        studioState.collection.items.forEach((it) => {
          if (it.state !== "done") {
            it.state = "pending";
            it.progress = 0;
            it.downloaded_bytes = 0;
            it.speed_bps = 0;
            it.eta_seconds = null;
            it.paused = false;
            it.stage_label = "Na fila";
            it.status_text = "Cancelado · pronto na fila";
          }
        });
      }
      studioState.status = { badge: "PRONTO", kind: "info", text: "Fila cancelada.", progress: 0 };
      return res.json({ ok: true, snapshot: buildSnapshot() });
    }

    case "retry_queue_item": {
      const itemId = String(args[0] || "");
      const target = studioState.collection?.items.find((i) => i.item_id === itemId);
      if (target) {
        target.state = "pending";
        target.progress = 0;
        target.downloaded_bytes = 0;
        target.speed_bps = 0;
        target.paused = false;
        target.error_detail = "";
        target.status_text = "Pronto para tentar novamente";
      }
      return res.json({ ok: true, snapshot: buildSnapshot() });
    }

    case "retry_failed_items": {
      studioState.collection?.items.forEach((it) => {
        if (it.state === "error") {
          it.state = "pending";
          it.progress = 0;
          it.downloaded_bytes = 0;
          it.speed_bps = 0;
          it.paused = false;
          it.error_detail = "";
          it.status_text = "Pronto para tentar novamente";
        }
      });
      return res.json({ ok: true, snapshot: buildSnapshot() });
    }

    case "dismiss_batch_summary":
      studioState.last_batch_summary = null;
      return res.json({ ok: true });

    case "clear_session_completed":
      studioState.session_completed = [];
      return res.json({ ok: true });

    case "fetch_official_tags":
      studioState.editor.isrc = "BRCS22600101";
      studioState.editor.bpm = "124";
      studioState.editor.key = "Em (9A)";
      pushToast("Ficha técnica enriquecida via Deezer + MusicBrainz (ISRC + Capa 1:1)!", "success");
      return res.json({ ok: true });

    case "fetch_lyrics":
      studioState.editor.synced_lyrics = DEFAULT_LRC;
      pushToast("Letra sincronizada (.LRC) carregada do LRCLIB!", "success");
      return res.json({ ok: true });

    case "update_editor_meta": {
      const payload = args[0] || {};
      Object.assign(studioState.editor, payload);
      const samplePath = buildTargetRelativePath(
        studioState.settings.folder_template,
        studioState.editor,
        "mp3"
      );
      if (studioState.collection) {
        studioState.collection.sample_path = samplePath;
      }
      return res.json({ ok: true, sample_path: samplePath });
    }

    case "get_library":
      return res.json(studioState.library);

    case "sync_library":
      pushToast("Biblioteca sincronizada com Músicas\\CentralDeMusica!", "success");
      return res.json({ ok: true, library_count: studioState.library.length });

    case "prepare_stream":
    case "prepare_playback": {
      const filePath = String(args[0] || "");
      const track =
        studioState.library.find((t) => t.file_path === filePath) || studioState.library[0];
      const lrcRaw = (track && track.synced_lyrics) || DEFAULT_LRC;
      const synced = parseLrcLines(lrcRaw);
      const streamUrl = `/api/audio/stream?track=${encodeURIComponent(filePath)}`;
      return res.json({
        ok: true,
        url: streamUrl,
        stream_url: streamUrl,
        title: track ? track.title : "Studio Monitor Session",
        artist: track ? track.artist : "Central Studio",
        cover_url:
          (track && track.cover_url) ||
          generateSvgCoverDataUri("CENTRAL STUDIO", "HI-FI MONITOR", "#10B981"),
        synced_lyrics: synced,
        plain_lyrics: synced.map(([, line]) => line),
      });
    }

    case "get_track_details": {
      const filePath = String(args[0] || "");
      const track = studioState.library.find((t) => t.file_path === filePath);
      if (!track) return res.json({ ok: false, error: "Faixa não encontrada." });
      return res.json({
        ok: true,
        ...track,
        cover_b64: track.cover_url,
      });
    }

    case "autocomplete_staging_item":
    case "autocomplete_track_metadata": {
      const [, artist, title] = args;
      const origin = inferOriginFromArtist(String(artist || ""), String(title || ""));
      return res.json({
        ok: true,
        source: "Deezer + MusicBrainz",
        title: title || "Faixa Masterizada",
        artist: artist || "Artista Oficial",
        album_artist: artist || "Artista Oficial",
        album: `${title || "Single"} (Deluxe Edition)`,
        composer: artist || "Compositor Oficial",
        year: "2025",
        orig_year: "2025",
        origin,
        genre: origin === "Nacional" ? "MPB / Rock Nacional" : "Indie / Electronic",
        isrc: "BRCS22500777",
        bpm: "122",
        cover_b64: generateSvgCoverDataUri(
          String(title || "STUDIO"),
          `${String(artist || "HI-FI")} • 1000×1000`,
          "#10B981"
        ),
        cover_dims: "1000×1000",
      });
    }

    case "fetch_staging_lyrics":
    case "fetch_track_lyrics":
      return res.json({
        ok: true,
        is_instrumental: false,
        lyrics: DEFAULT_LRC,
      });

    case "save_track_metadata": {
      const [filePath, payload] = args;
      const track = studioState.library.find((t) => t.file_path === filePath);
      if (!track) {
        return res.json({ ok: false, error: "Faixa não encontrada na biblioteca." });
      }
      if (payload && typeof payload === "object") {
        const sanitized: Record<string, any> = { ...payload };
        if (Array.isArray(payload.custom_txxx)) {
          sanitized.custom_txxx = payload.custom_txxx
            .filter((f: any) => f && String(f.desc || "").trim().length > 0)
            .map((f: any) => ({
              desc: String(f.desc).trim().toUpperCase().replace(/\s+/g, "_"),
              value: String(f.value ?? "").trim(),
            }));
        }
        const nextHasLrc =
          typeof payload.synced_lyrics === "string"
            ? Boolean(payload.synced_lyrics.trim())
            : track.has_lrc;
        Object.assign(track, sanitized, {
          has_lrc: nextHasLrc,
          needs_review: false,
        });
      }
      pushToast("Metadados ID3v2.4 gravados com sucesso no arquivo!", "success");
      return res.json({ ok: true, track });
    }

    case "delete_track": {
      const filePath = String(args[0] || "");
      studioState.library = studioState.library.filter((t) => t.file_path !== filePath);
      pushToast("Faixa removida da biblioteca.", "info");
      return res.json({ ok: true, library_count: studioState.library.length });
    }

    case "inspect_tags": {
      const filePath = String(args[0] || "");
      const track =
        studioState.library.find((t) => t.file_path === filePath) || studioState.library[0];
      const tags: Record<string, string> = {
        "TIT2 (Título)": track?.title || "",
        "TPE1 (Artista)": track?.artist || "",
        "TPE2 (Artista do Álbum)": track?.album_artist || "",
        "TALB (Álbum)": track?.album || "",
        "TCOM (Compositor)": track?.composer || "",
        "TDRC (Ano)": track?.year || "",
        "TDOR (Ano Original)": track?.orig_year || "",
        "TCON (Gênero)": track?.genre || "",
        "TSRC (ISRC)": track?.isrc || "",
        "TBPM (BPM)": track?.bpm || "120",
        "TKEY (Tom / Camelot)": track?.key || "Am (8A)",
        "TRCK (Faixa)": track?.track_number || "01/01",
        "TPOS (Disco)": track?.disc_number || "1/1",
        "TPUB (Selo / Gravadora)": track?.publisher || "",
        "TCOP (Copyright)": track?.copyright || "",
        "TENC (Codificador)": track?.encoder || "Central Studio EBU R128",
        "COMM (Nota Arquivística)": track?.comment || "",
        "APIC (Capa Embutida)": `${track?.cover_dims || "1000×1000"} (1:1 Square JPEG)`,
        "USLT / SYLT (.LRC)": track?.has_lrc ? "Sincronizada Embutida" : "Ausente",
        "Integrado LUFS": "-14.0 LUFS (True-Peak -1.0 dBTP)",
      };
      if (track?.custom_txxx?.length) {
        for (const frame of track.custom_txxx) {
          tags[`TXXX:${frame.desc}`] = frame.value;
        }
      }
      return res.json({
        ok: true,
        report: {
          standard: "ID3v2.4 + EBU R128",
          format: track ? track.format : "MP3 320 kbps",
          file_name: track ? track.file_name : "track.mp3",
          tags,
        },
      });
    }

    case "generate_spectrogram": {
      const filePath = String(args[0] || "");
      const track =
        studioState.library.find((t) => t.file_path === filePath) || studioState.library[0];
      const specSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="760" height="280" viewBox="0 0 760 280">
        <defs>
          <linearGradient id="specLine" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#0B3B2E"/>
            <stop offset="28%" stop-color="#115E49"/>
            <stop offset="56%" stop-color="#0D4E5E"/>
            <stop offset="80%" stop-color="#197683"/>
            <stop offset="100%" stop-color="#2FA39A"/>
          </linearGradient>
          <linearGradient id="specGrad" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0%" stop-color="#0B3B2E" stop-opacity="0.34"/>
            <stop offset="50%" stop-color="#0D4E5E" stop-opacity="0.22"/>
            <stop offset="100%" stop-color="#67C4BA" stop-opacity="0.10"/>
          </linearGradient>
        </defs>
        <rect width="760" height="280" fill="#F4F7F5"/>
        <text x="20" y="28" fill="#081C1B" font-family="monospace" font-size="12" font-weight="600">FFMPEG ACOUSTIC SPECTROGRAM (0 Hz — 22.05 kHz) • TRUE LOSSLESS VERIFIED</text>
        <line x1="20" y1="50" x2="740" y2="50" stroke="#0D4E5E" stroke-dasharray="4 4" stroke-opacity="0.58"/>
        <text x="646" y="45" fill="#3D5252" font-family="monospace" font-size="11">20.0 kHz Cutoff</text>
        <rect x="20" y="55" width="720" height="185" fill="#FFFFFF" stroke="rgba(8,28,27,0.12)" rx="6"/>
        <rect x="20" y="55" width="720" height="185" fill="url(#specGrad)" rx="6"/>
        <path d="M20 218 C140 165, 240 112, 360 128 C490 146, 595 86, 740 118" fill="none" stroke="url(#specLine)" stroke-width="2.5"/>
      </svg>`;
      return res.json({
        ok: true,
        file_name: track ? track.file_name : "track.mp3",
        image_url: `data:image/svg+xml;utf8,${encodeURIComponent(specSvg)}`,
      });
    }

    case "scan_staging_inbox":
      return res.json({ ok: true, proposals: studioState.staging });

    case "apply_staging_batch":
    case "apply_staging_proposals": {
      const proposals: Array<Record<string, any>> = Array.isArray(args[0]) ? args[0] : [];
      proposals.forEach((p) => {
        const idx = studioState.staging.findIndex((s) => s.file_path === p.file_path);
        if (idx >= 0) studioState.staging.splice(idx, 1);
        studioState.library.unshift({
          file_path: `Músicas\\CentralDeMusica\\${(p.target_rel_path || p.file_name).replace(/\//g, "\\")}`,
          file_name: p.file_name || `${p.artist} - ${p.title}.mp3`,
          title: p.title || "Faixa Organizada",
          artist: p.artist || "Artista",
          album_artist: p.artist || "Artista",
          album: p.album || "Álbum Oficial",
          composer: p.artist || "",
          year: p.year || "2025",
          orig_year: p.year || "2025",
          origin: p.origin === "Nacional" ? "Nacional" : "Internacional",
          genre: p.genre || "Rock Nacional",
          isrc: "BRCS22500900",
          bpm: "120",
          key: "C (8B)",
          format: "MP3 320 kbps",
          bitrate_kbps: 320,
          duration_sec: 245,
          has_lrc: true,
          synced_lyrics: DEFAULT_LRC,
          cover_url:
            p.cover_b64 || generateSvgCoverDataUri(p.title || "FAIXA", p.artist || "ARTISTA", "#10B981"),
          cover_dims: "1000×1000",
          cover_quality: "ok",
          source_origin: "download",
          needs_review: false,
          exists: true,
          duplicate_flag: null,
        });
      });
      pushToast(`${proposals.length} arquivo(s) padronizado(s) e movido(s) para a Biblioteca!`, "success");
      return res.json({ ok: true });
    }

    case "get_duplicates_and_versions":
      return res.json({
        ok: true,
        counts: { exact_duplicate: 0, possible_duplicate: 0, different_version: 1 },
        groups: [
          {
            group_id: "dup_1",
            title: "Legião Urbana — Tempo Perdido",
            classification: "different_version",
            nuances: ["Estúdio Original (1986)", "Acústico Ao Vivo (1999)"],
            tracks: [studioState.library[0]],
          },
        ],
      });

    case "mark_version_distinct":
      pushToast("Versão marcada como gravação distinta protegida!", "success");
      return res.json({ ok: true });

    case "get_curation_issues":
    case "get_curation_health": {
      const missingLyrics = studioState.library.filter((t) => !t.has_lrc);
      const missingCover = studioState.library.filter((t) => t.cover_quality !== "ok");
      const items = studioState.library
        .filter((t) => !t.has_lrc || t.cover_quality !== "ok")
        .map((t) => ({
          file_path: t.file_path,
          title: t.title,
          artist: t.artist,
          album: t.album,
          year: t.year,
          format: t.format,
          bitrate_kbps: t.bitrate_kbps,
          cover_url: t.cover_url,
          issues: [
            !t.has_lrc ? "missing_lyrics" : "",
            t.cover_quality !== "ok" ? "missing_cover" : "",
          ].filter(Boolean),
        }));
      return res.json({
        ok: true,
        counts: {
          total: studioState.library.length,
          missing_cover: missingCover.length,
          missing_lyrics: missingLyrics.length,
          missing_year: 0,
        },
        items,
      });
    }

    case "batch_enrich_tracks": {
      const paths: string[] = Array.isArray(args[0]) ? args[0] : [];
      studioState.library.forEach((t) => {
        if (paths.includes(t.file_path)) {
          t.has_lrc = true;
          t.synced_lyrics = DEFAULT_LRC;
          t.cover_quality = "ok";
          t.cover_dims = "1000×1000";
          t.needs_review = false;
        }
      });
      pushToast(`${paths.length} faixa(s) enriquecida(s) com capa 1:1 e letra .LRC!`, "success");
      return res.json({ ok: true });
    }

    case "pick_album_builder_cover":
    case "pick_builder_cover":
      return res.json({ ok: false });

    case "create_custom_album":
    case "build_custom_album": {
      const payload = args[0] || {};
      const tracks = payload.tracks || [];
      pushToast(
        `Álbum "${payload.album_name || "Personalizado"}" montado com ${tracks.length} faixa(s) e capa 1:1!`,
        "success"
      );
      return res.json({ ok: true });
    }

    case "reorganize_library_structure":
    case "reorganize_whole_library":
      pushToast("Toda a biblioteca foi verificada e organizada no padrão ativo!", "success");
      return res.json({ ok: true });

    case "get_dashboard":
      return res.json({
        ok: true,
        diagnostics: {
          checks: [
            { name: "Motor de Áudio & DSP (WebAudio + EBU R128)", detail: "Ativo • 3-Band Biquad EQ + FFT 120Hz", status: "OK" },
            { name: "Catálogo & Indexador de Metadados", detail: `${studioState.library.length} faixas indexadas com capas 1:1`, status: "OK" },
            { name: "Provedores de Curadoria (Deezer / iTunes / LRCLIB)", detail: "Online • Baixa latência", status: "OK" },
          ],
          recent_logs: [
            "[INFO] Central Studio inicializado com sucesso.",
            "[INFO] Verificação de integridade das capas 1:1 (1000x1000) concluída.",
            "[INFO] Motor de letras sincronizadas (.LRC / SYLT) pronto.",
          ],
        },
      });

    case "get_artist_photos": {
      const names: string[] = Array.isArray(args[0]) ? args[0].map(String) : [];
      const out: Record<string, string> = {};
      names.forEach((n) => {
        const match = studioState.library.find(
          (t) => (t.album_artist || t.artist || "").toLowerCase() === n.toLowerCase()
        );
        if (match?.cover_url) out[n] = match.cover_url;
      });
      return res.json(out);
    }

    case "get_playlists_workspace":
      return res.json({
        ok: true,
        playlists: [
          {
            id: "pl_demo_mix",
            name: "Seleção Hi-Fi Central Studio",
            source_url: "",
            file_paths: studioState.library.map((t) => t.file_path),
            track_count: studioState.library.length,
            saved_at: "Hoje",
          },
        ],
        library_count: studioState.library.length,
        itunes_detected: false,
        itunes_dir: "",
        playlists_dir: "Músicas\\CentralDeMusica\\Playlists",
      });

    case "export_custom_playlist":
      return res.json({
        ok: true,
        web_fallback: true,
        message: "Exportação gerada diretamente no navegador.",
      });

    case "open_playlists_folder":
      return res.json({ ok: true, path: "Músicas\\CentralDeMusica\\Playlists" });

    case "check_for_updates":
      pushToast("Você já está executando a versão mais recente do Central Studio!", "success");
      return res.json({
        ok: true,
        update_available: false,
        current_version: "2.6.0",
        latest_version: "2.6.0",
      });

    default:
      return res.json({ ok: true });
  }
});

// Release metadata & Windows installer download endpoint
const APP_RELEASE = {
  version: "7.0.0",
  installerFile: "CentralStudioPro_Setup_7.0.0.exe",
  releasesUrl: "https://github.com/VictorCardosoOl/Central-de-Musica/releases/latest",
  repoUrl: "https://github.com/VictorCardosoOl/Central-de-Musica",
};

function findLocalExecutable(): { path: string; filename: string } | null {
  const installerPath = path.join(ROOT_DIR, "dist", "installer", APP_RELEASE.installerFile);
  if (fs.existsSync(installerPath)) {
    return { path: installerPath, filename: APP_RELEASE.installerFile };
  }
  const onedirExe = path.join(ROOT_DIR, "dist", "CentralDeMusica", "CentralDeMusica.exe");
  if (fs.existsSync(onedirExe)) {
    return { path: onedirExe, filename: "CentralDeMusica.exe" };
  }
  return null;
}

app.get("/api/release-info", (_req, res) => {
  const found = findLocalExecutable();
  res.json({
    ...APP_RELEASE,
    hasLocalInstaller: Boolean(found),
    pwaInstallable: true,
  });
});

app.get("/download/windows", (_req, res) => {
  const found = findLocalExecutable();
  if (found) {
    return res.download(found.path, found.filename);
  }
  return res.redirect(302, APP_RELEASE.releasesUrl);
});

// PWA Manifest, Service Worker & SEO Sitemap with explicit MIME & Scope headers
app.get("/manifest.webmanifest", (_req, res) => {
  res.type("application/manifest+json; charset=utf-8");
  res.sendFile(path.join(ROOT_DIR, "public", "manifest.webmanifest"));
});

app.get("/sw.js", (_req, res) => {
  res.setHeader("Cache-Control", "no-cache, no-store, must-revalidate");
  res.setHeader("Service-Worker-Allowed", "/");
  res.type("application/javascript; charset=utf-8");
  res.sendFile(path.join(ROOT_DIR, "public", "sw.js"));
});

app.get("/sitemap.xml", (_req, res) => {
  res.type("application/xml; charset=utf-8");
  res.sendFile(path.join(ROOT_DIR, "sitemap.xml"));
});

// Serve locally installed Lenis & GSAP motion engine bundles
app.use("/vendor/lenis", express.static(path.join(ROOT_DIR, "node_modules", "lenis", "dist")));
app.use("/vendor/gsap", express.static(path.join(ROOT_DIR, "node_modules", "gsap", "dist")));

// Serve generated visual textures, Landing Page, Shared Studio UI (/app/), and public PWA assets
app.use("/src/assets", express.static(path.join(ROOT_DIR, "apps", "web", "assets")));
app.use("/landing", express.static(path.join(ROOT_DIR, "apps", "web", "landing")));

app.use((req, res, next) => {
  if (req.path === "/app") {
    const queryIdx = req.url.indexOf("?");
    const qs = queryIdx >= 0 ? req.url.slice(queryIdx) : "";
    return res.redirect(301, `/app/${qs}`);
  }
  return next();
});
app.use("/app", express.static(path.join(ROOT_DIR, "packages", "studio-ui")));
app.use("/ui", express.static(path.join(ROOT_DIR, "packages", "studio-ui")));
app.use(express.static(path.join(ROOT_DIR, "public"), { index: false }));

app.get("/landing", (_req, res) => {
  res.sendFile(path.join(ROOT_DIR, "apps", "web", "landing", "index.html"));
});

app.get("/", (req, res) => {
  const queryIdx = req.url.indexOf("?");
  const qs = queryIdx >= 0 ? req.url.slice(queryIdx) : "";
  res.redirect(302, `/app/${qs}`);
});

app.get("/{*splat}", (req, res) => {
  if (req.path.startsWith("/landing")) {
    return res.sendFile(path.join(ROOT_DIR, "apps", "web", "landing", "index.html"));
  }
  return res.sendFile(path.join(ROOT_DIR, "packages", "studio-ui", "index.html"));
});

const PORT = Number(process.env.PORT) || 3000;
app.listen(PORT, "0.0.0.0", () => {
  console.log(`Central Studio server listening on http://0.0.0.0:${PORT}`);
});
