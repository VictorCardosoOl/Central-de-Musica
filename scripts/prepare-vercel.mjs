import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const PUBLIC_DIR = path.join(ROOT, "public");

function copyDir(src, dest) {
  if (!fs.existsSync(src)) return;
  fs.mkdirSync(dest, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const srcPath = path.join(src, entry.name);
    const destPath = path.join(dest, entry.name);
    if (entry.isDirectory()) {
      copyDir(srcPath, destPath);
    } else {
      fs.copyFileSync(srcPath, destPath);
    }
  }
}

function copyFileIfExists(src, dest) {
  if (!fs.existsSync(src)) return;
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.copyFileSync(src, dest);
}

// 1. Copy Landing Page entry and assets into public/ (so Vercel serves / directly)
copyFileIfExists(path.join(ROOT, "apps", "web", "landing", "index.html"), path.join(PUBLIC_DIR, "index.html"));
copyDir(path.join(ROOT, "apps", "web", "landing"), path.join(PUBLIC_DIR, "landing"));

// 2. Copy Shared Studio Web App UI into public/app/ (so Vercel serves /app/)
copyDir(path.join(ROOT, "packages", "studio-ui"), path.join(PUBLIC_DIR, "app"));

// 3. Copy ONLY the required Lenis & GSAP vendor scripts into public/vendor/
const vendorDir = path.join(PUBLIC_DIR, "vendor");
if (fs.existsSync(vendorDir)) {
  fs.rmSync(vendorDir, { recursive: true, force: true });
}
copyFileIfExists(
  path.join(ROOT, "node_modules", "lenis", "dist", "lenis.min.js"),
  path.join(vendorDir, "lenis", "lenis.min.js")
);
copyFileIfExists(
  path.join(ROOT, "node_modules", "gsap", "dist", "gsap.min.js"),
  path.join(vendorDir, "gsap", "gsap.min.js")
);
copyFileIfExists(
  path.join(ROOT, "node_modules", "gsap", "dist", "ScrollTrigger.min.js"),
  path.join(vendorDir, "gsap", "ScrollTrigger.min.js")
);

// 4. Copy generated editorial imagery and sitemap.xml
copyDir(path.join(ROOT, "apps", "web", "assets", "images"), path.join(PUBLIC_DIR, "src", "assets", "images"));
copyFileIfExists(path.join(ROOT, "sitemap.xml"), path.join(PUBLIC_DIR, "sitemap.xml"));

console.log("Prepared public/ bundle for Vercel and local serving.");
