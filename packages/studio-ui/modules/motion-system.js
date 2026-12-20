/* ==========================================================================
   CENTRAL STUDIO — HEAVY LUXURY / EDITORIAL CINEMÁTICO MOTION ENGINE
   Combines Lenis (Physical Scroll Inertia) + GSAP ScrollTrigger + Spring Physics
   ========================================================================== */
(function () {
  "use strict";

  const REDUCED_MOTION =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const IS_TOUCH_COARSE =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(pointer: coarse)").matches;

  const SPRING_PRESETS = {
    magnetic: { damping: 15, stiffness: 150, mass: 0.1, restDelta: 0.01 },
    tilt: { damping: 20, stiffness: 200, mass: 0.5, restDelta: 0.01 },
    scrollProgress: { stiffness: 100, damping: 30, mass: 1, restDelta: 0.001 },
    modalEnter: { stiffness: 300, damping: 30, mass: 1, restDelta: 0.01 },
  };

  function lenisExpoOut(t) {
    const c = Math.max(0, Math.min(1, t));
    return Math.min(1, 1.001 - Math.pow(2, -10 * c));
  }

  /**
   * Lightweight 60/120fps damped harmonic spring value (zero DOM re-renders).
   */
  function createSpringValue(initial, preset, onUpdate) {
    const cfg = Object.assign({ stiffness: 150, damping: 15, mass: 1, restDelta: 0.005 }, preset || {});
    let value = initial;
    let velocity = 0;
    let target = initial;
    let rafId = 0;
    let lastTs = 0;

    function tick(ts) {
      if (!lastTs) lastTs = ts;
      const dt = Math.max(0.001, Math.min(0.05, (ts - lastTs) / 1000));
      lastTs = ts;

      const subSteps = 4;
      const h = dt / subSteps;
      for (let i = 0; i < subSteps; i++) {
        const force = -cfg.stiffness * (value - target) - cfg.damping * velocity;
        velocity += (force / cfg.mass) * h;
        value += velocity * h;
      }

      const settled =
        Math.abs(target - value) <= cfg.restDelta && Math.abs(velocity) <= cfg.restDelta * 10;
      if (settled) {
        value = target;
        velocity = 0;
        rafId = 0;
        lastTs = 0;
        onUpdate(value);
        return;
      }

      onUpdate(value);
      rafId = window.requestAnimationFrame(tick);
    }

    return {
      set(nextTarget, immediate) {
        target = nextTarget;
        if (immediate || REDUCED_MOTION) {
          if (rafId) window.cancelAnimationFrame(rafId);
          rafId = 0;
          lastTs = 0;
          value = target;
          velocity = 0;
          onUpdate(value);
          return;
        }
        if (!rafId) {
          lastTs = 0;
          rafId = window.requestAnimationFrame(tick);
        }
      },
      destroy() {
        if (rafId) window.cancelAnimationFrame(rafId);
        rafId = 0;
      },
    };
  }

  const StudioMotion = {
    lenis: null,
    _mainRaf: 0,
    _gsapCtx: null,
    _modalLenis: null,
    _modalRaf: 0,
    _modalTimer: 0,
    _progressSpring: null,
    _lastScrollY: 0,
    _topbarHidden: false,
    _transitioning: false,
    _initialized: false,
    _magneticCleanups: [],
    _tiltCleanups: [],

    init() {
      if (this._initialized) return;
      this._initialized = true;

      const gsapLib = window.gsap;
      const ST = window.ScrollTrigger;
      if (gsapLib && ST) {
        gsapLib.registerPlugin(ST);
      }

      this.initSmoothScroll();
      this.initScrollProgressAndTopbar();
      this.initFlipLinks();
      this.initInteractiveGradients();
      this.runPreloaderIfNeeded();
      this.refreshScene();

      // Recompute scroll triggers & parallax cleanly on resize
      let resizeTimer = 0;
      window.addEventListener(
        "resize",
        () => {
          window.clearTimeout(resizeTimer);
          resizeTimer = window.setTimeout(() => {
            if (this.lenis && typeof this.lenis.resize === "function") this.lenis.resize();
            if (window.ScrollTrigger) window.ScrollTrigger.refresh();
          }, 160);
        },
        { passive: true }
      );
    },

    /* ----------------------------------------------------------------------
       1. LENIS SMOOTH SCROLL + GSAP SCROLLTRIGGER BRIDGE
       ---------------------------------------------------------------------- */
    initSmoothScroll() {
      const vp = document.getElementById("main-content");
      if (!vp || REDUCED_MOTION || typeof window.Lenis !== "function") return;

      const contentEl = vp.querySelector(".views-scroll-content") || vp;
      try {
        this.lenis = new window.Lenis({
          wrapper: vp,
          content: contentEl,
          duration: 1.5,
          easing: lenisExpoOut,
          orientation: "vertical",
          gestureOrientation: "vertical",
          smoothWheel: true,
          wheelMultiplier: 0.9,
          touchMultiplier: 1.5,
        });
      } catch (_err) {
        this.lenis = null;
        return;
      }

      if (window.ScrollTrigger) {
        const lenis = this.lenis;
        lenis.on("scroll", window.ScrollTrigger.update);
        window.ScrollTrigger.scrollerProxy(vp, {
          scrollTop(value) {
            if (arguments.length && lenis) {
              lenis.scrollTo(value, { immediate: true, force: true });
            }
            return lenis ? lenis.scroll : vp.scrollTop;
          },
          getBoundingClientRect() {
            const rect = vp.getBoundingClientRect();
            return {
              top: rect.top,
              left: rect.left,
              width: rect.width,
              height: rect.height,
            };
          },
          pinType: "transform",
        });
      }

      const raf = (time) => {
        if (this.lenis) this.lenis.raf(time);
        this._mainRaf = window.requestAnimationFrame(raf);
      };
      this._mainRaf = window.requestAnimationFrame(raf);
    },

    scrollTo(target, opts) {
      const vp = document.getElementById("main-content");
      const options = Object.assign({ duration: 1.5, immediate: false, force: false }, opts || {});
      if (this.lenis && !REDUCED_MOTION) {
        this.lenis.scrollTo(target, options);
        return;
      }
      if (!vp) return;
      if (typeof target === "number") {
        vp.scrollTo({ top: target, behavior: options.immediate || REDUCED_MOTION ? "auto" : "smooth" });
      } else if (target && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ behavior: options.immediate || REDUCED_MOTION ? "auto" : "smooth", block: "center" });
      }
    },

    /* ----------------------------------------------------------------------
       2. SCROLL-AWARE UI: SPRING PROGRESS BAR, SMART TOPBAR & BACK-TO-TOP
       ---------------------------------------------------------------------- */
    initScrollProgressAndTopbar() {
      const vp = document.getElementById("main-content");
      const bar = document.getElementById("studio-scroll-progress");
      const topbar = document.querySelector(".topbar");
      const topBtn = document.getElementById("btn-scroll-top");
      if (!vp) return;

      if (bar) {
        this._progressSpring = createSpringValue(0, SPRING_PRESETS.scrollProgress, (val) => {
          bar.style.transform = `scaleX(${Math.max(0, Math.min(1, val)).toFixed(4)})`;
        });
      }

      const setTopbarHidden = (hidden) => {
        if (!topbar || this._topbarHidden === hidden) return;
        this._topbarHidden = hidden;
        topbar.classList.toggle("topbar-scroll-hidden", hidden);
      };

      const onScrollUpdate = () => {
        const scrollTop = this.lenis ? this.lenis.scroll : vp.scrollTop;
        const maxScroll = Math.max(0, vp.scrollHeight - vp.clientHeight);
        const progress = maxScroll > 4 ? Math.max(0, Math.min(1, scrollTop / maxScroll)) : 0;

        if (this._progressSpring) {
          this._progressSpring.set(progress, false);
        }

        vp.classList.toggle("is-scrolled", scrollTop > 12);
        if (topbar) {
          topbar.classList.toggle("topbar-is-scrolled", scrollTop > 12);
        }

        // Show contextual BackToTop button once user scrolls down or approaches footer
        if (topBtn) {
          const nearBottom = maxScroll > 200 && scrollTop + vp.clientHeight >= vp.scrollHeight - 180;
          const showTop = scrollTop > 260 || nearBottom;
          topBtn.classList.toggle("hidden", !showTop);
        }

        // Smart Topbar direction detection (only hides when deeply scrolled in long lists)
        const delta = scrollTop - this._lastScrollY;
        if (scrollTop < 140) {
          setTopbarHidden(false);
        } else if (delta > 8 && scrollTop > 220) {
          setTopbarHidden(true);
        } else if (delta < -6) {
          setTopbarHidden(false);
        }
        this._lastScrollY = scrollTop;
      };

      if (this.lenis) {
        this.lenis.on("scroll", onScrollUpdate);
      }
      vp.addEventListener("scroll", onScrollUpdate, { passive: true });

      // Mouse proximity trigger near top edge (<= 80px) always restores Topbar
      window.addEventListener(
        "pointermove",
        (e) => {
          if (e.clientY <= 80 && this._topbarHidden) {
            setTopbarHidden(false);
          }
        },
        { passive: true }
      );
    },

    /* ----------------------------------------------------------------------
       2B. MOUSE-REACTIVE VOLUMETRIC PETROL AURA & SURFACE GRADIENTS
       ---------------------------------------------------------------------- */
    initInteractiveGradients() {
      if (REDUCED_MOTION || IS_TOUCH_COARSE) return;

      const aura = document.getElementById("studio-cursor-aura");
      const core = document.getElementById("studio-cursor-core");
      const grainBg = document.getElementById("studio-grain-bg");
      let hasMoved = false;
      let curX = window.innerWidth * 0.5;
      let curY = window.innerHeight * 0.35;
      let coreX = curX;
      let coreY = curY;

      const applyAura = () => {
        if (aura) {
          aura.style.setProperty("--mx", `${curX.toFixed(1)}px`);
          aura.style.setProperty("--my", `${curY.toFixed(1)}px`);
        }
        if (grainBg) {
          const nx = curX / Math.max(window.innerWidth, 1) - 0.5;
          const ny = curY / Math.max(window.innerHeight, 1) - 0.5;
          grainBg.style.setProperty("--orb-ax", `${(-nx * 46).toFixed(1)}px`);
          grainBg.style.setProperty("--orb-ay", `${(-ny * 34).toFixed(1)}px`);
          grainBg.style.setProperty("--orb-bx", `${(nx * 40).toFixed(1)}px`);
          grainBg.style.setProperty("--orb-by", `${(ny * 30).toFixed(1)}px`);
          grainBg.style.setProperty("--orb-px", `${(nx * 54).toFixed(1)}px`);
          grainBg.style.setProperty("--orb-py", `${(-ny * 38).toFixed(1)}px`);
        }
      };

      const applyCore = () => {
        if (!core) return;
        core.style.setProperty("--cx", `${coreX.toFixed(1)}px`);
        core.style.setProperty("--cy", `${coreY.toFixed(1)}px`);
      };

      const auraCfg = { damping: 24, stiffness: 76, mass: 0.85, restDelta: 0.25 };
      const coreCfg = { damping: 20, stiffness: 150, mass: 0.42, restDelta: 0.25 };

      const sX = createSpringValue(curX, auraCfg, (v) => {
        curX = v;
        applyAura();
      });
      const sY = createSpringValue(curY, auraCfg, (v) => {
        curY = v;
        applyAura();
      });
      const cX = createSpringValue(coreX, coreCfg, (v) => {
        coreX = v;
        applyCore();
      });
      const cY = createSpringValue(coreY, coreCfg, (v) => {
        coreY = v;
        applyCore();
      });

      const SURFACE_SELECTOR = ".omnibox-card, .quick-tile, .empty-hero";

      document.addEventListener(
        "pointermove",
        (e) => {
          if (!hasMoved) {
            hasMoved = true;
            document.body.classList.add("has-pointer");
          }
          sX.set(e.clientX, false);
          sY.set(e.clientY, false);
          cX.set(e.clientX, false);
          cY.set(e.clientY, false);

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
    },

    /* ----------------------------------------------------------------------
       3. CINEMATIC PRELOADER (1x PER SESSION, BYPASSED BY ?autostart=1)
       ---------------------------------------------------------------------- */
    runPreloaderIfNeeded() {
      const preloader = document.getElementById("studio-preloader");
      if (!preloader) return;

      const params = new URLSearchParams(window.location.search);
      const skipParam = params.get("autostart") === "1" || params.get("nopreloader") === "1";
      let alreadySeen = false;
      try {
        alreadySeen = window.sessionStorage.getItem("cs_preloader_seen") === "1";
      } catch (_e) {
        alreadySeen = false;
      }

      if (REDUCED_MOTION || skipParam || alreadySeen || !window.gsap) {
        preloader.classList.add("is-dismissed");
        preloader.setAttribute("aria-hidden", "true");
        return;
      }

      try {
        window.sessionStorage.setItem("cs_preloader_seen", "1");
      } catch (_e) {
        // Ignore storage restrictions in private mode
      }

      preloader.classList.remove("is-dismissed");
      preloader.setAttribute("aria-hidden", "false");
      if (this.lenis) this.lenis.stop();

      const gsap = window.gsap;
      const lines = preloader.querySelectorAll(".preloader-hairline");
      const kicker = preloader.querySelector(".preloader-kicker");
      const brand = preloader.querySelector(".preloader-brand");
      const progressFill = preloader.querySelector(".preloader-bar-fill");
      const counterEl = preloader.querySelector(".preloader-counter");
      const counterState = { val: 0 };

      const tl = gsap.timeline({
        onComplete: () => {
          preloader.classList.add("is-dismissed");
          preloader.setAttribute("aria-hidden", "true");
          if (this.lenis) this.lenis.start();
          if (window.ScrollTrigger) window.ScrollTrigger.refresh();
        },
      });

      tl.fromTo(
        lines,
        { scaleX: 0 },
        { scaleX: 1, duration: 0.45, ease: "power3.out", stagger: 0.08 }
      )
        .fromTo(
          kicker,
          { y: 6, opacity: 0 },
          { y: 0, opacity: 1, duration: 0.35, ease: "power3.out" },
          "-=0.22"
        )
        .fromTo(
          brand,
          { y: 36, opacity: 0, filter: "blur(12px)" },
          { y: 0, opacity: 1, filter: "blur(0px)", duration: 0.58, ease: "expo.out" },
          "-=0.18"
        )
        .fromTo(
          progressFill,
          { scaleX: 0 },
          { scaleX: 1, duration: 0.92, ease: "power2.inOut" },
          "-=0.12"
        )
        .to(
          counterState,
          {
            val: 100,
            duration: 0.92,
            ease: "power2.inOut",
            onUpdate: () => {
              if (counterEl) {
                counterEl.textContent = String(Math.round(counterState.val)).padStart(3, "0");
              }
            },
          },
          "<"
        )
        .to({}, { duration: 0.16 })
        .to(preloader, {
          clipPath: "inset(0% 0% 100% 0%)",
          duration: 0.78,
          ease: "power4.inOut",
        });
    },

    /* ----------------------------------------------------------------------
       4. CURTAIN NAVIGATION TRANSITION (PageTransitionProvider equivalent)
       ---------------------------------------------------------------------- */
    transitionView(swapFn, opts) {
      const options = opts || {};
      const curtain = document.getElementById("studio-view-curtain");
      const watermark = curtain ? curtain.querySelector(".view-curtain-mark") : null;

      if (!curtain || REDUCED_MOTION || options.immediate || !window.gsap || this._transitioning) {
        swapFn();
        this.refreshScene();
        return;
      }

      this._transitioning = true;
      const gsap = window.gsap;
      curtain.classList.add("is-active");
      gsap.set(curtain, { scaleY: 0, transformOrigin: "bottom center" });
      if (watermark) gsap.set(watermark, { y: 18, opacity: 0 });

      const tl = gsap.timeline({
        onComplete: () => {
          curtain.classList.remove("is-active");
          this._transitioning = false;
          this.refreshScene();
        },
      });

      tl.to(curtain, {
        scaleY: 1,
        duration: 0.36,
        ease: "power4.inOut",
      });
      if (watermark) {
        tl.to(
          watermark,
          { y: 0, opacity: 0.22, duration: 0.22, ease: "power3.out" },
          "-=0.18"
        );
      }
      tl.add(() => {
        swapFn();
      });
      if (watermark) {
        tl.to(watermark, { y: -18, opacity: 0, duration: 0.2, ease: "power2.in" });
      }
      tl.set(curtain, { transformOrigin: "top center" }).to(curtain, {
        scaleY: 0,
        duration: 0.42,
        ease: "power4.inOut",
      });
    },

    /* ----------------------------------------------------------------------
       5. UNIFIED REVEAL + ARCHIVE LINES + PARALLAX + MAGNETIC + 3D TILT
       ---------------------------------------------------------------------- */
    refreshScene() {
      const vp = document.getElementById("main-content");
      const activeView = document.querySelector(".view.active") || document;

      // Reset magnetic & tilt bindings before re-binding newly rendered cards/buttons
      this.cleanupInteractiveBindings();
      this.bindMagneticElements();
      this.bindTiltElements();

      if (this.lenis && typeof this.lenis.resize === "function") {
        this.lenis.resize();
      }

      if (REDUCED_MOTION || !window.gsap) return;
      const gsap = window.gsap;
      const ST = window.ScrollTrigger;

      if (this._gsapCtx) {
        this._gsapCtx.revert();
        this._gsapCtx = null;
      }

      this._gsapCtx = gsap.context(() => {
        // A. Unified <Reveal> variants inside the active view
        activeView.querySelectorAll("[data-reveal]").forEach((el) => {
          const variant = el.getAttribute("data-reveal") || "translate";
          const delayMs = parseFloat(el.getAttribute("data-reveal-delay") || "0") || 0;
          const delaySec = delayMs / 1000;

          const stCfg = ST && vp
            ? {
                trigger: el,
                scroller: vp,
                start: variant === "translate" ? "top 92%" : "top 90%",
                once: true,
              }
            : undefined;

          if (variant === "clip") {
            let inner = el.querySelector(":scope > .reveal-clip-inner");
            if (!inner) {
              inner = document.createElement("span");
              inner.className = "reveal-clip-inner";
              while (el.firstChild) inner.appendChild(el.firstChild);
              el.appendChild(inner);
            }
            gsap.fromTo(
              inner,
              { yPercent: 105, opacity: 0.01 },
              {
                yPercent: 0,
                opacity: 1,
                duration: 0.92,
                delay: delaySec,
                ease: "power3.out",
                clearProps: "transform",
                scrollTrigger: stCfg,
              }
            );
          } else if (variant === "blur") {
            gsap.fromTo(
              el,
              { opacity: 0, scale: 1.05, filter: "blur(10px)" },
              {
                opacity: 1,
                scale: 1,
                filter: "blur(0px)",
                duration: 0.95,
                delay: delaySec,
                ease: "power3.out",
                clearProps: "filter,transform",
                scrollTrigger: stCfg,
              }
            );
          } else if (variant === "chars") {
            if (!el.dataset.charsSplit) {
              const raw = el.textContent || "";
              el.setAttribute("aria-label", raw.trim());
              el.innerHTML = Array.from(raw)
                .map((ch) =>
                  ch === " "
                    ? '<span class="reveal-char-space" aria-hidden="true">&nbsp;</span>'
                    : `<span class="reveal-char" aria-hidden="true">${ch}</span>`
                )
                .join("");
              el.dataset.charsSplit = "1";
            }
            const chars = el.querySelectorAll(".reveal-char");
            gsap.fromTo(
              chars,
              { yPercent: 110, opacity: 0 },
              {
                yPercent: 0,
                opacity: 1,
                duration: 0.7,
                stagger: 0.025,
                delay: delaySec,
                ease: "power3.out",
                clearProps: "transform",
                scrollTrigger: stCfg,
              }
            );
          } else {
            gsap.fromTo(
              el,
              { opacity: 0, y: 34 },
              {
                opacity: 1,
                y: 0,
                duration: 0.85,
                delay: delaySec,
                ease: "power3.out",
                clearProps: "transform",
                scrollTrigger: stCfg,
              }
            );
          }
        });

        // B. ArchiveLine (.editorial-line) continuous scaleX growth
        if (ST && vp) {
          activeView.querySelectorAll(".editorial-line").forEach((lineEl) => {
            gsap.fromTo(
              lineEl,
              { scaleX: 0, opacity: 0.3, transformOrigin: "left center" },
              {
                scaleX: 1,
                opacity: 1,
                duration: 0.9,
                ease: "power3.out",
                scrollTrigger: {
                  trigger: lineEl,
                  scroller: vp,
                  start: "top 95%",
                  once: true,
                },
              }
            );
          });

          // C. Desktop-only Multi-Layer Parallax with scrub (keeps 60fps on mobile)
          const mm = gsap.matchMedia();
          mm.add("(min-width: 768px)", () => {
            const heroAura = activeView.querySelector(".hero-petrol-aura");
            if (heroAura) {
              gsap.fromTo(
                heroAura,
                { yPercent: -5 },
                {
                  yPercent: 7,
                  ease: "none",
                  scrollTrigger: {
                    trigger: heroAura.closest(".empty-hero") || heroAura,
                    scroller: vp,
                    start: "top bottom",
                    end: "bottom top",
                    scrub: 1.2,
                  },
                }
              );
            }

            const vinylStage = activeView.querySelector(".saviom-vinyl-showcase");
            if (vinylStage) {
              gsap.fromTo(
                vinylStage,
                { yPercent: -4 },
                {
                  yPercent: 6,
                  ease: "none",
                  scrollTrigger: {
                    trigger: vinylStage.closest(".empty-hero") || vinylStage,
                    scroller: vp,
                    start: "top bottom",
                    end: "bottom top",
                    scrub: 1.5,
                  },
                }
              );
            }

            const footerHorizon = document.querySelector(".editorial-footer-horizon");
            if (footerHorizon) {
              gsap.fromTo(
                footerHorizon,
                { yPercent: 6 },
                {
                  yPercent: -8,
                  ease: "none",
                  scrollTrigger: {
                    trigger: footerHorizon.closest(".editorial-footer") || footerHorizon,
                    scroller: vp,
                    start: "top bottom",
                    end: "bottom bottom",
                    scrub: 1.5,
                  },
                }
              );
            }
          });
        }
      }, vp || document.body);

      if (ST) {
        window.requestAnimationFrame(() => ST.refresh());
      }
    },

    /* ----------------------------------------------------------------------
       6. LETTER-BY-LETTER FLIP LINKS (<FlipLink>)
       ---------------------------------------------------------------------- */
    initFlipLinks() {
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
          slot.style.setProperty("--flip-delay", `${(idx * 0.025).toFixed(3)}s`);

          const safeCh = ch === " " ? "\u00A0" : ch;
          const topLayer = document.createElement("span");
          topLayer.className = "flip-char-layer is-primary";
          topLayer.textContent = safeCh;

          const botLayer = document.createElement("span");
          botLayer.className = "flip-char-layer is-hover";
          botLayer.textContent = safeCh;

          slot.appendChild(topLayer);
          slot.appendChild(botLayer);
          frag.appendChild(slot);
        });

        el.textContent = "";
        el.appendChild(frag);
      });
    },

    /* ----------------------------------------------------------------------
       7. MAGNETIC SPRING ATTRACTION (<Magnetic>)
       ---------------------------------------------------------------------- */
    cleanupInteractiveBindings() {
      this._magneticCleanups.forEach((fn) => fn());
      this._magneticCleanups = [];
      this._tiltCleanups.forEach((fn) => fn());
      this._tiltCleanups = [];
    },

    bindMagneticElements() {
      if (REDUCED_MOTION || IS_TOUCH_COARSE) return;

      document.querySelectorAll("[data-magnetic]").forEach((el) => {
        const strength = parseFloat(el.getAttribute("data-magnetic") || "0.28") || 0.28;
        let curX = 0;
        let curY = 0;

        const apply = () => {
          if (Math.abs(curX) < 0.02 && Math.abs(curY) < 0.02) {
            el.style.removeProperty("--mag-x");
            el.style.removeProperty("--mag-y");
          } else {
            el.style.setProperty("--mag-x", `${curX.toFixed(2)}px`);
            el.style.setProperty("--mag-y", `${curY.toFixed(2)}px`);
          }
        };

        const sx = createSpringValue(0, SPRING_PRESETS.magnetic, (v) => {
          curX = v;
          apply();
        });
        const sy = createSpringValue(0, SPRING_PRESETS.magnetic, (v) => {
          curY = v;
          apply();
        });

        const onMove = (e) => {
          if (el.disabled) return;
          const r = el.getBoundingClientRect();
          if (!r.width || !r.height) return;
          const mx = (e.clientX - (r.left + r.width / 2)) * strength;
          const my = (e.clientY - (r.top + r.height / 2)) * strength;
          sx.set(Math.max(-14, Math.min(14, mx)), false);
          sy.set(Math.max(-10, Math.min(10, my)), false);
        };

        const onLeave = () => {
          sx.set(0, false);
          sy.set(0, false);
        };

        el.addEventListener("pointermove", onMove, { passive: true });
        el.addEventListener("pointerleave", onLeave, { passive: true });
        this._magneticCleanups.push(() => {
          el.removeEventListener("pointermove", onMove);
          el.removeEventListener("pointerleave", onLeave);
          sx.destroy();
          sy.destroy();
          el.style.removeProperty("--mag-x");
          el.style.removeProperty("--mag-y");
        });
      });
    },

    /* ----------------------------------------------------------------------
       8. 3D SPRING TILT + SPECULAR SHEEN CARDS (<Tilt>)
       ---------------------------------------------------------------------- */
    bindTiltElements() {
      if (REDUCED_MOTION || IS_TOUCH_COARSE) return;

      document.querySelectorAll("[data-tilt]").forEach((el) => {
        const maxDeg = parseFloat(el.getAttribute("data-tilt") || "6") || 6;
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

        const sRx = createSpringValue(0, SPRING_PRESETS.tilt, (v) => {
          rx = v;
          apply();
        });
        const sRy = createSpringValue(0, SPRING_PRESETS.tilt, (v) => {
          ry = v;
          apply();
        });

        const onMove = (e) => {
          const r = el.getBoundingClientRect();
          if (!r.width || !r.height) return;
          const nx = Math.max(-0.5, Math.min(0.5, (e.clientX - r.left) / r.width - 0.5));
          const ny = Math.max(-0.5, Math.min(0.5, (e.clientY - r.top) / r.height - 0.5));
          sRx.set(-ny * 2 * maxDeg, false);
          sRy.set(nx * 2 * maxDeg, false);
          el.style.setProperty("--glare-x", `${((nx + 0.5) * 100).toFixed(1)}%`);
          el.style.setProperty("--glare-y", `${((ny + 0.5) * 100).toFixed(1)}%`);
        };

        const onLeave = () => {
          sRx.set(0, false);
          sRy.set(0, false);
        };

        el.addEventListener("pointermove", onMove, { passive: true });
        el.addEventListener("pointerleave", onLeave, { passive: true });
        this._tiltCleanups.push(() => {
          el.removeEventListener("pointermove", onMove);
          el.removeEventListener("pointerleave", onLeave);
          sRx.destroy();
          sRy.destroy();
          el.style.removeProperty("--tilt-rx");
          el.style.removeProperty("--tilt-ry");
        });
      });
    },

    /* ----------------------------------------------------------------------
       9. EDITORIAL ACCORDION (REAL-HEIGHT GSAP ANIMATION, ZERO RE-RENDER)
       ---------------------------------------------------------------------- */
    animateAccordion(panelEl, open, iconEl) {
      if (!panelEl) return;
      const gsap = window.gsap;

      if (iconEl) {
        if (gsap && !REDUCED_MOTION) {
          gsap.to(iconEl, {
            rotation: open ? 45 : 0,
            duration: 0.35,
            ease: "power2.out",
            overwrite: "auto",
          });
        } else {
          iconEl.style.transform = open ? "rotate(45deg)" : "";
        }
      }

      if (!gsap || REDUCED_MOTION) {
        panelEl.classList.toggle("hidden", !open);
        panelEl.style.height = "";
        panelEl.style.opacity = "";
        return;
      }

      gsap.killTweensOf(panelEl);

      if (open) {
        panelEl.classList.remove("hidden");
        panelEl.style.overflow = "hidden";
        panelEl.style.height = "auto";
        const autoH = panelEl.offsetHeight;
        const rows = panelEl.querySelectorAll(".extra-url-row");

        gsap.fromTo(
          panelEl,
          { height: 0, opacity: 0 },
          {
            height: autoH,
            opacity: 1,
            duration: 0.5,
            ease: "power3.out",
            onComplete: () => {
              panelEl.style.height = "auto";
              panelEl.style.overflow = "";
              if (window.ScrollTrigger) window.ScrollTrigger.refresh();
            },
          }
        );

        if (rows.length) {
          gsap.fromTo(
            rows,
            { opacity: 0, y: 10, scale: 0.96 },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.42,
              stagger: 0.04,
              delay: 0.14,
              ease: "power3.out",
              clearProps: "transform",
            }
          );
        }
      } else {
        panelEl.style.overflow = "hidden";
        gsap.to(panelEl, {
          height: 0,
          opacity: 0,
          duration: 0.45,
          ease: "power3.in",
          onComplete: () => {
            panelEl.classList.add("hidden");
            panelEl.style.height = "";
            panelEl.style.opacity = "";
            panelEl.style.overflow = "";
            if (window.ScrollTrigger) window.ScrollTrigger.refresh();
          },
        });
      }
    },

    /* ----------------------------------------------------------------------
       10. ISOLATED MODAL LENIS + SPRING ENTER / TWEEN EXIT + MOBILE SWIPE
       ---------------------------------------------------------------------- */
    openModal(overlayEl, sheetEl, scrollEl, onSwipeClose) {
      if (!overlayEl) return;
      if (this.lenis) this.lenis.stop();
      this.destroyModalLenis();

      overlayEl.classList.remove("hidden");
      if (scrollEl) {
        scrollEl.setAttribute("data-lenis-prevent", "");
      }

      const gsap = window.gsap;
      if (gsap && !REDUCED_MOTION) {
        gsap.killTweensOf(overlayEl);
        gsap.fromTo(overlayEl, { opacity: 0 }, { opacity: 1, duration: 0.32, ease: "power2.out" });
        if (sheetEl) {
          gsap.killTweensOf(sheetEl);
          gsap.fromTo(
            sheetEl,
            { y: 28, scale: 0.982, opacity: 0 },
            {
              y: 0,
              scale: 1,
              opacity: 1,
              duration: 0.52,
              ease: "expo.out",
              clearProps: "transform",
            }
          );
        }
      }

      // Mount isolated Lenis inside modal body after 300ms entrance settles
      if (scrollEl && !REDUCED_MOTION && typeof window.Lenis === "function") {
        this._modalTimer = window.setTimeout(() => {
          try {
            this._modalLenis = new window.Lenis({
              wrapper: scrollEl,
              content: scrollEl.firstElementChild || scrollEl,
              duration: 1.2,
              easing: lenisExpoOut,
              wheelMultiplier: 1,
              touchMultiplier: 2,
              smoothWheel: true,
            });
            const mRaf = (t) => {
              if (!this._modalLenis) return;
              this._modalLenis.raf(t);
              this._modalRaf = window.requestAnimationFrame(mRaf);
            };
            this._modalRaf = window.requestAnimationFrame(mRaf);
          } catch (_e) {
            this._modalLenis = null;
          }
        }, 300);
      }

      // Mobile drag-down-to-close gesture (offsetY > 100 || velocityY > 200)
      if (sheetEl && typeof onSwipeClose === "function" && window.innerWidth <= 820) {
        this._bindModalSwipeClose(sheetEl, onSwipeClose);
      }
    },

    closeModal(overlayEl, sheetEl, onDone) {
      this.destroyModalLenis();
      const finish = () => {
        if (overlayEl) {
          overlayEl.classList.add("hidden");
          overlayEl.style.opacity = "";
        }
        if (sheetEl) {
          sheetEl.style.transform = "";
          sheetEl.style.opacity = "";
        }
        if (this.lenis) this.lenis.start();
        if (typeof onDone === "function") onDone();
      };

      const gsap = window.gsap;
      if (!overlayEl || overlayEl.classList.contains("hidden") || !gsap || REDUCED_MOTION) {
        finish();
        return;
      }

      // ALWAYS use smooth tween (0.4s easeInOut) on exit — never spring on exit
      const tl = gsap.timeline({ onComplete: finish });
      if (sheetEl) {
        tl.to(sheetEl, {
          y: 22,
          opacity: 0,
          duration: 0.4,
          ease: "power2.inOut",
        });
      }
      tl.to(
        overlayEl,
        {
          opacity: 0,
          duration: 0.38,
          ease: "power2.inOut",
        },
        "<0.02"
      );
    },

    pauseMainScroll() {
      if (this.lenis) this.lenis.stop();
    },

    /* ----------------------------------------------------------------------
       11. STAGGERED GPU CARD ENTRANCE (HEAVY LUXURY — MAX 24 CARDS FOR 60FPS)
       ---------------------------------------------------------------------- */
    animateCardsStagger(container, selector) {
      if (!container || !selector || REDUCED_MOTION || !window.gsap) return;
      const cards = Array.from(container.querySelectorAll(selector)).slice(0, 24);
      if (!cards.length) return;
      window.gsap.fromTo(
        cards,
        { opacity: 0, y: 20, scale: 0.985 },
        {
          opacity: 1,
          y: 0,
          scale: 1,
          duration: 0.52,
          stagger: 0.032,
          ease: "power3.out",
          clearProps: "transform,opacity",
          overwrite: "auto",
        }
      );
    },

    resumeMainScroll() {
      this.destroyModalLenis();
      if (this.lenis) this.lenis.start();
    },

    destroyModalLenis() {
      if (this._modalTimer) {
        window.clearTimeout(this._modalTimer);
        this._modalTimer = 0;
      }
      if (this._modalRaf) {
        window.cancelAnimationFrame(this._modalRaf);
        this._modalRaf = 0;
      }
      if (this._modalLenis) {
        try {
          this._modalLenis.destroy();
        } catch (_e) {
          // Ignore already-destroyed Lenis instance
        }
        this._modalLenis = null;
      }
    },

    _bindModalSwipeClose(sheetEl, onClose) {
      if (sheetEl.dataset.swipeBound === "1") return;
      sheetEl.dataset.swipeBound = "1";
      let startY = 0;
      let startTime = 0;
      let dragging = false;
      let deltaY = 0;

      sheetEl.addEventListener(
        "touchstart",
        (e) => {
          if (e.touches.length !== 1) return;
          const header = e.target.closest(".drawer-header");
          if (!header) return;
          dragging = true;
          startY = e.touches[0].clientY;
          startTime = performance.now();
          deltaY = 0;
        },
        { passive: true }
      );

      sheetEl.addEventListener(
        "touchmove",
        (e) => {
          if (!dragging || e.touches.length !== 1) return;
          const dy = Math.max(0, e.touches[0].clientY - startY);
          deltaY = dy;
          sheetEl.style.transform = `translate3d(0, ${(dy * 0.65).toFixed(1)}px, 0)`;
        },
        { passive: true }
      );

      sheetEl.addEventListener(
        "touchend",
        () => {
          if (!dragging) return;
          dragging = false;
          const elapsed = Math.max(16, performance.now() - startTime) / 1000;
          const velocityY = deltaY / elapsed;
          if (deltaY > 100 || velocityY > 200) {
            onClose();
          } else if (window.gsap) {
            window.gsap.to(sheetEl, { y: 0, duration: 0.3, ease: "power3.out", clearProps: "transform" });
          } else {
            sheetEl.style.transform = "";
          }
        },
        { passive: true }
      );
    },
  };

  window.StudioMotion = StudioMotion;
})();
