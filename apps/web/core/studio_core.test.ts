import test from "node:test";
import assert from "node:assert/strict";
import {
  inferOriginFromArtist,
  buildTargetRelativePath,
  parseOmniboxQuery,
  parseLrcLines,
  computeSphereHoverGeometry,
  MOTION_SPRING_PRESETS,
  lenisExpoOut,
  stepSpringPhysics,
  computeMagneticOffset,
  computeTiltAngles,
  computeCoverTiltTransform,
  classifyResponsiveTier,
  shouldDismissDragSheet,
  computeFloatingControlVisibility,
  computeSmartNavbarState,
  resolveCinemaContainerPadding,
  APP_RELEASE_META,
  detectClientPlatform,
  getInstallStrategy,
  computeLogSpectrumBands,
  smoothSpectrumBars,
  validateId3v24Frame,
  normalizeId3v24TrackFields,
  buildPlaylistFilename,
  generateM3uPlaylist,
  generatePlsPlaylist,
  resolveMediaProfile,
  formatTransferSpeed,
  formatByteSize,
  formatEtaClock,
  summarizeQueueMetrics,
  stepQueueItemsProgress,
  STUDIO_VIEW_ORDER,
  computeViewTransitionDirection,
  computeNavGliderTarget,
  computeCapsuleGliderBounds,
  computeBoundedStaggerDelays,
  computeGliderVelocityDeform,
  type QueueItem,
} from "./studio_core.js";

test("inferOriginFromArtist identifies Brazilian and international artists accurately", () => {
  assert.equal(inferOriginFromArtist("Legião Urbana", "Tempo Perdido"), "Nacional");
  assert.equal(inferOriginFromArtist("Djavan", "Oceano"), "Nacional");
  assert.equal(inferOriginFromArtist("Daft Punk", "Instant Crush"), "Internacional");
});

test("buildTargetRelativePath formats regular and instrumental tracks according to template", () => {
  const regular = buildTargetRelativePath(
    "nacional_artista",
    {
      origin: "Nacional",
      artist: "Legião Urbana",
      title: "Tempo Perdido",
      is_instrumental: false,
    },
    "mp3"
  );
  assert.equal(regular, "Nacional/Legião Urbana/Legião Urbana - Tempo Perdido.mp3");

  const inst = buildTargetRelativePath(
    "nacional_artista",
    {
      origin: "Internacional",
      artist: "Hans Zimmer",
      composer: "Hans Zimmer",
      title: "Time",
      is_instrumental: true,
    },
    "flac"
  );
  assert.equal(inst, "Internacional/Hans Zimmer/Hans Zimmer - Time.flac");
});

test("parseOmniboxQuery parses Artist - Track queries and playlists", () => {
  const single = parseOmniboxQuery("Daft Punk - Digital Love", []);
  assert.equal(single.items.length, 1);
  assert.equal(single.items[0].uploader, "Daft Punk");
  assert.equal(single.items[0].title, "Digital Love");
  assert.ok(single.items[0].cover_url?.startsWith("data:image/svg+xml"));

  const playlist = parseOmniboxQuery("https://www.youtube.com/watch?v=abc12345&list=PL999", []);
  assert.equal(playlist.items.length, 3);
  assert.equal(playlist.items[0].category, "Playlist");
  assert.ok(playlist.items.every((item) => Boolean(item.cover_url)));
});

test("parseLrcLines parses timestamped LRC lines in chronological order", () => {
  const sample = "[00:12.50] Primeira linha\n[00:05.00] Introdução\n[01:02.100] Refrão";
  const parsed = parseLrcLines(sample);
  assert.equal(parsed.length, 3);
  assert.deepEqual(parsed[0], [5000, "Introdução"]);
  assert.deepEqual(parsed[1], [12500, "Primeira linha"]);
  assert.deepEqual(parsed[2], [62100, "Refrão"]);
});

