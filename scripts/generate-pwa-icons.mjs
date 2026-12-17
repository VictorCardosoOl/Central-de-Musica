import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PUBLIC_DIR = path.resolve(__dirname, "..", "public");

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let k = 0; k < 8; k++) {
      c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function makeChunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeBuf = Buffer.from(type, "ascii");
  const crcBuf = Buffer.alloc(4);
  crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crcBuf]);
}

function encodeRgbaPng(width, height, rgba) {
  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 6; // RGBA
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;

  const stride = width * 4;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0;
    rgba.copy(raw, y * (stride + 1) + 1, y * stride, (y + 1) * stride);
  }
  const idat = zlib.deflateSync(raw, { level: 9 });
  return Buffer.concat([
    sig,
    makeChunk("IHDR", ihdr),
    makeChunk("IDAT", idat),
    makeChunk("IEND", Buffer.alloc(0)),
  ]);
}

function sdRoundedBox(px, py, cx, cy, hw, hh, r) {
  const dx = Math.abs(px - cx) - (hw - r);
  const dy = Math.abs(py - cy) - (hh - r);
  const outside = Math.hypot(Math.max(dx, 0), Math.max(dy, 0));
  const inside = Math.min(Math.max(dx, dy), 0);
  return outside + inside - r;
}

function smoothstep(edge0, edge1, x) {
  const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

/**
 * Renders the Central Studio Deep Petrol studio icon.
 * When maskable=true, uses full-bleed solid Deep Petrol canvas with generous 18% safe-zone inset
 * so Android circular/squircle masks never clip the acoustic bars.
 */
function renderCentralIcon(size, { maskable = false, rounded = true } = {}) {
  const rgba = Buffer.alloc(size * size * 4);
  const aa = 1.15 / size;
  const scale = maskable ? 0.66 : 0.86;

  // 5 architectural acoustic bars (normalized around 0.5, 0.5)
  const bars = [
    { x: -0.27, h: 0.17, color: [159, 212, 218], alpha: 0.82 },
    { x: -0.135, h: 0.42, color: [196, 232, 237], alpha: 0.94 },
    { x: 0.0, h: 0.6, color: [255, 255, 255], alpha: 1.0 },
    { x: 0.135, h: 0.36, color: [196, 232, 237], alpha: 0.94 },
    { x: 0.27, h: 0.23, color: [159, 212, 218], alpha: 0.82 },
  ];
  const barHalfW = 0.038 * scale;

  for (let py = 0; py < size; py++) {
    const ny = (py + 0.5) / size;
    for (let px = 0; px < size; px++) {
      const nx = (px + 0.5) / size;

      // Outer squircle / full-bleed mask
      let bgAlpha = 1;
      let rimBoost = 0;
      if (!maskable && rounded) {
        const dBox = sdRoundedBox(nx, ny, 0.5, 0.5, 0.47, 0.47, 0.115);
        bgAlpha = 1 - smoothstep(-aa, aa, dBox);
        if (Math.abs(dBox + 0.01) < 0.009) {
          rimBoost = 1 - smoothstep(0.002, 0.009, Math.abs(dBox + 0.01));
        }
      }

      if (bgAlpha <= 0.001) continue;

      // Deep Petrol diagonal gradient + subtle radial glow
      const diag = Math.max(0, Math.min(1, nx * 0.55 + ny * 0.65));
      const rad = Math.hypot(nx - 0.32, ny - 0.28);
      const glow = Math.max(0, 1 - rad * 1.45) * 0.35;

      let r = lerp(13, 4, diag) + glow * 34;
      let g = lerp(78, 25, diag) + glow * 86;
      let b = lerp(94, 32, diag) + glow * 94;

      if (rimBoost > 0) {
        r = lerp(r, 159, rimBoost * 0.26);
        g = lerp(g, 212, rimBoost * 0.26);
        b = lerp(b, 218, rimBoost * 0.26);
      }

      // Subtle inner precision vinyl ring
      const dRing = Math.abs(Math.hypot(nx - 0.5, ny - 0.5) - 0.37 * scale);
      if (dRing < 0.006) {
        const ringA = (1 - smoothstep(0.001, 0.006, dRing)) * 0.14;
        r = lerp(r, 159, ringA);
        g = lerp(g, 212, ringA);
        b = lerp(b, 218, ringA);
      }

      // Draw the 5 rounded acoustic mastering bars
      for (const bar of bars) {
        const bx = 0.5 + bar.x * scale;
        const bh = (bar.h * 0.5) * scale;
        const d = sdRoundedBox(nx, ny, bx, 0.5, barHalfW, bh, barHalfW);
        const cov = (1 - smoothstep(-aa, aa, d)) * bar.alpha;
        if (cov > 0.001) {
          r = lerp(r, bar.color[0], cov);
          g = lerp(g, bar.color[1], cov);
          b = lerp(b, bar.color[2], cov);
        }
      }

      const idx = (py * size + px) * 4;
      rgba[idx] = Math.max(0, Math.min(255, Math.round(r)));
      rgba[idx + 1] = Math.max(0, Math.min(255, Math.round(g)));
      rgba[idx + 2] = Math.max(0, Math.min(255, Math.round(b)));
      rgba[idx + 3] = Math.max(0, Math.min(255, Math.round(bgAlpha * 255)));
    }
  }

  return encodeRgbaPng(size, size, rgba);
}

fs.mkdirSync(PUBLIC_DIR, { recursive: true });

const targets = [
  { file: "pwa-192x192.png", size: 192, opts: { maskable: false, rounded: true } },
  { file: "pwa-512x512.png", size: 512, opts: { maskable: false, rounded: true } },
  { file: "pwa-maskable-512x512.png", size: 512, opts: { maskable: true, rounded: false } },
  { file: "apple-touch-icon.png", size: 180, opts: { maskable: false, rounded: false } },
];

for (const t of targets) {
  const out = path.join(PUBLIC_DIR, t.file);
  fs.writeFileSync(out, renderCentralIcon(t.size, t.opts));
  console.log(`Generated ${t.file} (${t.size}x${t.size})`);
}
