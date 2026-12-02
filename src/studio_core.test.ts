import test from "node:test";
import assert from "node:assert/strict";
import {
  inferOriginFromArtist,
  buildTargetRelativePath,
  parseOmniboxQuery,
  parseLrcLines,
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