test("computeSphereHoverGeometry centers sphere at exact cursor and scales diameter to farthest corner", () => {
  const rect = { left: 100, top: 200, width: 150, height: 36 };

  // Dead center cursor
  const center = computeSphereHoverGeometry(175, 218, rect);
  assert.ok(center);
  assert.equal(center.x, 75);
  assert.equal(center.y, 18);
  assert.ok(center.diameter >= Math.ceil(Math.hypot(75, 18) * 2));

  // Left-edge entry: sphere originates at exact edge (x=4) and diameter expands to cover far right edge
  const leftEdge = computeSphereHoverGeometry(104, 218, rect);
  assert.ok(leftEdge);
  assert.equal(leftEdge.x, 4);
  assert.equal(leftEdge.y, 18);
  assert.ok(leftEdge.diameter > center.diameter);
  assert.ok(leftEdge.diameter / 2 > leftEdge.farthestRadius);

  // Out-of-bounds clamping and zero-sized rect guard
  const clamped = computeSphereHoverGeometry(50, 260, rect);
  assert.ok(clamped);
  assert.equal(clamped.x, 0);
  assert.equal(clamped.y, 36);
  assert.equal(computeSphereHoverGeometry(10, 10, { left: 0, top: 0, width: 0, height: 36 }), null);
});

test("lenisExpoOut matches exact exponential-out curve bounds and monotonicity", () => {
  assert.ok(Math.abs(lenisExpoOut(0) - 0.001) < 0.002);
  assert.equal(lenisExpoOut(1), 1);
  assert.ok(lenisExpoOut(0.5) > 0.95);
  assert.ok(lenisExpoOut(0.2) < lenisExpoOut(0.6));
});

test("stepSpringPhysics converges smoothly to target across magnetic, tilt, and scrollProgress presets", () => {
  for (const key of ["magnetic", "tilt", "scrollProgress"]) {
    let state = { value: 0, velocity: 0, done: false };
    for (let i = 0; i < 240 && !state.done; i++) {
      state = stepSpringPhysics(state, 1, MOTION_SPRING_PRESETS[key], 1 / 60);
    }
    assert.equal(state.done, true, `Preset ${key} should settle cleanly`);
    assert.equal(state.value, 1);
  }
});

test("computeMagneticOffset and computeTiltAngles produce symmetric cursor-driven coordinates", () => {
  const rect = { left: 100, top: 100, width: 200, height: 100 };
  assert.deepEqual(computeMagneticOffset(200, 150, rect, 0.3), { x: 0, y: 0 });
  assert.deepEqual(computeMagneticOffset(250, 175, rect, 0.3), { x: 15, y: 7.5 });

  const centerTilt = computeTiltAngles(200, 150, rect, 8);
  assert.equal(centerTilt.rotateX, 0);
  assert.equal(centerTilt.rotateY, 0);
  assert.equal(centerTilt.glareX, 50);
  assert.equal(centerTilt.glareY, 50);

  const topRightTilt = computeTiltAngles(300, 100, rect, 8);
  assert.equal(topRightTilt.rotateX, 8);
  assert.equal(topRightTilt.rotateY, 8);

  const coverSquare = { left: 0, top: 0, width: 120, height: 120 };
  const coverCenter = computeCoverTiltTransform(60, 60, coverSquare, { maxDeg: 12, hoverScale: 1.05 });
  assert.equal(coverCenter.rotateX, 0);
  assert.equal(coverCenter.rotateY, 0);
  assert.equal(coverCenter.scale, 1.05);
  assert.equal(coverCenter.glareX, 50);

  const coverEdge = computeCoverTiltTransform(120, 0, coverSquare, { maxDeg: 12 });
  assert.equal(coverEdge.rotateX, 12);
  assert.equal(coverEdge.rotateY, 12);
  assert.ok(coverEdge.glareOpacity > coverCenter.glareOpacity);

  assert.equal(classifyResponsiveTier(320), "mobile-sm");
  assert.equal(classifyResponsiveTier(375), "mobile-sm");
  assert.equal(classifyResponsiveTier(430), "mobile-lg");
  assert.equal(classifyResponsiveTier(768), "tablet");
  assert.equal(classifyResponsiveTier(1024), "tablet");
  assert.equal(classifyResponsiveTier(1440), "desktop");
  assert.equal(classifyResponsiveTier(1920), "ultrawide");
});

