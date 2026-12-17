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
  shouldDismissDragSheet,
  computeFloatingControlVisibility,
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

  const playlist = parseOmniboxQuery("https://www.youtube.com/watch?v=abc12345&list=PL999", []);
  assert.equal(playlist.items.length, 3);
  assert.equal(playlist.items[0].category, "Playlist");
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


