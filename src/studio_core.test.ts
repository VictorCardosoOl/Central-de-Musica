import test from "node:test";
import assert from "node:assert/strict";
import {
  StudioCore,
  buildRelativeMediaPath,
  detectOrigin,
  formatDuration,
  generatePlayableWavBuffer,
  normalizePrimaryGenre,
  parseLrcLines,
  smartCleanTitle,
} from "./studio_core";

test("smartCleanTitle strips video tags and extracts artist and title", () => {
  const res = smartCleanTitle("Legião Urbana - Tempo Perdido (Official Music Video) [4K]", "Legião Urbana - Topic");
  assert.equal(res.artist, "Legião Urbana");
  assert.equal(res.title, "Tempo Perdido");
});

test("detectOrigin classifies Brazilian and International tracks accurately", () => {
  assert.equal(detectOrigin({ artist: "Legião Urbana", title: "Tempo Perdido" }), "Nacional");
  assert.equal(detectOrigin({ artist: "Djavan", genre: "MPB" }), "Nacional");
  assert.equal(detectOrigin({ artist: "Arctic Monkeys", title: "Do I Wanna Know?" }), "Internacional");
  assert.equal(detectOrigin({ artist: "Unknown", isrc: "BRSME2500001" }), "Nacional");
});

test("normalizePrimaryGenre maps raw genres and artist hints to canonical genres", () => {
  assert.equal(normalizePrimaryGenre("brazilian mpb", true, "Djavan"), "MPB");
  assert.equal(normalizePrimaryGenre("indie rock", true, "Arctic Monkeys"), "Rock");
});

test("buildRelativeMediaPath formats paths according to folderTemplate", () => {
  const rel1 = buildRelativeMediaPath({
    origin: "Nacional",
    albumArtist: "Legião Urbana",
    album: "Dois",
    year: "1986",
    trackNumber: 1,
    title: "Tempo Perdido",
    ext: "mp3",
    folderTemplate: "nacional_artista",
  });
  assert.equal(rel1, "Nacional/Legião Urbana/Tempo Perdido.mp3");

  const rel2 = buildRelativeMediaPath({
    origin: "Internacional",
    albumArtist: "Arctic Monkeys",
    album: "AM",
    year: "2013",
    trackNumber: 1,
    title: "Do I Wanna Know",
    ext: "flac",
    folderTemplate: "nacional_artista_album",
  });
  assert.equal(rel2, "Internacional/Arctic Monkeys/(2013) AM/01 - Do I Wanna Know.flac");
});

test("StudioCore analyzeInput and startQueue add tracks to library and completed summary", () => {
  const core = new StudioCore();
  const initialCount = core.getSnapshot().library_count;
  const analyzeRes = core.analyzeInput("Skank - Garota Nacional (Clipe Oficial)");
  assert.equal(analyzeRes.ok, true);

  const snapAfterAnalyze = core.getSnapshot();
  assert.ok(snapAfterAnalyze.collection);
  assert.equal(snapAfterAnalyze.collection.items.length, 1);
  assert.equal(snapAfterAnalyze.collection.items[0].title, "Garota Nacional");
  assert.equal(snapAfterAnalyze.collection.items[0].uploader, "Skank");

  const dlRes = core.startQueue();
  assert.equal(dlRes.ok, true);
  const snapAfterDl = core.getSnapshot();
  assert.equal(snapAfterDl.library_count, initialCount + 1);
  assert.equal(snapAfterDl.last_batch_summary.completed_count, 1);
});

test("generatePlayableWavBuffer and parseLrcLines produce valid output", () => {
  const wav = generatePlayableWavBuffer(1);
  assert.equal(wav.toString("ascii", 0, 4), "RIFF");
  assert.equal(wav.toString("ascii", 8, 12), "WAVE");
  assert.ok(wav.length > 44);

  const lrc = parseLrcLines("[00:01.50] Primeira linha\n[00:05.00] Segunda linha");
  assert.equal(lrc.length, 2);
  assert.equal(lrc[0].time_ms, 1500);
  assert.equal(lrc[0].text, "Primeira linha");
  assert.equal(formatDuration(225), "03:45");
});