test("shouldDismissDragSheet and computeFloatingControlVisibility match Heavy Luxury motion thresholds", () => {
  assert.equal(shouldDismissDragSheet(60, 120), false);
  assert.equal(shouldDismissDragSheet(105, 50), true);
  assert.equal(shouldDismissDragSheet(40, 220), true);

  assert.deepEqual(
    computeFloatingControlVisibility({ scrollY: 120, innerHeight: 900, scrollHeight: 4200 }),
    { showFab: false, showBackToTop: false }
  );
  assert.deepEqual(
    computeFloatingControlVisibility({ scrollY: 640, innerHeight: 900, scrollHeight: 4200 }),
    { showFab: true, showBackToTop: false }
  );
  assert.deepEqual(
    computeFloatingControlVisibility({ scrollY: 3200, innerHeight: 900, scrollHeight: 4200 }),
    { showFab: true, showBackToTop: true }
  );
});

test("computeSmartNavbarState enforces scroll thresholds, top lock, proximity reveal, and menu lock", () => {
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 0, lastScrollY: 100, currentlyVisible: false }),
    { visible: true, elevated: false, nextLastScrollY: 0 }
  );
  // Ignore tiny delta < 8px
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 224, lastScrollY: 220, currentlyVisible: true, deltaThreshold: 8 }),
    { visible: true, elevated: true, nextLastScrollY: 220 }
  );
  // Scroll down past hideAfterY hides navbar
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 240, lastScrollY: 180, currentlyVisible: true }),
    { visible: false, elevated: true, nextLastScrollY: 240 }
  );
  // Scroll up shows & elevates navbar
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 210, lastScrollY: 240, currentlyVisible: false }),
    { visible: true, elevated: true, nextLastScrollY: 210 }
  );
  // Mobile menu open locks visibility regardless of downward delta
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 320, lastScrollY: 180, currentlyVisible: true, menuOpen: true }),
    { visible: true, elevated: true, nextLastScrollY: 320 }
  );
  // Top mouse proximity reveals hidden navbar
  assert.deepEqual(
    computeSmartNavbarState({ scrollY: 340, lastScrollY: 300, currentlyVisible: false, pointerY: 42 }),
    { visible: true, elevated: true, nextLastScrollY: 340 }
  );
});

test("resolveCinemaContainerPadding matches Cinema progressive lateral rail up to 2560px", () => {
  assert.deepEqual(resolveCinemaContainerPadding(375), { paddingPx: 12, maxWidthPx: 2560, breakpoint: "base" });
  assert.deepEqual(resolveCinemaContainerPadding(640), { paddingPx: 16, maxWidthPx: 2560, breakpoint: "sm" });
  assert.deepEqual(resolveCinemaContainerPadding(768), { paddingPx: 20, maxWidthPx: 2560, breakpoint: "md" });
  assert.deepEqual(resolveCinemaContainerPadding(1024), { paddingPx: 24, maxWidthPx: 2560, breakpoint: "lg" });
  assert.deepEqual(resolveCinemaContainerPadding(1440), { paddingPx: 28, maxWidthPx: 2560, breakpoint: "xl" });
  assert.deepEqual(resolveCinemaContainerPadding(1536), { paddingPx: 32, maxWidthPx: 2560, breakpoint: "2xl" });
  assert.deepEqual(resolveCinemaContainerPadding(1920), { paddingPx: 40, maxWidthPx: 2560, breakpoint: "3xl" });
  assert.deepEqual(resolveCinemaContainerPadding(2560), { paddingPx: 40, maxWidthPx: 2560, breakpoint: "4xl" });
});

