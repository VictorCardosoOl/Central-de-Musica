/* Central Studio — Landing Page Motion, Spherical Capsule Hover, Interactive DSP & FAQ */
(function () {
  "use strict";

  const REDUCED_MOTION =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const IS_TOUCH =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(pointer: coarse)").matches;

  const DSP_PRESETS = {
    flat: {
      label: "Flat Studio",
      low: 0,
      mid: 0,
      air: 0,
      note: "Resposta linear de referência para conferência fiel da mixagem original.",
    },
    vinyl: {
      label: "Warm Vinyl",
      low: 3.5,
      mid: 1.0,
      air: -2.0,
      note: "Graves encorpados em 80 Hz com agudos sedosos de toca-discos analógico.",
    },
    vocal: {
      label: "Vocal & Mid",
      low: -1.5,
      mid: 4.0,
      air: 1.5,
      note: "Realce acústico em 1.2 kHz para destacar voz, violão e letras sincronizadas.",
    },
    air: {
      label: "Hi-Fi Air",
      low: 2.0,
      mid: -1.0,
      air: 4.5,
      note: "Extensão cristalina em 10 kHz preservando palco estéreo e dinâmica.",
    },
  };

  let activePreset = "vinyl";

  function buildEqPath(low, mid, air) {
    // Map -12..+12 dB to SVG y (baseline y=90, range 32..148)
    const toY = (db) => 90 - db * 7.5;
    const yL = toY(low);
    const yM = toY(mid);
    const yA = toY(air);
    return `M 16 ${yL.toFixed(1)} C 95 ${yL.toFixed(1)}, 145 ${yM.toFixed(1)}, 240 ${yM.toFixed(1)} C 335 ${yM.toFixed(1)}, 385 ${yA.toFixed(1)}, 464 ${yA.toFixed(1)}`;
  }

  function formatDb(val) {
    const sign = val > 0 ? "+" : "";
    return `${sign}${val.toFixed(1)} dB`;
  }

  function renderStudioTab(key) {
    const stage = document.getElementById("lp-studio-stage");
    if (!stage) return;

    if (key === "master") {
      stage.innerHTML = `
        <div class="lp-specimen-grid">
          <div class="lp-specimen-copy">
            <span class="lp-specimen-kicker">Pipeline de Masterização</span>
            <h3 class="lp-specimen-title">Conversão limpa, volume nivelado e tags definitivas.</h3>
            <p class="lp-specimen-desc">
              Cada faixa atravessa cinco estágios automáticos antes de chegar à sua biblioteca — eliminando variações bruscas de volume entre álbuns antigos e lançamentos atuais.
            </p>
            <dl class="lp-dark-ledger">
              <div><dt>Padrão de loudness</dt><dd>EBU R128 · -14.0 LUFS</dd></div>
              <div><dt>Teto dinâmico</dt><dd>True Peak -1.0 dBTP</dd></div>
              <div><dt>Arte embutida</dt><dd>1000×1000 px · 1:1</dd></div>
              <div><dt>Metadados</dt><dd>ID3v2.4 · Vorbis · SYLT</dd></div>
            </dl>
          </div>
          <div class="lp-specimen-visual" data-tilt="4.5">
            <ol class="lp-signal-steps">
              <li><span class="lp-sig-idx">01</span><span class="lp-sig-name">Extração paralela na melhor fonte</span><span class="lp-sig-spec">yt-dlp · multi-link</span></li>
              <li><span class="lp-sig-idx">02</span><span class="lp-sig-name">Normalização acústica de dois passos</span><span class="lp-sig-spec">FFmpeg loudnorm</span></li>
              <li><span class="lp-sig-idx">03</span><span class="lp-sig-name">Recorte quadrado oficial sem bordas</span><span class="lp-sig-spec">1000×1000 · APIC</span></li>
              <li><span class="lp-sig-idx">04</span><span class="lp-sig-name">Sincronização de letras cronometradas</span><span class="lp-sig-spec">.LRC + tag SYLT</span></li>
              <li><span class="lp-sig-idx">05</span><span class="lp-sig-name">Auditoria espectral de fidelidade</span><span class="lp-sig-spec">Corte verificado 20 kHz</span></li>
            </ol>
            <div class="lp-stage-foot">
              <span>O mesmo fluxo do desktop pronto para inspecionar no navegador.</span>
              <a href="/app/?autostart=1" class="lp-btn lp-btn-primary lp-btn-sm">
                <span>Abrir no Web App</span>
              </a>
            </div>
          </div>
        </div>
      `;
      return;
    }

    if (key === "archive") {
      stage.innerHTML = `
        <div class="lp-specimen-grid">
          <div class="lp-specimen-copy">
            <span class="lp-specimen-kicker">Catalogação Arquivística</span>
            <h3 class="lp-specimen-title">Pastas legíveis no carro, pendrive ou player Hi-Fi.</h3>
            <p class="lp-specimen-desc">
              O organizador separa repertório nacional e internacional, detecta faixas repetidas antes de gravar e mantém seu disco livre de nomes quebrados ou capas faltando.
            </p>
            <dl class="lp-dark-ledger">
              <div><dt>Raiz padrão</dt><dd>Músicas\\CentralDeMusica</dd></div>
              <div><dt>Separação automática</dt><dd>Nacional / Internacional</dd></div>
              <div><dt>Duplicatas</dt><dd>Fingerprint + versão ao vivo</dd></div>
              <div><dt>Integridade</dt><dd>Não apaga arquivos originais</dd></div>
            </dl>
          </div>
          <div class="lp-specimen-visual" data-tilt="4.5">
            <div class="lp-eq-header">
              <span class="lp-eq-caption">Exemplo de Árvore Gerada</span>
              <span class="lp-eq-readout">Modo não-destrutivo</span>
            </div>
            <ul class="lp-tree-list">
              <li>Músicas\\CentralDeMusica\\</li>
              <li>├── <span class="lp-tree-accent">Nacional</span>\\Legião Urbana\\Dois (1986)\\</li>
              <li>│   ├── 01 - Tempo Perdido.mp3</li>
              <li>│   └── 01 - Tempo Perdido.lrc</li>
              <li>└── <span class="lp-tree-accent">Internacional</span>\\Daft Punk\\Random Access Memories (2013)\\</li>
              <li>    ├── 01 - Instant Crush.flac</li>
              <li>    └── cover.jpg  (1000×1000 · 1:1)</li>
            </ul>
            <div class="lp-stage-foot">
              <span>Compatível com importação de CDs e pastas locais no Windows.</span>
              <a href="#instalar" class="lp-btn lp-btn-primary lp-btn-sm">
                <span>Baixar para Windows</span>
              </a>
            </div>
          </div>
        </div>
      `;
      return;
    }

    // Default: Player & DSP Interactive Curve
    const preset = DSP_PRESETS[activePreset] || DSP_PRESETS.vinyl;
    const curveD = buildEqPath(preset.low, preset.mid, preset.air);
    const fillD = `${curveD} L 464 164 L 16 164 Z`;
    const toY = (db) => (90 - db * 7.5).toFixed(1);

    const presetButtons = Object.entries(DSP_PRESETS)
      .map(
        ([id, p]) =>
          `<button type="button" class="lp-preset-capsule${id === activePreset ? " is-active" : ""}" data-dsp-preset="${id}">${p.label}</button>`
      )
      .join("");

    stage.innerHTML = `
      <div class="lp-specimen-grid">
        <div class="lp-specimen-copy">
          <span class="lp-specimen-kicker">Web Audio DSP · Equalizador 3 Bandas</span>
          <h3 class="lp-specimen-title">Experimente a curva acústica antes mesmo de instalar.</h3>
          <p class="lp-specimen-desc" id="lp-dsp-note">${preset.note}</p>
          <dl class="lp-dark-ledger">
            <div><dt>Graves · Low-shelf 80 Hz</dt><dd id="lp-dsp-low">${formatDb(preset.low)}</dd></div>
            <div><dt>Médios · Peaking 1.2 kHz</dt><dd id="lp-dsp-mid">${formatDb(preset.mid)}</dd></div>
            <div><dt>Brilho · High-shelf 10 kHz</dt><dd id="lp-dsp-air">${formatDb(preset.air)}</dd></div>
            <div><dt>Atalho de busca</dt><dd>Ctrl + K · Paleta instantânea</dd></div>
          </dl>
        </div>

        <div class="lp-specimen-visual" data-tilt="4.5">
          <div class="lp-eq-header">
            <span class="lp-eq-caption">Curva de Resposta em Frequência</span>
            <span class="lp-eq-readout" id="lp-dsp-readout">80 Hz ${formatDb(preset.low)} · 1.2 kHz ${formatDb(preset.mid)} · 10 kHz ${formatDb(preset.air)}</span>
          </div>

          <svg class="lp-eq-svg" viewBox="0 0 480 180" role="img" aria-label="Curva de equalização 3 bandas do Central Studio">
            <defs>
              <linearGradient id="eqStrokeGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stop-color="#0B3B2E" />
                <stop offset="36%" stop-color="#115E49" />
                <stop offset="68%" stop-color="#0D4E5E" />
                <stop offset="100%" stop-color="#2FA39A" />
              </linearGradient>
              <linearGradient id="eqFillGrad" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#0B3B2E" stop-opacity="0.18" />
                <stop offset="50%" stop-color="#0D4E5E" stop-opacity="0.18" />
                <stop offset="100%" stop-color="#67C4BA" stop-opacity="0.04" />
              </linearGradient>
            </defs>
            <!-- Grid lines -->
            <line x1="16" y1="36" x2="464" y2="36" stroke="rgba(8,28,27,0.08)" stroke-dasharray="3 4" />
            <line x1="16" y1="90" x2="464" y2="90" stroke="rgba(8,28,27,0.22)" />
            <line x1="16" y1="144" x2="464" y2="144" stroke="rgba(8,28,27,0.08)" stroke-dasharray="3 4" />
            <line x1="88" y1="22" x2="88" y2="156" stroke="rgba(8,28,27,0.07)" />
            <line x1="240" y1="22" x2="240" y2="156" stroke="rgba(8,28,27,0.07)" />
            <line x1="392" y1="22" x2="392" y2="156" stroke="rgba(8,28,27,0.07)" />

            <path id="lp-eq-fill" d="${fillD}" fill="url(#eqFillGrad)" />
            <path id="lp-eq-curve" d="${curveD}" fill="none" stroke="url(#eqStrokeGrad)" stroke-width="2.75" stroke-linecap="round" />

            <circle id="lp-eq-dot-low" cx="88" cy="${toY(preset.low)}" r="5" fill="#0B3B2E" stroke="#FFFFFF" stroke-width="2" />
            <circle id="lp-eq-dot-mid" cx="240" cy="${toY(preset.mid)}" r="5" fill="#0D4E5E" stroke="#FFFFFF" stroke-width="2" />
            <circle id="lp-eq-dot-air" cx="392" cy="${toY(preset.air)}" r="5" fill="#2FA39A" stroke="#FFFFFF" stroke-width="2" />

            <text x="88" y="173" fill="#3D5252" font-family="JetBrains Mono, monospace" font-size="10.5" text-anchor="middle">80 Hz</text>
            <text x="240" y="173" fill="#3D5252" font-family="JetBrains Mono, monospace" font-size="10.5" text-anchor="middle">1.2 kHz</text>
            <text x="392" y="173" fill="#3D5252" font-family="JetBrains Mono, monospace" font-size="10.5" text-anchor="middle">10 kHz</text>
          </svg>

          <div class="lp-eq-presets" role="group" aria-label="Perfis de equalização">
            ${presetButtons}
          </div>

          <div class="lp-stage-foot">
            <span>Equalizador Biquad real ativo dentro do aplicativo web instalável.</span>
            <a href="/app/?autostart=1" class="lp-btn lp-btn-primary lp-btn-sm">
              <span>Testar no Player</span>
            </a>
          </div>
        </div>
      </div>
    `;

    const eqState = { low: preset.low, mid: preset.mid, air: preset.air };

    const paintEqState = () => {
      const d = buildEqPath(eqState.low, eqState.mid, eqState.air);
      const curve = document.getElementById("lp-eq-curve");
      const fill = document.getElementById("lp-eq-fill");
      const dotL = document.getElementById("lp-eq-dot-low");
      const dotM = document.getElementById("lp-eq-dot-mid");
      const dotA = document.getElementById("lp-eq-dot-air");
      if (curve) curve.setAttribute("d", d);
      if (fill) fill.setAttribute("d", `${d} L 464 164 L 16 164 Z`);
      if (dotL) dotL.setAttribute("cy", toY(eqState.low));
      if (dotM) dotM.setAttribute("cy", toY(eqState.mid));
      if (dotA) dotA.setAttribute("cy", toY(eqState.air));
    };

    stage.querySelectorAll("[data-dsp-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextId = btn.getAttribute("data-dsp-preset");
        if (!nextId || !DSP_PRESETS[nextId]) return;
        activePreset = nextId;
        const p = DSP_PRESETS[nextId];

        stage.querySelectorAll("[data-dsp-preset]").forEach((b) => {
          b.classList.toggle("is-active", b === btn);
        });

        const noteEl = document.getElementById("lp-dsp-note");
        const lowEl = document.getElementById("lp-dsp-low");
        const midEl = document.getElementById("lp-dsp-mid");
        const airEl = document.getElementById("lp-dsp-air");
        const readout = document.getElementById("lp-dsp-readout");
        if (noteEl) noteEl.textContent = p.note;
        if (lowEl) lowEl.textContent = formatDb(p.low);
        if (midEl) midEl.textContent = formatDb(p.mid);
        if (airEl) airEl.textContent = formatDb(p.air);
        if (readout) readout.textContent = `80 Hz ${formatDb(p.low)} · 1.2 kHz ${formatDb(p.mid)} · 10 kHz ${formatDb(p.air)}`;

        if (window.gsap && !REDUCED_MOTION) {
          window.gsap.to(eqState, {
            low: p.low,
            mid: p.mid,
            air: p.air,
            duration: 0.55,
            ease: "power3.out",
            overwrite: true,
            onUpdate: paintEqState,
          });
        } else {
          eqState.low = p.low;
          eqState.mid = p.mid;
          eqState.air = p.air;
          paintEqState();
        }
      });
    });
  }

  function initStudioTabs() {
    renderStudioTab("dsp");
    bindTiltCards();
    const buttons = document.querySelectorAll("[data-spec-tab]");
    buttons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-spec-tab");
        buttons.forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        renderStudioTab(key);
        bindTiltCards();
      });
    });
  }

  function lenisExpoOut(t) {
    const c = Math.max(0, Math.min(1, t));
    return Math.min(1, 1.001 - Math.pow(2, -10 * c));
  }

  function createSpring(initial, cfg, onUpdate) {
    let val = initial;
    let vel = 0;
    let target = initial;
    let raf = 0;
    let last = 0;

    function tick(ts) {
      if (!last) last = ts;
      const dt = Math.max(0.001, Math.min(0.05, (ts - last) / 1000));
      last = ts;
      const h = dt / 4;
      for (let i = 0; i < 4; i++) {
        const f = -cfg.stiffness * (val - target) - cfg.damping * vel;
        vel += (f / cfg.mass) * h;
        val += vel * h;
      }
      if (Math.abs(target - val) <= cfg.restDelta && Math.abs(vel) <= cfg.restDelta * 10) {
        val = target;
        vel = 0;
        raf = 0;
        last = 0;
        onUpdate(val);
        return;
      }
      onUpdate(val);
      raf = window.requestAnimationFrame(tick);
    }

    return {
      set(next, immediate) {
        target = next;
        if (immediate || REDUCED_MOTION) {
          if (raf) window.cancelAnimationFrame(raf);
          raf = 0;
          last = 0;
          vel = 0;
          val = next;
          onUpdate(val);
          return;
        }
        if (!raf) {
          last = 0;
          raf = window.requestAnimationFrame(tick);
        }
      },
    };
  }

  let lenis = null;
  let mainRafId = 0;
  let gsapCtx = null;
  let isCurtainBusy = false;
  let modalLenis = null;
  let modalRafId = 0;
  let modalTimerId = 0;

  function navigateWithCurtain(target, offsetPx) {
    const offset = typeof offsetPx === "number" ? offsetPx : -74;
    if (!target) return;
    const curtain = document.getElementById("lp-page-curtain");
    const mark = curtain ? curtain.querySelector(".lp-curtain-mark") : null;

    if (!curtain || REDUCED_MOTION || !window.gsap || isCurtainBusy) {
      if (lenis && !REDUCED_MOTION) {
        lenis.scrollTo(target, { offset, duration: 1.4 });
      } else {
        target.scrollIntoView({ behavior: REDUCED_MOTION ? "auto" : "smooth" });
      }
      return;
    }

    isCurtainBusy = true;
    const gsap = window.gsap;
    curtain.classList.add("is-active");
    gsap.set(curtain, { scaleY: 0, transformOrigin: "bottom center" });
    if (mark) gsap.set(mark, { y: 20, opacity: 0 });

    const tl = gsap.timeline({
      onComplete: () => {
        curtain.classList.remove("is-active");
        isCurtainBusy = false;
        if (window.ScrollTrigger) window.ScrollTrigger.refresh();
      },
    });

    tl.to(curtain, {
      scaleY: 1,
      duration: 0.48,
      ease: "power4.inOut",
    });

    if (mark) {
      tl.to(mark, { y: 0, opacity: 0.24, duration: 0.24, ease: "power3.out" }, "-=0.2");
    }

    tl.add(() => {
      if (lenis) {
        lenis.scrollTo(target, { offset, immediate: true, force: true });
      } else {
        const y = Math.max(0, target.getBoundingClientRect().top + window.scrollY + offset);
        window.scrollTo(0, y);
      }
    });

    if (mark) {
      tl.to(mark, { y: -20, opacity: 0, duration: 0.22, ease: "power2.in" });
    }

    tl.set(curtain, { transformOrigin: "top center" }).to(curtain, {
      scaleY: 0,
      duration: 0.52,
      ease: "power4.inOut",
    });
  }

  function initPreloader() {
    const preloader = document.getElementById("lp-preloader");
    if (!preloader) return;

    const params = new URLSearchParams(window.location.search);
    const skipParam = params.get("autostart") === "1" || params.get("nopreloader") === "1";
    let alreadySeen = false;
    try {
      alreadySeen = window.sessionStorage.getItem("cs_lp_preloader_done") === "1";
    } catch (_e) {
      alreadySeen = false;
    }

    if (
      document.documentElement.classList.contains("lp-skip-preloader") ||
      REDUCED_MOTION ||
      skipParam ||
      alreadySeen ||
      !window.gsap
    ) {
      preloader.classList.add("is-dismissed");
      preloader.setAttribute("aria-hidden", "true");
      return;
    }

    try {
      window.sessionStorage.setItem("cs_lp_preloader_done", "1");
    } catch (_e) {
      // Ignore private browsing storage restrictions
    }

    preloader.classList.remove("is-dismissed");
    preloader.setAttribute("aria-hidden", "false");
    if (lenis && typeof lenis.stop === "function") lenis.stop();
    document.body.style.overflow = "hidden";

    const gsap = window.gsap;
    const lines = preloader.querySelectorAll(".lp-preloader-hairline");
    const kicker = preloader.querySelector(".lp-preloader-kicker");
    const brand = preloader.querySelector(".lp-preloader-brand");
    const barFill = preloader.querySelector(".lp-preloader-bar-fill");
    const counter = preloader.querySelector(".lp-preloader-counter");
    const counterState = { val: 0 };

    const tl = gsap.timeline({
      onComplete: () => {
        preloader.classList.add("is-dismissed");
        preloader.setAttribute("aria-hidden", "true");
        document.body.style.overflow = "";
        if (lenis && typeof lenis.start === "function") lenis.start();
        if (window.ScrollTrigger) window.ScrollTrigger.refresh();
      },
    });

    tl.fromTo(lines, { scaleX: 0 }, { scaleX: 1, duration: 0.5, ease: "power3.out", stagger: 0.08 })
      .fromTo(kicker, { y: 8, opacity: 0 }, { y: 0, opacity: 1, duration: 0.36, ease: "power3.out" }, "-=0.22")
      .fromTo(
        brand,
        { y: 36, opacity: 0, filter: "blur(12px)" },
        { y: 0, opacity: 1, filter: "blur(0px)", duration: 0.62, ease: "expo.out" },
        "-=0.18"
      )
      .fromTo(barFill, { scaleX: 0 }, { scaleX: 1, duration: 0.96, ease: "power2.inOut" }, "-=0.12")
      .to(
        counterState,
        {
          val: 100,
          duration: 0.96,
          ease: "power2.inOut",
          onUpdate: () => {
            if (counter) counter.textContent = String(Math.round(counterState.val)).padStart(3, "0");
          },
        },
        "<"
      )
      .to({}, { duration: 0.16 })
      .to(preloader, {
        clipPath: "inset(0% 0% 100% 0%)",
        duration: 0.84,
        ease: "power4.inOut",
      });
  }

  function initSmoothScroll() {
    if (window.gsap && window.ScrollTrigger) {
      window.gsap.registerPlugin(window.ScrollTrigger);
    }

    if (!REDUCED_MOTION && typeof window.Lenis === "function") {
      lenis = new window.Lenis({
        duration: 1.5,
        easing: lenisExpoOut,
        orientation: "vertical",
        gestureOrientation: "vertical",
        smoothWheel: true,
        wheelMultiplier: 0.9,
        touchMultiplier: 1.5,
      });

      if (window.ScrollTrigger) {
        const instance = lenis;
        instance.on("scroll", window.ScrollTrigger.update);
        window.ScrollTrigger.scrollerProxy(document.documentElement, {
          scrollTop(value) {
            if (arguments.length && instance) {
              instance.scrollTo(value, { immediate: true, force: true });
            }
            return instance ? instance.scroll : window.scrollY;
          },
          getBoundingClientRect() {
            return {
              top: 0,
              left: 0,
              width: window.innerWidth,
              height: window.innerHeight,
            };
          },
          pinType: document.documentElement.style.transform ? "transform" : "fixed",
        });
      }

      const raf = (time) => {
        if (!lenis) return;
        lenis.raf(time);
        mainRafId = window.requestAnimationFrame(raf);
      };
      mainRafId = window.requestAnimationFrame(raf);

      window.addEventListener("pagehide", () => {
        if (mainRafId) window.cancelAnimationFrame(mainRafId);
        mainRafId = 0;
        if (gsapCtx) {
          gsapCtx.revert();
          gsapCtx = null;
        }
        if (lenis) {
          try {
            lenis.destroy();
          } catch (_e) {
            // Ignore cleanup error
          }
          lenis = null;
        }
      });
    }

    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
      // Drawer links handle their own close + curtain sequence
      if (anchor.closest("#lp-mobile-drawer")) return;
      anchor.addEventListener("click", (e) => {
        const id = anchor.getAttribute("href");
        if (!id || id === "#") return;
        const target = document.querySelector(id);
        if (!target) return;
        e.preventDefault();

        if (id === "#topo") {
          if (lenis && !REDUCED_MOTION) lenis.scrollTo(0, { duration: 1.5 });
          else window.scrollTo({ top: 0, behavior: REDUCED_MOTION ? "auto" : "smooth" });
          return;
        }

        if (lenis && !REDUCED_MOTION) {
          lenis.scrollTo(target, { offset: -74, duration: 1.15 });
        } else {
          target.scrollIntoView({ behavior: REDUCED_MOTION ? "auto" : "smooth" });
        }
      });
    });
  }

  function initScrollProgressAndHeader() {
    const bar = document.getElementById("lp-scroll-progress");
    const header = document.getElementById("lp-header");
    const nav = document.getElementById("lp-nav");
    const indicator = document.getElementById("lp-nav-indicator");
    const navLinks = nav ? Array.from(nav.querySelectorAll(".lp-nav-link[data-nav-target]")) : [];
    const sections = navLinks
      .map((link) => ({
        id: link.dataset.navTarget,
        link,
        el: document.getElementById(link.dataset.navTarget || ""),
      }))
      .filter((item) => item.el);

    let lastY = 0;
    let hidden = false;
    let activeLink = null;
    let hoveredLink = null;
    let indCurX = 0;
    let indCurW = 0;
    let indReady = false;
    const indSpringCfg = { stiffness: 420, damping: 34, mass: 0.72, restDelta: 0.05 };
    const paintIndicator = () => {
      if (!indicator) return;
      indicator.style.width = `${Math.max(0, indCurW).toFixed(2)}px`;
      indicator.style.transform = `translate3d(${indCurX.toFixed(2)}px, 0, 0)`;
    };
    const indSpringX = indicator
      ? createSpring(0, indSpringCfg, (v) => {
          indCurX = v;
          paintIndicator();
        })
      : null;
    const indSpringW = indicator
      ? createSpring(0, indSpringCfg, (v) => {
          indCurW = v;
          paintIndicator();
        })
      : null;

    const positionIndicator = (targetLink, immediate) => {
      if (!indicator || !nav || !indSpringX || !indSpringW) return;
      if (!targetLink) {
        indicator.classList.remove("is-visible");
        indReady = false;
        return;
      }
      const navRect = nav.getBoundingClientRect();
      const linkRect = targetLink.getBoundingClientRect();
      if (!linkRect.width) return;
      const offsetX = linkRect.left - navRect.left;
      const snap = Boolean(immediate || !indReady || REDUCED_MOTION);
      indReady = true;
      indSpringX.set(offsetX, snap);
      indSpringW.set(linkRect.width, snap);
      indicator.classList.add("is-visible");
    };

    const setActiveLink = (nextLink) => {
      if (activeLink === nextLink) return;
      activeLink = nextLink;
      navLinks.forEach((l) => {
        const isCur = l === nextLink;
        l.classList.toggle("is-active", isCur);
        if (isCur) l.setAttribute("aria-current", "location");
        else l.removeAttribute("aria-current");
      });
      if (!hoveredLink) positionIndicator(activeLink);
    };

    navLinks.forEach((link) => {
      link.addEventListener("pointerenter", () => {
        hoveredLink = link;
        positionIndicator(link);
      });
      link.addEventListener("focus", () => {
        hoveredLink = link;
        positionIndicator(link);
      });
    });

    if (nav) {
      nav.addEventListener("pointerleave", () => {
        hoveredLink = null;
        positionIndicator(activeLink);
      });
      nav.addEventListener("focusout", (e) => {
        if (!nav.contains(e.relatedTarget)) {
          hoveredLink = null;
          positionIndicator(activeLink);
        }
      });
    }

    const updateScrollSpy = () => {
      if (!sections.length) return;
      const y = lenis ? lenis.scroll : window.scrollY;
      if (y < 240) {
        setActiveLink(null);
        return;
      }
      const probe = y + window.innerHeight * 0.34;
      let matched = sections[0].link;
      for (const sec of sections) {
        const top = sec.el.getBoundingClientRect().top + window.scrollY;
        if (probe >= top) matched = sec.link;
      }
      setActiveLink(matched);
    };

    const progressSpring = bar
      ? createSpring(0, { stiffness: 100, damping: 30, mass: 1, restDelta: 0.001 }, (v) => {
          bar.style.transform = `scaleX(${Math.max(0, Math.min(1, v)).toFixed(4)})`;
        })
      : null;

    const setHidden = (next) => {
      if (!header || hidden === next) return;
      if (document.body.classList.contains("lp-drawer-open") && next) return;
      hidden = next;
      header.classList.toggle("is-hidden", next);
    };

    const onScroll = () => {
      const y = lenis ? lenis.scroll : window.scrollY;
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      if (progressSpring) progressSpring.set(Math.max(0, Math.min(1, y / max)));
      if (header) header.classList.toggle("is-scrolled", y > 36);
      updateScrollSpy();

      const delta = y - lastY;
      if (y < 140) setHidden(false);
      else if (delta > 8 && y > 260) setHidden(true);
      else if (delta < -6) setHidden(false);
      lastY = y;
    };

    if (lenis) lenis.on("scroll", onScroll);
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", () => positionIndicator(hoveredLink || activeLink, true), { passive: true });
    window.addEventListener(
      "pointermove",
      (e) => {
        if (e.clientY <= 84 && hidden) setHidden(false);
      },
      { passive: true }
    );
    onScroll();
  }

  function initMobileDrawer() {
    const toggle = document.getElementById("lp-menu-toggle");
    const drawer = document.getElementById("lp-mobile-drawer");
    const closeBtn = document.getElementById("lp-drawer-close");
    const backdrop = document.getElementById("lp-drawer-backdrop");
    if (!toggle || !drawer) return;

    let open = false;

    const setOpen = (next) => {
      if (open === next) return;
      open = next;
      drawer.classList.toggle("is-open", open);
      drawer.setAttribute("aria-hidden", open ? "false" : "true");
      toggle.classList.toggle("is-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Fechar menu de navegação" : "Abrir menu de navegação");
      document.body.classList.toggle("lp-drawer-open", open);

      if (open) {
        document.body.style.overflow = "hidden";
        if (lenis && typeof lenis.stop === "function") lenis.stop();
        if (closeBtn) closeBtn.focus();
      } else {
        document.body.style.overflow = "";
        if (lenis && typeof lenis.start === "function") lenis.start();
        toggle.focus();
      }
    };

    toggle.addEventListener("click", () => setOpen(!open));
    if (closeBtn) closeBtn.addEventListener("click", () => setOpen(false));
    if (backdrop) backdrop.addEventListener("click", () => setOpen(false));

    drawer.querySelectorAll("a[href]").forEach((a) => {
      a.addEventListener("click", (e) => {
        const href = a.getAttribute("href") || "";
        setOpen(false);
        if (href.startsWith("#") && href.length > 1) {
          const target = document.querySelector(href);
          if (target) {
            e.preventDefault();
            window.setTimeout(() => {
              if (lenis && !REDUCED_MOTION) lenis.scrollTo(target, { offset: -74, duration: 1.1 });
              else target.scrollIntoView({ behavior: REDUCED_MOTION ? "auto" : "smooth" });
            }, 180);
          }
        }
      });
    });

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && open) setOpen(false);
    });
  }

  function initFlipLinks() {
    document.querySelectorAll("[data-flip-link]").forEach((el) => {
      if (el.dataset.flipReady === "1") return;
      const text = (el.textContent || "").trim();
      if (!text) return;
      el.dataset.flipReady = "1";
      el.setAttribute("aria-label", text);
      el.classList.add("flip-link-host");

      const frag = document.createDocumentFragment();
      Array.from(text).forEach((ch, idx) => {
        const slot = document.createElement("span");
        slot.className = "flip-char-slot";
        slot.setAttribute("aria-hidden", "true");
        slot.style.setProperty("--flip-delay", `${(idx * 0.024).toFixed(3)}s`);

        const safe = ch === " " ? "\u00A0" : ch;
        const top = document.createElement("span");
        top.className = "flip-char-layer is-primary";
        top.textContent = safe;

        const bot = document.createElement("span");
        bot.className = "flip-char-layer is-hover";
        bot.textContent = safe;

        slot.appendChild(top);
        slot.appendChild(bot);
        frag.appendChild(slot);
      });
      el.textContent = "";
      el.appendChild(frag);
    });
  }

  function initSphericalButtonsAndMagnetic() {
    const updateSphere = (btn, e) => {
      const r = btn.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const x = Math.max(0, Math.min(r.width, e.clientX - r.left));
      const y = Math.max(0, Math.min(r.height, e.clientY - r.top));
      const farX = Math.max(x, r.width - x);
      const farY = Math.max(y, r.height - y);
      const diam = Math.ceil(Math.hypot(farX, farY) * 2.25);
      btn.style.setProperty("--hx", `${x.toFixed(1)}px`);
      btn.style.setProperty("--hy", `${y.toFixed(1)}px`);
      btn.style.setProperty("--hd", `${diam}px`);
    };

    document.addEventListener(
      "pointermove",
      (e) => {
        const btn = e.target.closest(".lp-btn");
        if (btn && !btn.disabled) updateSphere(btn, e);
      },
      { passive: true }
    );

    if (REDUCED_MOTION || IS_TOUCH) return;

    document.querySelectorAll("[data-magnetic]").forEach((el) => {
      const strength = parseFloat(el.getAttribute("data-magnetic") || "0.24") || 0.24;
      let cx = 0;
      let cy = 0;
      const apply = () => {
        if (Math.abs(cx) < 0.02 && Math.abs(cy) < 0.02) {
          el.style.removeProperty("--mag-x");
          el.style.removeProperty("--mag-y");
        } else {
          el.style.setProperty("--mag-x", `${cx.toFixed(2)}px`);
          el.style.setProperty("--mag-y", `${cy.toFixed(2)}px`);
        }
      };
      const sx = createSpring(0, { damping: 15, stiffness: 150, mass: 0.1, restDelta: 0.01 }, (v) => {
        cx = v;
        apply();
      });
      const sy = createSpring(0, { damping: 15, stiffness: 150, mass: 0.1, restDelta: 0.01 }, (v) => {
        cy = v;
        apply();
      });

      el.addEventListener(
        "pointermove",
        (e) => {
          const r = el.getBoundingClientRect();
          if (!r.width || !r.height) return;
          sx.set(Math.max(-11, Math.min(11, (e.clientX - (r.left + r.width / 2)) * strength)));
          sy.set(Math.max(-8, Math.min(8, (e.clientY - (r.top + r.height / 2)) * strength)));
        },
        { passive: true }
      );
      el.addEventListener(
        "pointerleave",
        () => {
          sx.set(0);
          sy.set(0);
        },
        { passive: true }
      );
    });
  }

  const tiltCleanupMap = new WeakMap();

  function bindTiltCards() {
    if (REDUCED_MOTION || IS_TOUCH) return;
    const tiltCfg = { damping: 20, stiffness: 200, mass: 0.5, restDelta: 0.01 };

    document.querySelectorAll("[data-tilt]").forEach((el) => {
      if (tiltCleanupMap.has(el)) return;
      const maxDeg = parseFloat(el.getAttribute("data-tilt") || "6") || 6;

      if (!el.querySelector(":scope > .lp-tilt-glare")) {
        const glare = document.createElement("span");
        glare.className = "lp-tilt-glare";
        glare.setAttribute("aria-hidden", "true");
        el.appendChild(glare);
      }

      let rx = 0;
      let ry = 0;
      const apply = () => {
        if (Math.abs(rx) < 0.02 && Math.abs(ry) < 0.02) {
          el.style.removeProperty("--tilt-rx");
          el.style.removeProperty("--tilt-ry");
        } else {
          el.style.setProperty("--tilt-rx", `${rx.toFixed(2)}deg`);
          el.style.setProperty("--tilt-ry", `${ry.toFixed(2)}deg`);
        }
      };

      const sRx = createSpring(0, tiltCfg, (v) => {
        rx = v;
        apply();
      });
      const sRy = createSpring(0, tiltCfg, (v) => {
        ry = v;
        apply();
      });

      const onMove = (e) => {
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) return;
        const nx = Math.max(-0.5, Math.min(0.5, (e.clientX - r.left) / r.width - 0.5));
        const ny = Math.max(-0.5, Math.min(0.5, (e.clientY - r.top) / r.height - 0.5));
        el.classList.add("is-tilting");
        sRx.set(-ny * 2 * maxDeg);
        sRy.set(nx * 2 * maxDeg);
        el.style.setProperty("--glare-x", `${((nx + 0.5) * 100).toFixed(1)}%`);
        el.style.setProperty("--glare-y", `${((ny + 0.5) * 100).toFixed(1)}%`);
      };

      const onLeave = () => {
        el.classList.remove("is-tilting");
        sRx.set(0);
        sRy.set(0);
      };

      el.addEventListener("pointermove", onMove, { passive: true });
      el.addEventListener("pointerleave", onLeave, { passive: true });
      tiltCleanupMap.set(el, true);
    });
  }

  function initFloatingControls() {
    const fabWrap = document.getElementById("lp-fab-cta-wrap");
    const backTop = document.getElementById("lp-back-to-top");
    if (!fabWrap && !backTop) return;

    const updateVisibility = () => {
      const y = lenis ? lenis.scroll : window.scrollY;
      const vh = window.innerHeight;
      const sh = document.documentElement.scrollHeight;
      const showFab = y > 500;
      const showTop = sh > vh + 200 && y + vh >= sh - 150;

      if (fabWrap) fabWrap.classList.toggle("is-visible", showFab);
      if (backTop) backTop.classList.toggle("is-visible", showTop);
    };

    if (backTop) {
      backTop.addEventListener("click", () => {
        if (lenis && !REDUCED_MOTION) {
          lenis.scrollTo(0, { duration: 1.5 });
        } else {
          window.scrollTo({ top: 0, behavior: REDUCED_MOTION ? "auto" : "smooth" });
        }
      });
    }

    if (lenis) lenis.on("scroll", updateVisibility);
    window.addEventListener("scroll", updateVisibility, { passive: true });
    window.addEventListener("resize", updateVisibility, { passive: true });
    updateVisibility();
  }

  function initContentModal() {
    const modal = document.getElementById("lp-spec-modal");
    const backdrop = document.getElementById("lp-spec-backdrop");
    const sheet = document.getElementById("lp-spec-sheet");
    const dragZone = document.getElementById("lp-spec-drag-zone");
    const scrollEl = document.getElementById("lp-spec-scroll");
    const contentEl = document.getElementById("lp-spec-content");
    const closeBtn = document.getElementById("lp-spec-close");
    if (!modal || !sheet) return;

    let isOpen = false;
    let lastTrigger = null;

    const destroyModalLenis = () => {
      if (modalTimerId) {
        window.clearTimeout(modalTimerId);
        modalTimerId = 0;
      }
      if (modalRafId) {
        window.cancelAnimationFrame(modalRafId);
        modalRafId = 0;
      }
      if (modalLenis) {
        try {
          modalLenis.destroy();
        } catch (_e) {
          // Ignore already destroyed instance
        }
        modalLenis = null;
      }
    };

    const openModal = (triggerEl) => {
      if (isOpen) return;
      isOpen = true;
      lastTrigger = triggerEl || null;
      destroyModalLenis();

      if (lenis && typeof lenis.stop === "function") lenis.stop();
      document.body.style.overflow = "hidden";
      modal.classList.remove("hidden");
      modal.setAttribute("aria-hidden", "false");
      if (scrollEl) scrollEl.scrollTop = 0;

      const gsap = window.gsap;
      if (gsap && !REDUCED_MOTION) {
        gsap.killTweensOf([backdrop, sheet]);
        if (backdrop) gsap.fromTo(backdrop, { opacity: 0 }, { opacity: 1, duration: 0.34, ease: "power2.out" });
        // Spring-calibrated sheet entrance (damping: 30, stiffness: 300, mass: 1)
        const enterSpring = createSpring(
          42,
          { stiffness: 300, damping: 30, mass: 1, restDelta: 0.1 },
          (yVal) => {
            if (!isOpen) return;
            sheet.style.transform = Math.abs(yVal) < 0.15 ? "" : `translate3d(0, ${yVal.toFixed(2)}px, 0)`;
          }
        );
        gsap.fromTo(sheet, { opacity: 0 }, { opacity: 1, duration: 0.28, ease: "power2.out" });
        enterSpring.set(0);
      }

      // Mount isolated Lenis inside modal after 300ms entrance settles
      if (scrollEl && contentEl && !REDUCED_MOTION && typeof window.Lenis === "function") {
        modalTimerId = window.setTimeout(() => {
          if (!isOpen) return;
          try {
            modalLenis = new window.Lenis({
              wrapper: scrollEl,
              content: contentEl,
              duration: 1.2,
              easing: lenisExpoOut,
              wheelMultiplier: 1,
              touchMultiplier: 2,
              smoothWheel: true,
            });
            const mRaf = (t) => {
              if (!modalLenis) return;
              modalLenis.raf(t);
              modalRafId = window.requestAnimationFrame(mRaf);
            };
            modalRafId = window.requestAnimationFrame(mRaf);
          } catch (_e) {
            modalLenis = null;
          }
        }, 300);
      }

      if (closeBtn) closeBtn.focus();
    };

    const closeModal = () => {
      if (!isOpen) return;
      isOpen = false;
      destroyModalLenis();

      const finish = () => {
        modal.classList.add("hidden");
        modal.setAttribute("aria-hidden", "true");
        if (backdrop) backdrop.style.opacity = "";
        sheet.style.transform = "";
        sheet.style.opacity = "";
        document.body.style.overflow = "";
        if (lenis && typeof lenis.start === "function") lenis.start();
        if (lastTrigger && typeof lastTrigger.focus === "function") lastTrigger.focus();
      };

      const gsap = window.gsap;
      if (!gsap || REDUCED_MOTION) {
        finish();
        return;
      }

      // ALWAYS use tween (0.4s easeInOut) on modal exit — never spring on exit
      const tl = gsap.timeline({ onComplete: finish });
      tl.to(sheet, { y: 28, opacity: 0, duration: 0.4, ease: "power2.inOut" });
      if (backdrop) {
        tl.to(backdrop, { opacity: 0, duration: 0.36, ease: "power2.inOut" }, "<0.04");
      }
    };

    document.querySelectorAll("[data-open-spec-modal]").forEach((btn) => {
      btn.addEventListener("click", () => openModal(btn));
    });

    if (closeBtn) closeBtn.addEventListener("click", closeModal);
    if (backdrop) backdrop.addEventListener("click", closeModal);

    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && isOpen) closeModal();
    });

    // Mobile touch drag-down-to-close (offsetY > 100 || velocityY > 200)
    if (dragZone) {
      let startY = 0;
      let startTime = 0;
      let dragging = false;
      let deltaY = 0;

      dragZone.addEventListener(
        "touchstart",
        (e) => {
          if (!isOpen || e.touches.length !== 1) return;
          dragging = true;
          startY = e.touches[0].clientY;
          startTime = performance.now();
          deltaY = 0;
        },
        { passive: true }
      );

      dragZone.addEventListener(
        "touchmove",
        (e) => {
          if (!dragging || e.touches.length !== 1) return;
          deltaY = Math.max(0, e.touches[0].clientY - startY);
          sheet.style.transform = `translate3d(0, ${(deltaY * 0.72).toFixed(1)}px, 0)`;
        },
        { passive: true }
      );

      dragZone.addEventListener(
        "touchend",
        () => {
          if (!dragging) return;
          dragging = false;
          const elapsed = Math.max(16, performance.now() - startTime) / 1000;
          const velocityY = deltaY / elapsed;
          if (deltaY > 100 || velocityY > 200) {
            closeModal();
          } else if (window.gsap) {
            window.gsap.to(sheet, { y: 0, duration: 0.3, ease: "power3.out", clearProps: "transform" });
          } else {
            sheet.style.transform = "";
          }
        },
        { passive: true }
      );
    }

    // Expose safe test/debug bridge for modal inspection
    window.CentralLandingMotion = {
      openSpecModal: () => openModal(null),
      closeSpecModal: closeModal,
      hasModalLenis: () => Boolean(modalLenis),
      hasMainLenis: () => Boolean(lenis),
    };
  }

  function initOficioScrollSpy() {
    const list = document.getElementById("lp-chapter-list");
    const captionEl = document.getElementById("lp-oficio-caption");
    if (!list || typeof window.IntersectionObserver !== "function") return;

    const items = Array.from(list.querySelectorAll(".lp-chapter-item"));
    if (!items.length) return;

    list.classList.add("has-scroll-spy");
    const idxNode = captionEl ? captionEl.querySelector(".lp-caption-idx") : null;
    const textNode = captionEl ? captionEl.querySelector(".lp-caption-text") : null;

    const setSpotlight = (activeItem) => {
      items.forEach((it) => it.classList.toggle("is-spotlight", it === activeItem));
      if (idxNode && activeItem.dataset.chapterNum) {
        idxNode.textContent = activeItem.dataset.chapterNum;
      }
      if (textNode && activeItem.dataset.chapterCaption) {
        textNode.textContent = activeItem.dataset.chapterCaption;
      }
    };

    const observer = new window.IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setSpotlight(entry.target);
          }
        });
      },
      { rootMargin: "-42% 0px -42% 0px", threshold: 0 }
    );

    items.forEach((item) => observer.observe(item));
  }

  function initSlowMediaHovers() {
    if (REDUCED_MOTION || IS_TOUCH || !window.gsap) return;
    const gsap = window.gsap;
    const pairs = [
      [".lp-cinema-frame", ".lp-cinema-img"],
      [".lp-vinyl-frame", ".lp-vinyl-img"],
    ];

    pairs.forEach(([wrapSel, imgSel]) => {
      const wrap = document.querySelector(wrapSel);
      const img = wrap ? wrap.querySelector(imgSel) : null;
      if (!wrap || !img) return;

      wrap.addEventListener("pointerenter", () => {
        gsap.to(img, { scale: 1.05, duration: 0.7, ease: "power2.out", overwrite: "auto" });
      });
      wrap.addEventListener("pointerleave", () => {
        gsap.to(img, { scale: 1, duration: 0.7, ease: "power2.out", overwrite: "auto" });
      });
    });
  }

  function initScrollChoreography() {
    if (REDUCED_MOTION || !window.gsap) return;
    const gsap = window.gsap;
    const ST = window.ScrollTrigger;

    if (gsapCtx) {
      gsapCtx.revert();
      gsapCtx = null;
    }

    gsapCtx = gsap.context(() => {
      // 1. Unified <Reveal> variants: translate, clip, blur, chars
      document.querySelectorAll("[data-reveal]").forEach((el) => {
        const variant = el.getAttribute("data-reveal") || "translate";
        const delay = (parseFloat(el.getAttribute("data-reveal-delay") || "0") || 0) / 1000;
        const rect = el.getBoundingClientRect();
        const inHero = rect.top < window.innerHeight * 0.92;

        // Zero LCP blocking: hero elements render crisp immediately with a subtle physical settle
        if (inHero) {
          gsap.fromTo(
            el,
            { y: 12, opacity: 0.96 },
            { y: 0, opacity: 1, duration: 0.52, delay: Math.min(delay, 0.12), ease: "power3.out", clearProps: "transform,opacity" }
          );
          return;
        }

        const st = ST ? { trigger: el, start: "top 96%", once: true } : undefined;

        if (variant === "clip") {
          const inner = document.createElement("span");
          inner.className = "reveal-clip-inner";
          while (el.firstChild) inner.appendChild(el.firstChild);
          el.appendChild(inner);
          gsap.fromTo(
            inner,
            { yPercent: 105, opacity: 0.01 },
            {
              yPercent: 0,
              opacity: 1,
              duration: 0.65,
              delay,
              ease: "power3.out",
              clearProps: "transform",
              onComplete: () => { el.style.overflow = "visible"; },
              scrollTrigger: st,
            }
          );
        } else if (variant === "blur") {
          gsap.fromTo(
            el,
            { opacity: 0, scale: 1.05, filter: "blur(10px)" },
            { opacity: 1, scale: 1, filter: "blur(0px)", duration: 0.95, delay, ease: "power3.out", clearProps: "filter,transform", scrollTrigger: st }
          );
        } else if (variant === "chars") {
          const rawText = (el.textContent || "").trim();
          if (!rawText) return;
          el.setAttribute("aria-label", rawText);
          const frag = document.createDocumentFragment();
          Array.from(rawText).forEach((ch) => {
            const wrap = document.createElement("span");
            wrap.className = "reveal-char-wrap";
            wrap.setAttribute("aria-hidden", "true");
            const span = document.createElement("span");
            span.className = "reveal-char";
            span.textContent = ch === " " ? "\u00A0" : ch;
            wrap.appendChild(span);
            frag.appendChild(wrap);
          });
          el.textContent = "";
          el.appendChild(frag);
          gsap.fromTo(
            el.querySelectorAll(".reveal-char"),
            { yPercent: 110, opacity: 0 },
            {
              yPercent: 0,
              opacity: 1,
              duration: 0.7,
              stagger: 0.018,
              delay,
              ease: "power3.out",
              clearProps: "transform",
              scrollTrigger: st,
            }
          );
        } else {
          gsap.fromTo(
            el,
            { opacity: 0, y: 28 },
            { opacity: 1, y: 0, duration: 0.85, delay, ease: "power3.out", clearProps: "transform", scrollTrigger: st }
          );
        }
      });

      // 2. Scroll-Driven ArchiveLine Editorial Dividers (scaleX 0 -> 1, opacity 0.3 -> 1)
      if (ST) {
        document.querySelectorAll("[data-archive-line]").forEach((lineWrap) => {
          const rule = lineWrap.querySelector(".lp-archive-rule");
          if (!rule) return;
          gsap.fromTo(
            rule,
            { scaleX: 0, opacity: 0.3, transformOrigin: "left center" },
            {
              scaleX: 1,
              opacity: 1,
              ease: "none",
              scrollTrigger: {
                trigger: lineWrap,
                start: "top 90%",
                end: "top 60%",
                scrub: true,
              },
            }
          );
        });

        // 3. Desktop-only Multi-Layer Parallax with scrub (keeps 60fps on mobile)
        const mm = gsap.matchMedia();
        mm.add("(min-width: 768px)", () => {
          const cinemaImg = document.querySelector(".lp-cinema-img");
          if (cinemaImg) {
            gsap.fromTo(
              cinemaImg,
              { yPercent: -7 },
              {
                yPercent: 7,
                ease: "none",
                scrollTrigger: {
                  trigger: ".lp-cinema-frame",
                  start: "top bottom",
                  end: "bottom top",
                  scrub: 1.2,
                },
              }
            );
          }

          const vinylImg = document.querySelector(".lp-vinyl-img");
          if (vinylImg) {
            gsap.fromTo(
              vinylImg,
              { yPercent: -8 },
              {
                yPercent: 8,
                ease: "none",
                scrollTrigger: {
                  trigger: ".lp-section-editorial",
                  start: "top bottom",
                  end: "bottom top",
                  scrub: 1.5,
                },
              }
            );
          }

          const horizon = document.querySelector(".lp-footer-horizon");
          if (horizon) {
            gsap.fromTo(
              horizon,
              { yPercent: 6 },
              {
                yPercent: -6,
                ease: "none",
                scrollTrigger: { trigger: ".lp-footer", start: "top bottom", end: "bottom bottom", scrub: 1.4 },
              }
            );
          }
        });

        window.requestAnimationFrame(() => ST.refresh());
      }
    }, document.body);
  }

  function initFaqAccordion() {
    const items = document.querySelectorAll("#lp-faq-accordion .lp-acc-item");
    const gsap = window.gsap;

    items.forEach((item) => {
      const btn = item.querySelector(".lp-acc-trigger");
      const panel = item.querySelector(".lp-acc-panel");
      const icon = item.querySelector(".lp-acc-icon");
      if (!btn || !panel) return;

      btn.addEventListener("click", () => {
        const willOpen = !item.classList.contains("is-open");

        items.forEach((other) => {
          if (other === item || !other.classList.contains("is-open")) return;
          const oPanel = other.querySelector(".lp-acc-panel");
          const oBtn = other.querySelector(".lp-acc-trigger");
          const oIcon = other.querySelector(".lp-acc-icon");
          other.classList.remove("is-open");
          if (oBtn) oBtn.setAttribute("aria-expanded", "false");
          if (gsap && !REDUCED_MOTION && oPanel) {
            if (oIcon) gsap.to(oIcon, { rotation: 0, duration: 0.3, ease: "power2.out" });
            gsap.to(oPanel, {
              height: 0,
              opacity: 0,
              duration: 0.4,
              ease: "power3.in",
              onComplete: () => {
                oPanel.classList.add("hidden");
                oPanel.style.height = "";
                oPanel.style.opacity = "";
              },
            });
          } else if (oPanel) {
            oPanel.classList.add("hidden");
          }
        });

        item.classList.toggle("is-open", willOpen);
        btn.setAttribute("aria-expanded", willOpen ? "true" : "false");

        if (!gsap || REDUCED_MOTION) {
          panel.classList.toggle("hidden", !willOpen);
          return;
        }

        gsap.killTweensOf(panel);
        if (icon) {
          gsap.to(icon, { rotation: willOpen ? 45 : 0, duration: 0.35, ease: "power2.out" });
        }

        if (willOpen) {
          panel.classList.remove("hidden");
          panel.style.height = "auto";
          const h = panel.offsetHeight;
          gsap.fromTo(
            panel,
            { height: 0, opacity: 0 },
            {
              height: h,
              opacity: 1,
              duration: 0.48,
              ease: "power3.out",
              onComplete: () => {
                panel.style.height = "auto";
                if (window.ScrollTrigger) window.ScrollTrigger.refresh();
              },
            }
          );
        } else {
          gsap.to(panel, {
            height: 0,
            opacity: 0,
            duration: 0.42,
            ease: "power3.in",
            onComplete: () => {
              panel.classList.add("hidden");
              panel.style.height = "";
              panel.style.opacity = "";
              if (window.ScrollTrigger) window.ScrollTrigger.refresh();
            },
          });
        }
      });
    });
  }

  function initDownloadFeedback() {
    const feedback = document.getElementById("windows-download-feedback");
    const copyBtn = document.getElementById("btn-copy-build-cmd");

    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const cmd = copyBtn.getAttribute("data-copy-cmd") || "Gerar_Novo_Executavel.bat";
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(cmd);
          }
          if (feedback) {
            feedback.textContent = `Comando "${cmd}" copiado — execute na raiz do projeto Windows para compilar o instalador.`;
          }
        } catch (_err) {
          if (feedback) {
            feedback.textContent = `Execute "${cmd}" na raiz do projeto Windows para gerar CentralStudioPro_Setup_7.0.0.exe.`;
          }
        }
      });
    }

    const dlBtn = document.getElementById("btn-download-windows");
    if (dlBtn && feedback) {
      dlBtn.addEventListener("click", () => {
        feedback.textContent = "Iniciando download de CentralStudioPro_7.0.0_Windows.zip (extraia e execute CentralDeMusica.exe)...";
      });
    }
  }

  function initInteractiveGradients() {
    if (REDUCED_MOTION || IS_TOUCH) return;

    const rootStyle = document.documentElement.style;
    const aura = document.getElementById("lp-cursor-aura");
    const core = document.getElementById("lp-cursor-core");
    let hasMoved = false;

    const auraCfg = { damping: 24, stiffness: 68, mass: 0.9, restDelta: 0.2 };
    const coreCfg = { damping: 18, stiffness: 135, mass: 0.45, restDelta: 0.2 };
    let curX = window.innerWidth * 0.5;
    let curY = window.innerHeight * 0.3;
    let coreX = curX;
    let coreY = curY;
    let scrollRatio = 0;

    const applyGlobal = () => {
      if (aura) {
        aura.style.setProperty("--mx", `${curX.toFixed(1)}px`);
        aura.style.setProperty("--my", `${curY.toFixed(1)}px`);
      }
      const nx = (curX / Math.max(1, window.innerWidth) - 0.5) * 2;
      const ny = (curY / Math.max(1, window.innerHeight) - 0.5) * 2;
      const driftY = (scrollRatio - 0.5) * 90;

      rootStyle.setProperty("--orb-ax", `${(-nx * 54).toFixed(1)}px`);
      rootStyle.setProperty("--orb-ay", `${(-ny * 40 - driftY * 0.65).toFixed(1)}px`);
      rootStyle.setProperty("--orb-ar", `${(nx * 6 + scrollRatio * 10).toFixed(2)}deg`);
      rootStyle.setProperty("--orb-bx", `${(nx * 46).toFixed(1)}px`);
      rootStyle.setProperty("--orb-by", `${(ny * 34 + driftY * 0.5).toFixed(1)}px`);
      rootStyle.setProperty("--orb-br", `${(-nx * 5 - scrollRatio * 8).toFixed(2)}deg`);
      rootStyle.setProperty("--orb-px", `${(-nx * 36 + scrollRatio * 48).toFixed(1)}px`);
      rootStyle.setProperty("--orb-py", `${(ny * 30 - driftY * 0.4).toFixed(1)}px`);
      rootStyle.setProperty("--orb-cx", `${(nx * 34).toFixed(1)}px`);
      rootStyle.setProperty("--orb-cy", `${(-ny * 28 + driftY * 0.45).toFixed(1)}px`);
      rootStyle.setProperty("--wave-x", `${(-nx * 24).toFixed(1)}px`);
      rootStyle.setProperty("--wave-y", `${(-ny * 16).toFixed(1)}px`);
    };

    const applyCore = () => {
      if (!core) return;
      core.style.setProperty("--cx", `${coreX.toFixed(1)}px`);
      core.style.setProperty("--cy", `${coreY.toFixed(1)}px`);
    };

    const sX = createSpring(curX, auraCfg, (v) => {
      curX = v;
      applyGlobal();
    });
    const sY = createSpring(curY, auraCfg, (v) => {
      curY = v;
      applyGlobal();
    });
    const cX = createSpring(coreX, coreCfg, (v) => {
      coreX = v;
      applyCore();
    });
    const cY = createSpring(coreY, coreCfg, (v) => {
      coreY = v;
      applyCore();
    });

    const updateScrollDrift = () => {
      const y = lenis ? lenis.scroll : window.scrollY;
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      scrollRatio = Math.max(0, Math.min(1, y / max));
      applyGlobal();
    };

    if (lenis) lenis.on("scroll", updateScrollDrift);
    window.addEventListener("scroll", updateScrollDrift, { passive: true });

    const SURFACE_SELECTOR =
      ".lp-header-shell, .lp-hero, .lp-cinema-frame, .lp-vinyl-figure, .lp-chapter-item, .lp-studio-band, .lp-specimen-visual, .lp-release-row, .lp-acc-item, .lp-btn-outline, .lp-tab-capsule, .lp-preset-capsule";

    document.addEventListener(
      "pointermove",
      (e) => {
        if (!hasMoved) {
          hasMoved = true;
          document.body.classList.add("has-pointer");
        }
        sX.set(e.clientX);
        sY.set(e.clientY);
        cX.set(e.clientX);
        cY.set(e.clientY);

        let node = e.target;
        while (node && node !== document.body) {
          if (node.matches && node.matches(SURFACE_SELECTOR)) {
            const r = node.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
              node.style.setProperty("--gx", `${(e.clientX - r.left).toFixed(1)}px`);
              node.style.setProperty("--gy", `${(e.clientY - r.top).toFixed(1)}px`);
            }
          }
          node = node.parentElement;
        }
      },
      { passive: true }
    );

    document.addEventListener(
      "pointerleave",
      () => {
        document.body.classList.remove("has-pointer");
      },
      { passive: true }
    );
  }

  function boot() {
    initSmoothScroll();
    initPreloader();
    initScrollProgressAndHeader();
    initMobileDrawer();
    initFlipLinks();
    initSphericalButtonsAndMagnetic();
    initInteractiveGradients();
    initStudioTabs();
    initFaqAccordion();
    initDownloadFeedback();
    initFloatingControls();
    initContentModal();
    initOficioScrollSpy();
    initSlowMediaHovers();
    initScrollChoreography();
    bindTiltCards();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
