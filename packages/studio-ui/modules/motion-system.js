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
    magnetic: { damping: 17, stiffness: 185, mass: 0.12, restDelta: 0.01 },
    tilt: { damping: 22, stiffness: 220, mass: 0.45, restDelta: 0.01 },
    scrollProgress: { stiffness: 120, damping: 30, mass: 1, restDelta: 0.001 },
    modalEnter: { stiffness: 360, damping: 32, mass: 0.9, restDelta: 0.01 },
    navGlider: { stiffness: 620, damping: 48, mass: 0.52, restDelta: 0.08 },
    pillGlider: { stiffness: 660, damping: 44, mass: 0.50, restDelta: 0.1 },
  };

  const SEGMENTED_GLIDER_GROUPS = [
    { selector: "#sidebar-mode-seg", itemSelector: ".seg-btn" },
    { selector: ".lib-view-switch", itemSelector: ".pill-tab" },
    { selector: "#lib-filter-pills", itemSelector: ".pill-tab" },
    { selector: "#queue-cat-tabs", itemSelector: ".pill-tab" },
    { selector: "#pl-guide-tabs", itemSelector: ".pill-tab" },
    { selector: "#pl-source-pills", itemSelector: ".pill-tab" },
    { selector: ".manager-subtabs", itemSelector: ".pill-tab" },
    { selector: "#dup-filter-tabs", itemSelector: ".pill-tab" },
    { selector: ".eq-preset-pills", itemSelector: ".eq-preset-pill" },
  ];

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
        onUpdate(value, 0);
        return;
      }

      onUpdate(value, velocity);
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
          onUpdate(value, 0);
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

  function computeGliderDeform(velocityX, maxStretch) {
    const cap = maxStretch || 0.042;
    const speed = Math.abs(velocityX || 0);
    if (speed < 8) return { sx: 1, sy: 1 };
    const norm = Math.min(1, speed / 2200);
    const eased = 1 - Math.pow(1 - norm, 2);
    const stretch = eased * cap;
    return {
      sx: 1 + stretch,
      sy: 1 - stretch * 0.45,
    };
  }

  const StudioMotion = {
    lenis: null,
    _mainRaf: 0,
    _gsapCtx: null,
    _modalLenis: null,
    _modalRaf: 0,
    _modalTimer: 0,
    _drawerCloseTimer: 0,
    _floatingBtnTimer: 0,
    _progressSpring: null,
    _gliderX: null,
    _gliderW: null,
    _gliderObserver: null,
    _gliderCurX: 0,
    _gliderCurW: 0,
    _gliderVelX: 0,
    _gliderInitialized: false,
    _segGliders: new Map(),
    _lastScrollY: 0,
    _topbarHidden: false,
    _transitioning: false,
    _initialized: false,
    _magneticCleanups: [],
    _tiltCleanups: [],
    _coverTiltCleanup: null,

    init() {
      if (this._initialized) return;
      this._initialized = true;

      const gsapLib = window.gsap;
      const ST = window.ScrollTrigger;
      if (gsapLib && !REDUCED_MOTION) {
        document.documentElement.classList.add("gsap-motion-ready");
      }
      if (gsapLib && ST) {
        gsapLib.registerPlugin(ST);
      }

      this.initSmoothScroll();
      this.initScrollProgressAndTopbar();
      this.initNavGlider();
      this.initSegmentedGliders();
      this.initFlipLinks();
      this.initInteractiveGradients();
      this.bindCoverTiltEngine();
      this.runPreloaderIfNeeded();
      this.refreshScene();

      // Recompute scroll triggers, parallax & gliders cleanly on resize
      let resizeTimer = 0;
      window.addEventListener(
        "resize",
        () => {
          this.updateNavGlider(true);
          this.syncSegmentedGliders(true);
          window.clearTimeout(resizeTimer);
          resizeTimer = window.setTimeout(() => {
            this.updateNavGlider(true);
            this.syncSegmentedGliders(true);
            if (this.lenis && typeof this.lenis.resize === "function") this.lenis.resize();
            if (window.ScrollTrigger) window.ScrollTrigger.refresh();
          }, 140);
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
          duration: 1.35,
          easing: lenisExpoOut,
          orientation: "vertical",
          gestureOrientation: "vertical",
          smoothWheel: true,
          wheelMultiplier: 0.92,
          touchMultiplier: 1.45,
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
      const options = Object.assign({ duration: 1.35, immediate: false, force: false }, opts || {});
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
      const topbar = document.getElementById("studio-topbar") || document.querySelector(".topbar");
      const topBtn = document.getElementById("btn-scroll-top");
      if (!vp) return;

      if (bar) {
        this._progressSpring = createSpringValue(0, SPRING_PRESETS.scrollProgress, (val) => {
          bar.style.transform = `scaleX(${Math.max(0, Math.min(1, val)).toFixed(4)})`;
        });
      }

      const DELTA_THRESHOLD = 8;
      const HIDE_AFTER_Y = 96;
      const ELEVATE_AFTER_Y = 18;
      const PROXIMITY_ZONE = 80;
      let pointerY = null;
      let scrollRafPending = false;

      const isOverlayOpen = () =>
        Boolean(
          document.querySelector(
            "#metadata-drawer.open, #cmd-modal:not(.hidden), #inspector-modal:not(.hidden), #confirm-modal:not(.hidden), #dock-lyrics-popover:not(.hidden), #dock-eq-popover:not(.hidden)"
          )
        );

      const setTopbarHidden = (hidden) => {
        if (!topbar || this._topbarHidden === hidden) return;
        this._topbarHidden = hidden;
        topbar.classList.toggle("topbar-scroll-hidden", hidden);
        topbar.setAttribute("data-navbar-hidden", hidden ? "true" : "false");
      };

      const applyScrollFrame = () => {
        scrollRafPending = false;
        const scrollTop = Math.max(0, this.lenis ? this.lenis.scroll : vp.scrollTop);
        const maxScroll = Math.max(0, vp.scrollHeight - vp.clientHeight);
        const progress = maxScroll > 4 ? Math.max(0, Math.min(1, scrollTop / maxScroll)) : 0;

        if (this._progressSpring) {
          this._progressSpring.set(progress, false);
        }

        const elevated = scrollTop > ELEVATE_AFTER_Y;
        vp.classList.toggle("is-scrolled", scrollTop > 12);
        if (topbar) {
          topbar.classList.toggle("topbar-is-scrolled", elevated);
        }

        // Smoothly float BackToTop button once user scrolls down or approaches footer
        if (topBtn) {
          const nearBottom = maxScroll > 200 && scrollTop + vp.clientHeight >= vp.scrollHeight - 180;
          const showTop = scrollTop > 260 || nearBottom;
          this.setFloatingButtonVisible(topBtn, showTop);
        }

        if (isOverlayOpen() || scrollTop <= 12) {
          setTopbarHidden(false);
          this._lastScrollY = scrollTop;
          return;
        }

        if (pointerY !== null && pointerY >= 0 && pointerY <= PROXIMITY_ZONE) {
          setTopbarHidden(false);
          this._lastScrollY = scrollTop;
          return;
        }

        const delta = scrollTop - this._lastScrollY;
        if (Math.abs(delta) < DELTA_THRESHOLD) {
          return;
        }

        if (delta > 0 && scrollTop > HIDE_AFTER_Y) {
          setTopbarHidden(true);
        } else if (delta < 0) {
          setTopbarHidden(false);
        }
        this._lastScrollY = scrollTop;
      };

      const onScrollUpdate = () => {
        if (scrollRafPending) return;
        scrollRafPending = true;
        window.requestAnimationFrame(applyScrollFrame);
      };

      if (this.lenis) {
        this.lenis.on("scroll", onScrollUpdate);
      }
      vp.addEventListener("scroll", onScrollUpdate, { passive: true });

      // Mouse proximity trigger near top edge (<= 80px) always restores Topbar
      window.addEventListener(
        "pointermove",
        (e) => {
          pointerY = e.clientY;
          if (e.clientY <= PROXIMITY_ZONE && this._topbarHidden) {
            setTopbarHidden(false);
          }
        },
        { passive: true }
      );
      window.addEventListener(
        "pointerleave",
        () => {
          pointerY = null;
        },
        { passive: true }
      );
    },

    setFloatingButtonVisible(btn, show) {
      if (!btn) return;
      const shouldShow = Boolean(show);
      if (this._floatingBtnTimer) {
        window.clearTimeout(this._floatingBtnTimer);
        this._floatingBtnTimer = 0;
      }
      if (shouldShow) {
        const wasHidden = btn.classList.contains("hidden");
        btn.classList.remove("hidden");
        if (wasHidden) void btn.offsetWidth;
        btn.classList.add("is-visible");
      } else {
        if (btn.classList.contains("hidden")) return;
        btn.classList.remove("is-visible");
        if (REDUCED_MOTION) {
          btn.classList.add("hidden");
        } else {
          this._floatingBtnTimer = window.setTimeout(() => {
            if (!btn.classList.contains("is-visible")) {
              btn.classList.add("hidden");
            }
            this._floatingBtnTimer = 0;
          }, 220);
        }
      }
    },

    /* ----------------------------------------------------------------------
       2A. 120HZ SPRING FLOATING CAPSULE GLIDER (#studio-bottom-nav)
       ---------------------------------------------------------------------- */
    initNavGlider() {
      const nav = document.getElementById("studio-bottom-nav") || document.querySelector(".mobile-bottom-nav");
      const glider = document.getElementById("nav-active-glider");
      if (!nav || !glider) return;

      const paint = () => {
        const d = computeGliderDeform(this._gliderVelX, 0.042);
        glider.style.width = `${Math.max(0, this._gliderCurW).toFixed(2)}px`;
        glider.style.transform = `translate3d(${this._gliderCurX.toFixed(2)}px, 0, 0) scale3d(${d.sx.toFixed(4)}, ${d.sy.toFixed(4)}, 1)`;
      };

      this._gliderX = createSpringValue(0, SPRING_PRESETS.navGlider, (v, vel) => {
        this._gliderCurX = v;
        this._gliderVelX = vel || 0;
        paint();
      });
      this._gliderW = createSpringValue(0, SPRING_PRESETS.navGlider, (v) => {
        this._gliderCurW = v;
        paint();
      });

      if (typeof window.ResizeObserver === "function") {
        this._gliderObserver = new window.ResizeObserver(() => {
          this.updateNavGlider(true);
        });
        this._gliderObserver.observe(nav);
      }

      if (document.fonts && document.fonts.ready) {
        document.fonts.ready.then(() => {
          this.updateNavGlider(true);
          this.syncSegmentedGliders(true);
        }).catch(() => {});
      }

      window.requestAnimationFrame(() => this.updateNavGlider(true));
    },

    updateNavGlider(immediate) {
      const nav = document.getElementById("studio-bottom-nav") || document.querySelector(".mobile-bottom-nav");
      const glider = document.getElementById("nav-active-glider");
      if (!nav || !glider || !this._gliderX || !this._gliderW) return;

      const activeBtn = nav.querySelector(".mobile-nav-item.active") || nav.querySelector(".mobile-nav-item");
      if (!activeBtn) return;

      let x = 0;
      let w = 0;
      if (activeBtn.offsetParent === nav && activeBtn.offsetWidth > 0) {
        x = activeBtn.offsetLeft;
        w = activeBtn.offsetWidth;
      } else {
        const navRect = nav.getBoundingClientRect();
        const btnRect = activeBtn.getBoundingClientRect();
        if (!btnRect.width) return;
        x = btnRect.left - navRect.left - (nav.clientLeft || 0);
        w = btnRect.width;
      }

      const snapNow = Boolean(immediate || !this._gliderInitialized || REDUCED_MOTION);
      this._gliderInitialized = true;
      this._gliderX.set(x, snapNow);
      this._gliderW.set(w, snapNow);
      glider.classList.add("is-ready");
    },

    /* ----------------------------------------------------------------------
       2A-2. UNIVERSAL 2D SPRING GLIDER FOR SEGMENTED CONTROLS & PILL TABS
       ---------------------------------------------------------------------- */
    initSegmentedGliders() {
      if (REDUCED_MOTION) return;

      SEGMENTED_GLIDER_GROUPS.forEach((group) => {
        document.querySelectorAll(group.selector).forEach((container) => {
          this._ensureSegmentedGliderState(container, group.itemSelector);
        });
      });

      this.syncSegmentedGliders(true);
    },

    _ensureSegmentedGliderState(container, itemSelector) {
      if (!container) return null;
      let st = this._segGliders.get(container);
      let glider = container.querySelector(":scope > .capsule-glider");

      if (!glider) {
        glider = document.createElement("span");
        glider.className = "capsule-glider";
        glider.setAttribute("aria-hidden", "true");
        container.prepend(glider);
      }
      container.classList.add("has-capsule-glider");

      if (st) {
        st.glider = glider;
        st.itemSelector = itemSelector;
        return st;
      }

      const state = {
        container,
        glider,
        itemSelector,
        curX: 0,
        curY: 0,
        curW: 0,
        curH: 0,
        velX: 0,
        initialized: false,
        paint() {
          if (!this.glider || !this.glider.isConnected) return;
          const d = computeGliderDeform(this.velX, 0.036);
          this.glider.style.width = `${Math.max(0, this.curW).toFixed(2)}px`;
          this.glider.style.height = `${Math.max(0, this.curH).toFixed(2)}px`;
          this.glider.style.transform = `translate3d(${this.curX.toFixed(2)}px, ${this.curY.toFixed(2)}px, 0) scale3d(${d.sx.toFixed(4)}, ${d.sy.toFixed(4)}, 1)`;
        },
        sx: null,
        sy: null,
        sw: null,
        sh: null,
        ro: null,
      };

      state.sx = createSpringValue(0, SPRING_PRESETS.pillGlider, (v, vel) => {
        state.curX = v;
        state.velX = vel || 0;
        state.paint();
      });
      state.sy = createSpringValue(0, SPRING_PRESETS.pillGlider, (v) => {
        state.curY = v;
        state.paint();
      });
      state.sw = createSpringValue(0, SPRING_PRESETS.pillGlider, (v) => {
        state.curW = v;
        state.paint();
      });
      state.sh = createSpringValue(0, SPRING_PRESETS.pillGlider, (v) => {
        state.curH = v;
        state.paint();
      });

      if (typeof window.ResizeObserver === "function") {
        state.ro = new window.ResizeObserver(() => {
          this.syncContainerGlider(container, itemSelector, true);
        });
        state.ro.observe(container);
      }

      this._segGliders.set(container, state);
      return state;
    },

    syncContainerGlider(container, itemSelector, immediate) {
      if (!container || REDUCED_MOTION) return;
      const st = this._ensureSegmentedGliderState(container, itemSelector);
      if (!st) return;

      const activeBtn =
        container.querySelector(`${itemSelector}.active`) || container.querySelector(itemSelector);
      if (!activeBtn) {
        st.glider.classList.remove("is-ready");
        container.classList.remove("glider-ready");
        return;
      }

      // If container or button is inside a hidden display:none view, defer initialization cleanly
      if (activeBtn.offsetWidth <= 0 || activeBtn.offsetHeight <= 0) {
        return;
      }

      const x = Math.max(0, activeBtn.offsetLeft - (container.clientLeft || 0));
      const y = Math.max(0, activeBtn.offsetTop - (container.clientTop || 0));
      const w = activeBtn.offsetWidth;
      const h = activeBtn.offsetHeight;

      const snapNow = Boolean(immediate || !st.initialized || REDUCED_MOTION);
      st.initialized = true;
      st.sx.set(x, snapNow);
      st.sy.set(y, snapNow);
      st.sw.set(w, snapNow);
      st.sh.set(h, snapNow);
      st.glider.classList.add("is-ready");
      container.classList.add("glider-ready");
    },

    syncSegmentedGliders(immediate, scopeEl) {
      if (REDUCED_MOTION) return;
      const root = scopeEl && typeof scopeEl.querySelectorAll === "function" ? scopeEl : document;
      SEGMENTED_GLIDER_GROUPS.forEach((group) => {
        if (root !== document && root.matches && root.matches(group.selector)) {
          this.syncContainerGlider(root, group.itemSelector, immediate);
        }
        root.querySelectorAll(group.selector).forEach((container) => {
          this.syncContainerGlider(container, group.itemSelector, immediate);
        });
      });
    },

    /* ----------------------------------------------------------------------
       2B. POINTER-REACTIVE MICRO-SHIMMER FOR CAPSULE CONTROLS ONLY
       ---------------------------------------------------------------------- */
    initInteractiveGradients() {
      if (REDUCED_MOTION || IS_TOUCH_COARSE) return;

      const CONTROL_SELECTOR =
        ".btn-soft, .btn-subtle, .stage-tab, .seg-btn, .pill-tab, .cmd-trigger, .ghost-icon-btn, .quick-tile, .omnibox-card, .lib-kpi-chip, .topbar-crumb-btn, .stage-retry-pill";

      document.addEventListener(
        "pointermove",
        (e) => {
          const ctrl = e.target && e.target.closest ? e.target.closest(CONTROL_SELECTOR) : null;
          if (!ctrl) return;
          const r = ctrl.getBoundingClientRect();
          if (r.width > 0 && r.height > 0) {
            ctrl.style.setProperty("--gx", `${(e.clientX - r.left).toFixed(1)}px`);
            ctrl.style.setProperty("--gy", `${(e.clientY - r.top).toFixed(1)}px`);
          }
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
        { scaleX: 1, duration: 0.42, ease: "power3.out", stagger: 0.07 }
      )
        .fromTo(
          kicker,
          { y: 6, opacity: 0 },
          { y: 0, opacity: 1, duration: 0.32, ease: "power3.out" },
          "-=0.20"
        )
        .fromTo(
          brand,
          { y: 28, opacity: 0, filter: "blur(10px)" },
          { y: 0, opacity: 1, filter: "blur(0px)", duration: 0.52, ease: "expo.out" },
          "-=0.16"
        )
        .fromTo(
          progressFill,
          { scaleX: 0 },
          { scaleX: 1, duration: 0.85, ease: "power2.inOut" },
          "-=0.12"
        )
        .to(
          counterState,
          {
            val: 100,
            duration: 0.85,
            ease: "power2.inOut",
            onUpdate: () => {
              if (counterEl) {
                counterEl.textContent = String(Math.round(counterState.val)).padStart(3, "0");
              }
            },
          },
          "<"
        )
        .to({}, { duration: 0.14 })
        .to(preloader, {
          clipPath: "inset(0% 0% 100% 0%)",
          duration: 0.72,
          ease: "power4.inOut",
        });
    },

    /* ----------------------------------------------------------------------
       4. INSTANT 120HZ DIRECTIONAL VIEW & SUB-VIEW CHOREOGRAPHY
       ---------------------------------------------------------------------- */
    transitionView(swapFn, opts) {
      const options = opts || {};
      this._transitioning = false;
      swapFn();
      const activeView = document.querySelector(".view.active");
      this.refreshScene({ skipReveal: true });
      this.updateNavGlider(Boolean(options.immediate));
      window.requestAnimationFrame(() => {
        this.syncSegmentedGliders(true, activeView || document);
      });
      if (!options.immediate && activeView) {
        this.animateViewContentEntrance(activeView, options.direction);
      }
    },

    animateViewContentEntrance(viewEl, direction) {
      if (!viewEl || REDUCED_MOTION || !window.gsap) return;
      const gsap = window.gsap;
      const dirX = direction === "backward" ? -14 : direction === "forward" ? 14 : 0;

      gsap.killTweensOf(viewEl);
      gsap.fromTo(
        viewEl,
        { opacity: 0.01, x: dirX },
        {
          opacity: 1,
          x: 0,
          duration: 0.34,
          ease: "expo.out",
          clearProps: "transform,opacity",
          overwrite: "auto",
        }
      );

      const blocks = Array.from(
        viewEl.querySelectorAll(
          ":scope > :not(.hidden), :scope > .settings-grid > .panel-card, :scope > .pl-workspace-grid > *"
        )
      )
        .filter((el) => el.offsetHeight > 0 && !el.classList.contains("hero-petrol-aura"))
        .slice(0, 8);
      if (!blocks.length) return;

      gsap.killTweensOf(blocks);
      gsap.fromTo(
        blocks,
        { y: 10 },
        {
          y: 0,
          duration: 0.38,
          stagger: { amount: 0.08, from: "start" },
          ease: "expo.out",
          clearProps: "transform",
          overwrite: "auto",
        }
      );
    },

    animateSubPanelEnter(panelEl) {
      if (!panelEl || panelEl.classList.contains("hidden") || REDUCED_MOTION || !window.gsap) return;
      window.gsap.fromTo(
        panelEl,
        { opacity: 0.01, y: 10, scale: 0.994 },
        {
          opacity: 1,
          y: 0,
          scale: 1,
          duration: 0.32,
          ease: "expo.out",
          clearProps: "transform,opacity",
          overwrite: "auto",
        }
      );
    },

    animateBreadcrumbSub(subEl) {
      if (!subEl || subEl.classList.contains("hidden") || REDUCED_MOTION || !window.gsap) return;
      window.gsap.fromTo(
        subEl,
        { opacity: 0.01, x: -8 },
        {
          opacity: 1,
          x: 0,
          duration: 0.28,
          ease: "expo.out",
          clearProps: "transform,opacity",
          overwrite: "auto",
        }
      );
    },

    /* ----------------------------------------------------------------------
       5. UNIFIED REVEAL + ARCHIVE LINES + PARALLAX + MAGNETIC + 3D TILT
       ---------------------------------------------------------------------- */
    refreshScene(opts) {
      const options = opts || {};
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

      if (options.skipReveal || this._initialRevealDone) {
        activeView.querySelectorAll("[data-reveal], .reveal-clip-inner, .reveal-char").forEach((el) => {
          gsap.killTweensOf(el);
          gsap.set(el, { clearProps: "opacity,transform,filter" });
        });
      }

      const vpRect = vp ? vp.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
      const foldThreshold = Math.max(window.innerHeight, vpRect.bottom) * 0.98;
      const shouldReveal = !options.skipReveal && !this._initialRevealDone;
      this._initialRevealDone = true;

      this._gsapCtx = gsap.context(() => {
        if (shouldReveal) {
          // A. Unified <Reveal> variants inside initial active view
          activeView.querySelectorAll("[data-reveal]").forEach((el) => {
            const variant = el.getAttribute("data-reveal") || "translate";
            const delayMs = parseFloat(el.getAttribute("data-reveal-delay") || "0") || 0;
            const delaySec = Math.min(delayMs / 1000, 0.20);
            const elRect = el.getBoundingClientRect();
            const inViewportNow = elRect.width > 0 && elRect.height > 0 && elRect.top < foldThreshold;

            const stCfg =
              !inViewportNow && ST && vp
                ? {
                    trigger: el,
                    scroller: vp,
                    start: variant === "translate" ? "top 94%" : "top 92%",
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
                  duration: 0.66,
                  delay: delaySec,
                  ease: "power3.out",
                  clearProps: "transform,opacity",
                  scrollTrigger: stCfg,
                }
              );
            } else if (variant === "blur") {
              gsap.fromTo(
                el,
                { opacity: 0, scale: 1.035, filter: "blur(8px)" },
                {
                  opacity: 1,
                  scale: 1,
                  filter: "blur(0px)",
                  duration: 0.68,
                  delay: delaySec,
                  ease: "power3.out",
                  clearProps: "filter,transform,opacity",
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
                  duration: 0.60,
                  stagger: 0.018,
                  delay: delaySec,
                  ease: "power3.out",
                  clearProps: "transform,opacity",
                  scrollTrigger: stCfg,
                }
              );
            } else {
              gsap.fromTo(
                el,
                { opacity: 0, y: 20 },
                {
                  opacity: 1,
                  y: 0,
                  duration: 0.60,
                  delay: delaySec,
                  ease: "power3.out",
                  clearProps: "transform,opacity",
                  scrollTrigger: stCfg,
                }
              );
            }
          });
        }

        // Desktop-only Multi-Layer Parallax with scrub (keeps 60/120fps on mobile)
        if (ST && vp) {
          const mm = gsap.matchMedia();
          mm.add("(min-width: 768px)", () => {
            const heroAura = activeView.querySelector(".hero-petrol-aura");
            if (heroAura) {
              gsap.fromTo(
                heroAura,
                { yPercent: -4 },
                {
                  yPercent: 6,
                  ease: "none",
                  scrollTrigger: {
                    trigger: heroAura.closest(".empty-hero") || heroAura,
                    scroller: vp,
                    start: "top bottom",
                    end: "bottom top",
                    scrub: 1.0,
                  },
                }
              );
            }

            const vinylStage = activeView.querySelector(".saviom-vinyl-showcase");
            if (vinylStage) {
              gsap.fromTo(
                vinylStage,
                { yPercent: -3.5 },
                {
                  yPercent: 5.5,
                  ease: "none",
                  scrollTrigger: {
                    trigger: vinylStage.closest(".empty-hero") || vinylStage,
                    scroller: vp,
                    start: "top bottom",
                    end: "bottom top",
                    scrub: 1.2,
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
          slot.style.setProperty("--flip-delay", `${(idx * 0.022).toFixed(3)}s`);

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
        const strength = parseFloat(el.getAttribute("data-magnetic") || "0.24") || 0.24;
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
          sx.set(Math.max(-11, Math.min(11, mx)), false);
          sy.set(Math.max(-8, Math.min(8, my)), false);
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
       8B. SPRING-DAMPED DELEGATED 3D PERSPECTIVE ALBUM COVER TILT ([data-cover-tilt])
       ---------------------------------------------------------------------- */
    bindCoverTiltEngine() {
      if (this._coverTiltCleanup || REDUCED_MOTION || IS_TOUCH_COARSE) return;

      const states = new WeakMap();
      let activeCover = null;

      const getStageForCover = (coverEl) =>
        coverEl ? coverEl.closest(".lib-art-stage, .q-cover-stage, .cover-vinyl-stage") : null;

      const ensureCoverState = (coverEl) => {
        let st = states.get(coverEl);
        if (st) return st;

        let rx = 0;
        let ry = 0;
        let sc = 1;
        let glOp = 0;
        let targetScale = 1;

        const applyFrame = () => {
          const atRest =
            targetScale <= 1.001 &&
            Math.abs(rx) < 0.04 &&
            Math.abs(ry) < 0.04 &&
            Math.abs(sc - 1) < 0.002 &&
            glOp < 0.01;

          if (atRest) {
            coverEl.classList.remove("is-tilting");
            const stageEl = getStageForCover(coverEl);
            if (stageEl) stageEl.classList.remove("is-tilting");
            coverEl.style.removeProperty("--tilt-rx");
            coverEl.style.removeProperty("--tilt-ry");
            coverEl.style.removeProperty("--tilt-scale");
            coverEl.style.removeProperty("--glare-op");
            coverEl.style.removeProperty("transform");
            return;
          }

          coverEl.style.setProperty("--tilt-rx", `${rx.toFixed(2)}deg`);
          coverEl.style.setProperty("--tilt-ry", `${ry.toFixed(2)}deg`);
          coverEl.style.setProperty("--tilt-scale", sc.toFixed(3));
          coverEl.style.setProperty("--glare-op", glOp.toFixed(3));
          coverEl.style.transform = `perspective(860px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) scale3d(${sc.toFixed(3)}, ${sc.toFixed(3)}, 1)`;
        };

        const springCfg = { damping: 21, stiffness: 230, mass: 0.44, restDelta: 0.01 };
        const scaleCfg = { damping: 24, stiffness: 250, mass: 0.44, restDelta: 0.002 };

        const sRx = createSpringValue(0, springCfg, (v) => {
          rx = v;
          applyFrame();
        });
        const sRy = createSpringValue(0, springCfg, (v) => {
          ry = v;
          applyFrame();
        });
        const sSc = createSpringValue(1, scaleCfg, (v) => {
          sc = v;
          applyFrame();
        });
        const sGl = createSpringValue(0, scaleCfg, (v) => {
          glOp = v;
          applyFrame();
        });

        st = {
          update(clientX, clientY) {
            const rect = coverEl.getBoundingClientRect();
            if (!rect.width || !rect.height) return;
            const maxDeg = parseFloat(coverEl.getAttribute("data-cover-tilt") || "10") || 10;
            const hoverScale = parseFloat(coverEl.getAttribute("data-cover-scale") || "1.04") || 1.04;
            const nx = Math.max(-0.5, Math.min(0.5, (clientX - rect.left) / rect.width - 0.5));
            const ny = Math.max(-0.5, Math.min(0.5, (clientY - rect.top) / rect.height - 0.5));
            const radial = Math.min(1, Math.hypot(nx * 2, ny * 2));

            targetScale = hoverScale;
            coverEl.classList.add("is-tilting");
            const stageEl = getStageForCover(coverEl);
            if (stageEl) stageEl.classList.add("is-tilting");

            coverEl.style.setProperty("--glare-x", `${((nx + 0.5) * 100).toFixed(1)}%`);
            coverEl.style.setProperty("--glare-y", `${((ny + 0.5) * 100).toFixed(1)}%`);
            sRx.set(-ny * 2 * maxDeg, false);
            sRy.set(nx * 2 * maxDeg, false);
            sSc.set(hoverScale, false);
            sGl.set(0.18 + radial * 0.24, false);
          },
          reset() {
            targetScale = 1;
            const stageEl = getStageForCover(coverEl);
            if (stageEl) stageEl.classList.remove("is-tilting");
            coverEl.classList.remove("is-tilting");
            sRx.set(0, false);
            sRy.set(0, false);
            sSc.set(1, false);
            sGl.set(0, false);
          },
        };
        states.set(coverEl, st);
        return st;
      };

      const resolveCover = (target) => {
        if (!target || typeof target.closest !== "function") return null;
        const direct = target.closest("[data-cover-tilt]");
        if (direct) return direct;
        const stage = target.closest(".lib-art-stage, .q-cover-stage, .cover-vinyl-stage");
        return stage ? stage.querySelector("[data-cover-tilt]") : null;
      };

      const onPointerMove = (e) => {
        if (e.pointerType === "touch") return;
        const nextCover = resolveCover(e.target);
        if (activeCover && activeCover !== nextCover) {
          ensureCoverState(activeCover).reset();
        }
        activeCover = nextCover;
        if (activeCover) {
          ensureCoverState(activeCover).update(e.clientX, e.clientY);
        }
      };

      const resetActiveCover = () => {
        if (!activeCover) return;
        ensureCoverState(activeCover).reset();
        activeCover = null;
      };

      document.addEventListener("pointermove", onPointerMove, { passive: true });
      document.addEventListener("pointerleave", resetActiveCover, { passive: true });
      window.addEventListener("blur", resetActiveCover, { passive: true });

      this._coverTiltCleanup = () => {
        document.removeEventListener("pointermove", onPointerMove);
        document.removeEventListener("pointerleave", resetActiveCover);
        window.removeEventListener("blur", resetActiveCover);
        resetActiveCover();
      };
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
            duration: 0.28,
            ease: "power3.out",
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
            duration: 0.38,
            ease: "expo.out",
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
            { opacity: 0, y: 8, scale: 0.975 },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.28,
              stagger: { amount: 0.08 },
              delay: 0.08,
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
          duration: 0.28,
          ease: "power2.inOut",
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
       10. DRAWER, POPOVERS & ISOLATED MODAL LENIS + SNAPPY CHOREOGRAPHY
       ---------------------------------------------------------------------- */
    openDrawer(drawerEl, backdropEl) {
      if (!drawerEl) return;
      if (this._drawerCloseTimer) {
        window.clearTimeout(this._drawerCloseTimer);
        this._drawerCloseTimer = 0;
      }
      this.pauseMainScroll();
      if (backdropEl) {
        backdropEl.classList.remove("hidden");
        backdropEl.classList.remove("is-open");
        void backdropEl.offsetWidth;
        backdropEl.classList.add("is-open");
      }
      drawerEl.classList.add("open");

      if (!REDUCED_MOTION && window.gsap) {
        const items = Array.from(
          drawerEl.querySelectorAll(
            ".drawer-track-tools:not(.hidden), .drawer-body > .field:not(.hidden), .drawer-body > .two-col-mini:not(.hidden), .drawer-checks:not(.hidden), .drawer-footer:not(.hidden)"
          )
        )
          .filter((el) => el.offsetHeight > 0)
          .slice(0, 10);
        if (items.length) {
          window.gsap.killTweensOf(items);
          window.gsap.fromTo(
            items,
            { opacity: 0.01, y: 10 },
            {
              opacity: 1,
              y: 0,
              duration: 0.30,
              delay: 0.07,
              stagger: { amount: 0.11, from: "start" },
              ease: "expo.out",
              clearProps: "transform,opacity",
              overwrite: "auto",
            }
          );
        }
      }
    },

    closeDrawer(drawerEl, backdropEl) {
      if (this._drawerCloseTimer) {
        window.clearTimeout(this._drawerCloseTimer);
        this._drawerCloseTimer = 0;
      }
      if (drawerEl) drawerEl.classList.remove("open");
      if (backdropEl) {
        backdropEl.classList.remove("is-open");
        if (REDUCED_MOTION) {
          backdropEl.classList.add("hidden");
        } else {
          this._drawerCloseTimer = window.setTimeout(() => {
            if (drawerEl && !drawerEl.classList.contains("open")) {
              backdropEl.classList.add("hidden");
            }
            this._drawerCloseTimer = 0;
          }, 260);
        }
      }
      this.resumeMainScroll();
    },

    togglePopover(popoverEl, open) {
      if (!popoverEl) return;
      const gsap = window.gsap;
      const show = Boolean(open);
      if (gsap) gsap.killTweensOf(popoverEl);

      if (show) {
        popoverEl.classList.remove("hidden");
        this.syncSegmentedGliders(true, popoverEl);
        if (gsap && !REDUCED_MOTION) {
          gsap.fromTo(
            popoverEl,
            { opacity: 0, y: 10, scale: 0.972 },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              duration: 0.24,
              ease: "expo.out",
              clearProps: "transform,opacity",
            }
          );
        }
      } else {
        if (popoverEl.classList.contains("hidden")) return;
        if (gsap && !REDUCED_MOTION) {
          gsap.to(popoverEl, {
            opacity: 0,
            y: 8,
            scale: 0.98,
            duration: 0.17,
            ease: "power2.inOut",
            onComplete: () => {
              popoverEl.classList.add("hidden");
              popoverEl.style.opacity = "";
              popoverEl.style.transform = "";
            },
          });
        } else {
          popoverEl.classList.add("hidden");
        }
      }
    },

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
        gsap.fromTo(overlayEl, { opacity: 0 }, { opacity: 1, duration: 0.24, ease: "power2.out" });
        if (sheetEl) {
          gsap.killTweensOf(sheetEl);
          gsap.fromTo(
            sheetEl,
            { y: 20, scale: 0.972, opacity: 0 },
            {
              y: 0,
              scale: 1,
              opacity: 1,
              duration: 0.36,
              ease: "expo.out",
              clearProps: "transform,opacity",
            }
          );
        }
      }

      // Mount isolated Lenis inside modal body after entrance settles
      if (scrollEl && !REDUCED_MOTION && typeof window.Lenis === "function") {
        this._modalTimer = window.setTimeout(() => {
          try {
            this._modalLenis = new window.Lenis({
              wrapper: scrollEl,
              content: scrollEl.firstElementChild || scrollEl,
              duration: 1.15,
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
        }, 220);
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

      const tl = gsap.timeline({ onComplete: finish });
      if (sheetEl) {
        tl.to(sheetEl, {
          y: 12,
          scale: 0.99,
          opacity: 0,
          duration: 0.21,
          ease: "power2.inOut",
        });
      }
      tl.to(
        overlayEl,
        {
          opacity: 0,
          duration: 0.20,
          ease: "power2.inOut",
        },
        "<"
      );
    },

    pauseMainScroll() {
      if (this.lenis) this.lenis.stop();
    },

    /* ----------------------------------------------------------------------
       11. BOUNDED STAGGERED GPU CARD & COMMAND ENTRANCES (<= 130MS TAIL)
       ---------------------------------------------------------------------- */
    animateCardsStagger(container, selector) {
      if (!container || !selector || REDUCED_MOTION || !window.gsap) return;
      const cards = Array.from(container.querySelectorAll(selector)).slice(0, 18);
      if (!cards.length) return;
      window.gsap.killTweensOf(cards);
      window.gsap.fromTo(
        cards,
        { opacity: 0.42, y: 8, scale: 0.992 },
        {
          opacity: 1,
          y: 0,
          scale: 1,
          duration: 0.28,
          stagger: { amount: 0.08, from: "start" },
          ease: "expo.out",
          clearProps: "transform,opacity",
          overwrite: "auto",
        }
      );
    },

    animateCommandRows(listEl) {
      if (!listEl || REDUCED_MOTION || !window.gsap) return;
      const rows = Array.from(listEl.querySelectorAll(".cmd-item")).slice(0, 12);
      if (!rows.length) return;
      window.gsap.killTweensOf(rows);
      window.gsap.fromTo(
        rows,
        { opacity: 0.01, y: 8 },
        {
          opacity: 1,
          y: 0,
          duration: 0.26,
          delay: 0.04,
          stagger: { amount: 0.09, from: "start" },
          ease: "expo.out",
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
            window.gsap.to(sheetEl, { y: 0, duration: 0.28, ease: "power3.out", clearProps: "transform" });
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