test("detectClientPlatform and getInstallStrategy choose correct desktop/PWA flows", () => {
  assert.equal(APP_RELEASE_META.version, "7.0.0");
  assert.equal(detectClientPlatform("Mozilla/5.0 (Windows NT 10.0; Win64; x64)"), "windows");
  assert.equal(detectClientPlatform("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"), "ios");
  assert.equal(detectClientPlatform("Mozilla/5.0 (Linux; Android 15; Pixel 9)"), "android");
  assert.equal(detectClientPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)"), "macos");

  assert.equal(
    getInstallStrategy("windows", { hasDeferredPrompt: false, isStandalone: true }),
    "already_installed"
  );
  assert.equal(
    getInstallStrategy("windows", { hasDeferredPrompt: true, isStandalone: false }),
    "native_pwa_prompt"
  );
  assert.equal(
    getInstallStrategy("ios", { hasDeferredPrompt: false, isStandalone: false }),
    "ios_share_sheet"
  );
  assert.equal(
    getInstallStrategy("windows", { hasDeferredPrompt: false, isStandalone: false }),
    "windows_installer_or_pwa"
  );
  assert.equal(
    getInstallStrategy("macos", { hasDeferredPrompt: false, isStandalone: false }),
    "browser_pwa_guide"
  );
});

test("computeLogSpectrumBands maps FFT bins logarithmically with bounded 0..1 outputs", () => {
  const silent = new Uint8Array(128);
  const silentBands = computeLogSpectrumBands(silent, 24, 44100, 256);
  assert.equal(silentBands.length, 24);
  assert.ok(silentBands.every((v) => v === 0));

  const bassHeavy = new Uint8Array(128);
  bassHeavy[1] = 240;
  bassHeavy[2] = 220;
  bassHeavy[40] = 160;
  const bands = computeLogSpectrumBands(bassHeavy, 24, 44100, 256);
  assert.ok(bands[0] > 0.5, "Low band should capture bass bin energy");
  assert.ok(bands.every((v) => v >= 0 && v <= 1), "All bands must stay normalized in [0, 1]");
});

test("smoothSpectrumBars rises snappily on attack and decays smoothly with gravity peak hold", () => {
  const prevBars = [0.05, 0.05, 0.05, 0.05];
  const prevPeaks = [0.05, 0.05, 0.05, 0.05];
  const spike = [0.1, 0.95, 0.9, 0.1];

  const attacked = smoothSpectrumBars(prevBars, prevPeaks, spike, 1 / 60);
  assert.ok(attacked.bars[1] > 0.25, "Attack should rise responsively");
  assert.ok(attacked.peaks[1] >= attacked.bars[1], "Peak hold tracks or exceeds bar height");
  assert.ok(attacked.energy > 0.1);

  const released = smoothSpectrumBars(attacked.bars, attacked.peaks, [0.04, 0.04, 0.04, 0.04], 1 / 60);
  assert.ok(released.bars[1] < attacked.bars[1], "Bar should decay smoothly on silence");
  assert.ok(released.peaks[1] > released.bars[1], "Peak should linger gently above decaying bar");
});

test("validateId3v24Frame validates and normalizes ISRC, BPM, year, and track/disc numbers", () => {
  assert.equal(validateId3v24Frame("TSRC", "br-emi-8600001").ok, true);
  assert.equal(validateId3v24Frame("TSRC", "br-emi-8600001").normalized, "BREMI8600001");
  assert.equal(validateId3v24Frame("TSRC", "INVALID").ok, false);

  assert.equal(validateId3v24Frame("TBPM", "126.4").normalized, "126");
  assert.equal(validateId3v24Frame("TBPM", "999").ok, false);

  assert.equal(validateId3v24Frame("TDRC", "1986").ok, true);
  assert.equal(validateId3v24Frame("TDRC", "1986-07-20").ok, true);
  assert.equal(validateId3v24Frame("TDRC", "86").ok, false);

  assert.equal(validateId3v24Frame("TRCK", "06/12").ok, true);
  assert.equal(validateId3v24Frame("TRCK", "seis").ok, false);

  assert.equal(validateId3v24Frame("TIT2", "   ").ok, false);
});

test("normalizeId3v24TrackFields produces complete standard and TXXX frame inventory", () => {
  const summary = normalizeId3v24TrackFields({
    title: "Tempo Perdido",
    artist: "Legião Urbana",
    album: "Dois",
    isrc: "BREMI8600001",
    publisher: "EMI-Odeon",
    cover_dims: "1000×1000",
    has_lrc: true,
    custom_txxx: [{ desc: "catalog number", value: "EMI-064" }],
  });
  assert.equal(summary.standard, "ID3v2.4");
  assert.equal(summary.frames.find((f) => f.id === "TPUB")?.value, "EMI-Odeon");
  assert.equal(summary.customTxxx.length, 1);
  assert.equal(summary.customTxxx[0].desc, "CATALOG_NUMBER");
  assert.ok(summary.populatedCount >= 8);
});

test("generateM3uPlaylist produces valid Extended M3U with sanitized headers and durations", () => {
  const m3u = generateM3uPlaylist(
    [
      {
        file_path: "Músicas\\CentralDeMusica\\Nacional\\Legião Urbana\\Tempo Perdido.mp3",
        artist: "Legião Urbana",
        title: "Tempo Perdido\nInjected",
        duration_sec: 302.4,
      },
      {
        file_path: "Músicas\\CentralDeMusica\\Nacional\\Djavan\\Oceano.mp3",
        artist: "Djavan",
        title: "Oceano",
        duration_sec: 0,
      },
    ],
    { playlistName: "Nacional · Central Studio" }
  );
  assert.ok(m3u.startsWith("#EXTM3U\n#PLAYLIST:Nacional · Central Studio\n"));
  assert.ok(m3u.includes("#EXTINF:302,Legião Urbana - Tempo Perdido Injected\n"));
  assert.ok(m3u.includes("#EXTINF:-1,Djavan - Oceano\n"));
  assert.ok(m3u.includes("Músicas\\CentralDeMusica\\Nacional\\Djavan\\Oceano.mp3\n"));
});

test("generatePlsPlaylist produces valid Version=2 PLS playlist with 1-indexed entries", () => {
  const pls = generatePlsPlaylist([
    {
      file_path: "Músicas\\CentralDeMusica\\Internacional\\Daft Punk\\Instant Crush.mp3",
      artist: "Daft Punk",
      title: "Instant Crush",
      duration_sec: 337,
    },
  ]);
  assert.ok(pls.startsWith("[playlist]\n"));
  assert.ok(pls.includes("File1=Músicas\\CentralDeMusica\\Internacional\\Daft Punk\\Instant Crush.mp3\n"));
  assert.ok(pls.includes("Title1=Daft Punk - Instant Crush\n"));
  assert.ok(pls.includes("Length1=337\n"));
  assert.ok(pls.includes("NumberOfEntries=1\nVersion=2\n"));
});

test("buildPlaylistFilename generates clean ASCII slugged filenames for m3u and pls", () => {
  assert.equal(buildPlaylistFilename("m3u", "Nacional · Legião Urbana"), "central-studio-nacional-legiao-urbana.m3u");
  assert.equal(buildPlaylistFilename("pls", ""), "central-studio-biblioteca.pls");
});

test("resolveMediaProfile differentiates audio and video download formats, sizes, and speeds", () => {
  const mp3 = resolveMediaProfile("musica", "MP3 320 kbps — Máxima Compatibilidade");
  assert.equal(mp3.mediaType, "audio");
  assert.equal(mp3.ext, "mp3");
  assert.ok(mp3.estimatedBytes > 0 && mp3.targetSpeedBps > 0);

  const flac = resolveMediaProfile("musica", "FLAC Lossless");
  assert.equal(flac.mediaType, "audio");
  assert.equal(flac.ext, "flac");
  assert.ok(flac.estimatedBytes > mp3.estimatedBytes);

  const video1080 = resolveMediaProfile("video", "MP4 1080p Full HD");
  assert.equal(video1080.mediaType, "video");
  assert.equal(video1080.ext, "mp4");
  assert.ok(video1080.estimatedBytes > flac.estimatedBytes);

  const video4k = resolveMediaProfile("video", "MP4 4K UHD");
  assert.equal(video4k.mediaType, "video");
  assert.ok(video4k.estimatedBytes > video1080.estimatedBytes);
});

test("formatTransferSpeed, formatByteSize, and formatEtaClock format live telemetry cleanly", () => {
  assert.equal(formatTransferSpeed(0), "0 B/s");
  assert.equal(formatTransferSpeed(512), "512 B/s");
  assert.equal(formatTransferSpeed(512 * 1024), "512 KB/s");
  assert.equal(formatTransferSpeed(4.5 * 1024 * 1024), "4.5 MB/s");

  assert.equal(formatByteSize(0), "0.0 MB");
  assert.equal(formatByteSize(5.25 * 1024 * 1024), "5.3 MB");
  assert.equal(formatByteSize(1.5 * 1024 * 1024 * 1024), "1.50 GB");

  assert.equal(formatEtaClock(null), "--:--");
  assert.equal(formatEtaClock(0), "00:00");
  assert.equal(formatEtaClock(75), "01:15");
});

test("stepQueueItemsProgress steps audio & video queues, preserves exact bytes on pause, and resumes cleanly", () => {
  const audioParsed = parseOmniboxQuery(
    "https://www.youtube.com/watch?v=abc12345&list=PL999",
    [],
    { downloadMode: "musica", quality: "MP3 320 kbps" }
  );
  const videoParsed = parseOmniboxQuery(
    "https://www.youtube.com/watch?v=vid98765",
    [],
    { downloadMode: "video", quality: "MP4 1080p Full HD" }
  );

  assert.equal(audioParsed.items[0].media_type, "audio");
  assert.equal(videoParsed.items[0].media_type, "video");

  const combined = [...audioParsed.items.slice(0, 2), ...videoParsed.items];

  // Tick 1: parallelWorkers=2 promotes first 2 items and produces live MB/s + ETA
  const step1 = stepQueueItemsProgress(combined, {
    parallelWorkers: 2,
    dtSeconds: 0.5,
    tickSeed: 1,
    globalPaused: false,
  });
  assert.equal(step1.summary.activeCount, 2);
  assert.equal(step1.summary.pendingCount, 1);
  assert.ok(step1.summary.speedBps > 0);
  assert.ok(step1.summary.progress > 0 && step1.summary.progress < 1);
  assert.equal(step1.allFinished, false);

  const bytesAtStep1 = step1.items[0].downloaded_bytes || 0;
  assert.ok(bytesAtStep1 > 0);

  // Global pause freezes downloaded_bytes, sets speed to 0 B/s, and reports Pausado
  const paused = stepQueueItemsProgress(step1.items, {
    parallelWorkers: 2,
    dtSeconds: 0.5,
    tickSeed: 2,
    globalPaused: true,
  });
  assert.equal(paused.summary.speedBps, 0);
  assert.equal(paused.summary.speedLabel, "0 B/s");
  assert.equal(paused.summary.etaLabel, "Pausado");
  assert.equal(paused.items[0].state, "paused");
  assert.equal(paused.items[0].downloaded_bytes, bytesAtStep1);

  // Per-item pause on item 0 while resuming queue keeps item 0 paused and advances items 1 & 2
  const item0IndividuallyPaused = paused.items.map((it, idx) =>
    idx === 0 ? { ...it, paused: true } : it
  );
  const partialResume = stepQueueItemsProgress(item0IndividuallyPaused, {
    parallelWorkers: 2,
    dtSeconds: 0.5,
    tickSeed: 3,
    globalPaused: false,
  });
  assert.equal(partialResume.items[0].state, "paused");
  assert.equal(partialResume.items[0].downloaded_bytes, bytesAtStep1);
  assert.ok((partialResume.items[1].downloaded_bytes || 0) > (paused.items[1].downloaded_bytes || 0));

  // Unpause item 0 and run until all audio & video items complete
  let current: QueueItem[] = partialResume.items.map((it) => ({ ...it, paused: false }));
  let finished = false;
  let allNewlyCompleted: string[] = [];
  for (let tick = 4; tick < 80 && !finished; tick++) {
    const res = stepQueueItemsProgress(current, {
      parallelWorkers: 2,
      dtSeconds: 1.0,
      tickSeed: tick,
      globalPaused: false,
      baseSpeedMultiplier: 2,
    });
    current = res.items;
    finished = res.allFinished;
    allNewlyCompleted = allNewlyCompleted.concat(res.newlyCompletedIds);
  }

  assert.equal(finished, true);
  assert.equal(allNewlyCompleted.length, 3);
  assert.ok(current.every((it) => it.state === "done" && it.progress === 1));
  const finalSummary = summarizeQueueMetrics(current, false);
  assert.equal(finalSummary.doneCount, 3);
  assert.equal(finalSummary.audioCount, 2);
  assert.equal(finalSummary.videoCount, 1);
  assert.equal(finalSummary.progress, 1);
});

test("computeViewTransitionDirection and computeNavGliderTarget support 120Hz navigation spring transitions", () => {
  assert.deepEqual(STUDIO_VIEW_ORDER, ["home", "library", "playlists", "manager", "settings"]);
  assert.equal(computeViewTransitionDirection("home", "library"), "forward");
  assert.equal(computeViewTransitionDirection("playlists", "home"), "backward");
  assert.equal(computeViewTransitionDirection("library", "library"), "none");
  assert.equal(computeViewTransitionDirection(null, "home"), "none");

  const target = computeNavGliderTarget(
    { left: 214, width: 108, height: 40 },
    { left: 100, width: 520 }
  );
  assert.deepEqual(target, { x: 114, width: 108, height: 40 });
  assert.equal(computeNavGliderTarget({ left: 100, width: 0 }, { left: 100, width: 520 }), null);

  let state = { value: 0, velocity: 0, done: false };
  for (let i = 0; i < 240 && !state.done; i++) {
    state = stepSpringPhysics(state, 114, MOTION_SPRING_PRESETS.navGlider, 1 / 120);
  }
  assert.equal(state.done, true);
  assert.equal(state.value, 114);
});

test("computeCapsuleGliderBounds and computeBoundedStaggerDelays enforce smooth wrapping gliders and capped stagger tails", () => {
  const bounds = computeCapsuleGliderBounds(
    { offsetLeft: 84, offsetTop: 42, offsetWidth: 96, offsetHeight: 34 },
    { clientLeft: 1, clientTop: 1 }
  );
  assert.deepEqual(bounds, { x: 83, y: 41, width: 96, height: 34 });
  assert.equal(computeCapsuleGliderBounds({ offsetLeft: 0, offsetTop: 0, offsetWidth: 0, offsetHeight: 34 }), null);

  assert.deepEqual(computeBoundedStaggerDelays(0), []);
  const small = computeBoundedStaggerDelays(4, { stepSec: 0.02, maxTotalSec: 0.14 });
  assert.equal(small.length, 4);
  assert.equal(small[0], 0);
  assert.equal(small[3], 0.06);

  const large = computeBoundedStaggerDelays(60, { maxItems: 18, stepSec: 0.02, maxTotalSec: 0.14 });
  assert.equal(large.length, 18);
  assert.ok(large[large.length - 1] <= 0.1401, "Total stagger must never exceed maxTotalSec cap");
});

test("computeGliderVelocityDeform returns subtle bounded squash-stretch and settles to identity", () => {
  const atRest = computeGliderVelocityDeform(0);
  assert.deepEqual(atRest, { scaleX: 1, scaleY: 1 });
  assert.deepEqual(computeGliderVelocityDeform(4), { scaleX: 1, scaleY: 1 });

  const mid = computeGliderVelocityDeform(900);
  assert.ok(mid.scaleX > 1 && mid.scaleX <= 1.045);
  assert.ok(mid.scaleY < 1 && mid.scaleY >= 0.975);

  const extreme = computeGliderVelocityDeform(-9000, 0.045);
  assert.equal(extreme.scaleX, 1.045);
  assert.equal(extreme.scaleY, 0.9798);
});
