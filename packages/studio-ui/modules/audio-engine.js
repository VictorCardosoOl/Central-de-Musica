/* Central Studio — Motor WebAudio, FFT Spectrum Analyzer Reativo, 3-Band Biquad EQ & Palco .LRC */

window.StudioAudioMixin = {
  currentPlayingPath: null,
  audioSourceNode: null,
  eqLowNode: null,
  eqMidNode: null,
  eqAirNode: null,
  eqGains: { low: 0, mid: 0, air: 0 },
  eqPreset: "flat",
  dockLyricsOpen: false,
  dockEqOpen: false,
  _spectrumBarCount: 28,
  _spectrumBars: null,
  _spectrumPeaks: null,
  _spectrumLastTs: 0,
  _syntheticPhase: 0,
  _lastVolumeBeforeMute: 88,
  _volAdjustTimer: null,
  _spectrumPulseTimer: null,

  fmtSec(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  },

  _ensureSpectrumBuffers() {
    const n = this._spectrumBarCount || 28;
    if (!this._spectrumBars || this._spectrumBars.length !== n) {
      this._spectrumBars = new Float32Array(n);
      this._spectrumPeaks = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        const idle = this._getIdleBarLevel(i, n, 0);
        this._spectrumBars[i] = idle;
        this._spectrumPeaks[i] = idle;
      }
    }
  },

  _getIdleBarLevel(index, count, phase = 0) {
    const norm = count > 1 ? index / (count - 1) : 0.5;
    const arch = Math.sin(norm * Math.PI);
    const ripple = 0.5 + 0.5 * Math.sin(norm * 8.4 + phase);
    return 0.08 + arch * (0.08 + ripple * 0.07);
  },

  _computeLogSpectrumBands(freqBins, barCount) {
    const count = Math.max(1, barCount);
    const binLen = freqBins ? freqBins.length : 0;
    const out = new Float32Array(count);
    if (binLen === 0) return out;

    const sampleRate = this.audioCtx && this.audioCtx.sampleRate ? this.audioCtx.sampleRate : 44100;
    const fftSize = this.analyser && this.analyser.fftSize ? this.analyser.fftSize : 256;
    const nyquist = Math.max(4000, sampleRate / 2);
    const hzPerBin = nyquist / Math.max(1, fftSize / 2);
    const minHz = 55;
    const maxHz = Math.min(6800, nyquist * 0.72);
    const logRatio = Math.log(maxHz / minHz);

    for (let i = 0; i < count; i++) {
      const f0 = minHz * Math.exp((i / count) * logRatio);
      const f1 = minHz * Math.exp(((i + 1) / count) * logRatio);
      const b0 = Math.max(0, Math.min(binLen - 1, Math.floor(f0 / hzPerBin)));
      const b1 = Math.max(b0, Math.min(binLen - 1, Math.ceil(f1 / hzPerBin)));

      let peak = 0;
      let sum = 0;
      const span = b1 - b0 + 1;
      for (let b = b0; b <= b1; b++) {
        const v = (freqBins[b] || 0) / 255;
        sum += v;
        if (v > peak) peak = v;
      }
      const avg = sum / span;
      const bandPos = i / Math.max(1, count - 1);
      const tilt = 0.86 + bandPos * 0.56;
      const combined = Math.min(1, (avg * 0.55 + peak * 0.45) * tilt);
      const curved = Math.pow(combined, 1.32);
      out[i] = Math.max(0.06, Math.min(0.98, curved));
    }
    return out;
  },

  setupAudioEngine() {
    const audio = document.getElementById("html5-audio");
    if (!audio) return;

    audio.volume = 0.88;
    this._ensureSpectrumBuffers();
    this._syncVolumeFeedback(88, false);
    this._bindTactilePlayerFeedback();

    audio.addEventListener("timeupdate", () => {
      const cur = audio.currentTime || 0;
      const dur = audio.duration && isFinite(audio.duration) ? audio.duration : 0;
      const lbl = document.getElementById("dock-time-lbl");
      if (lbl) lbl.textContent = `${this.fmtSec(cur)} / ${this.fmtSec(dur)}`;
      const seek = document.getElementById("dock-seek");
      if (seek && dur > 0) {
        seek.value = String(Math.round((cur / dur) * 1000));
      }
      this.updateWaveformProgress(dur > 0 ? cur / dur : 0);
      this.updateSyncedLyrics(cur * 1000);
    });

    audio.addEventListener("play", () => {
      this.setPlayIcon(true);
      this.triggerSpectrumImpulse();
      this.startSpectrumLoop();
    });

    audio.addEventListener("pause", () => {
      this.setPlayIcon(false);
    });

    audio.addEventListener("ended", () => {
      this.setPlayIcon(false);
      this.playAdjacentTrack(1);
    });

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && !audio.paused && !this.spectrumRafId) {
        this.startSpectrumLoop();
      }
    });

    this.drawIdleSpectrum();
  },

  _bindTactilePlayerFeedback() {
    const volSlider = document.getElementById("dock-vol");
    const volGroup = document.getElementById("dock-vol-group");
    if (volSlider && volGroup && !volSlider.dataset.tactileBound) {
      volSlider.dataset.tactileBound = "1";
      const markAdjusting = () => {
        volGroup.classList.add("is-adjusting");
        if (this._volAdjustTimer) clearTimeout(this._volAdjustTimer);
        this._volAdjustTimer = setTimeout(() => volGroup.classList.remove("is-adjusting"), 720);
      };
      volSlider.addEventListener("pointerdown", () => volGroup.classList.add("is-dragging", "is-adjusting"));
      volSlider.addEventListener("input", markAdjusting);
      volSlider.addEventListener("wheel", (e) => {
        e.preventDefault();
        const delta = e.deltaY < 0 ? 5 : -5;
        const next = Math.max(0, Math.min(100, Number(volSlider.value || 0) + delta));
        volSlider.value = String(next);
        this.setVolume(next);
        markAdjusting();
      }, { passive: false });
      window.addEventListener("pointerup", () => volGroup.classList.remove("is-dragging"), { passive: true });
    }

    const seekSlider = document.getElementById("dock-seek");
    const waveWrap = document.getElementById("dock-waveform-wrap");
    if (seekSlider && waveWrap && !seekSlider.dataset.tactileBound) {
      seekSlider.dataset.tactileBound = "1";
      seekSlider.addEventListener("pointerdown", () => waveWrap.classList.add("is-scrubbing"));
      window.addEventListener("pointerup", () => waveWrap.classList.remove("is-scrubbing"), { passive: true });
    }
  },

  triggerSpectrumImpulse() {
    const stage = document.getElementById("dock-spectrum-stage");
    if (!stage) return;
    stage.classList.remove("is-pulsing");
    void stage.offsetWidth;
    stage.classList.add("is-pulsing");
    if (this._spectrumPulseTimer) clearTimeout(this._spectrumPulseTimer);
    this._spectrumPulseTimer = setTimeout(() => stage.classList.remove("is-pulsing"), 460);
  },

  _syncVolumeFeedback(percentVal, pulse = true) {
    const pct = Math.max(0, Math.min(100, Math.round(Number(percentVal) || 0)));
    const volGroup = document.getElementById("dock-vol-group");
    const volSlider = document.getElementById("dock-vol");
    const readout = document.getElementById("dock-vol-readout");
    if (volSlider && Number(volSlider.value) !== pct) {
      volSlider.value = String(pct);
    }
    if (volGroup) {
      volGroup.style.setProperty("--vol-pct", `${pct}%`);
      volGroup.classList.toggle("is-muted", pct === 0);
      volGroup.classList.toggle("is-low", pct > 0 && pct < 50);
      volGroup.classList.toggle("is-high", pct >= 50);
      if (pulse) {
        volGroup.classList.add("is-adjusting");
        if (this._volAdjustTimer) clearTimeout(this._volAdjustTimer);
        this._volAdjustTimer = setTimeout(() => volGroup.classList.remove("is-adjusting"), 720);
      }
    }
    if (readout) {
      readout.textContent = pct === 0 ? "Mudo" : `${pct}%`;
    }
  },

  ensureAudioGraph() {
    const audio = document.getElementById("html5-audio");
    if (!audio) return;
    if (!this.audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      this.audioCtx = new Ctx();
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.72;
      this.analyser.minDecibels = -80;
      this.analyser.maxDecibels = -10;

      this.eqLowNode = this.audioCtx.createBiquadFilter();
      this.eqLowNode.type = "lowshelf";
      this.eqLowNode.frequency.value = 80;
      this.eqLowNode.gain.value = this.eqGains.low || 0;

      this.eqMidNode = this.audioCtx.createBiquadFilter();
      this.eqMidNode.type = "peaking";
      this.eqMidNode.frequency.value = 1200;
      this.eqMidNode.Q.value = 1.0;
      this.eqMidNode.gain.value = this.eqGains.mid || 0;

      this.eqAirNode = this.audioCtx.createBiquadFilter();
      this.eqAirNode.type = "highshelf";
      this.eqAirNode.frequency.value = 10000;
      this.eqAirNode.gain.value = this.eqGains.air || 0;

      try {
        this.audioSourceNode = this.audioCtx.createMediaElementSource(audio);
        this.audioSourceNode.connect(this.eqLowNode);
        this.eqLowNode.connect(this.eqMidNode);
        this.eqMidNode.connect(this.eqAirNode);
        this.eqAirNode.connect(this.analyser);
        this.analyser.connect(this.audioCtx.destination);
      } catch (_) {
        // Fallback if already connected
      }
    }
    if (this.audioCtx && this.audioCtx.state === "suspended") {
      this.audioCtx.resume().catch(() => {});
    }
  },

  async playTrack(filePath, title = "", artist = "") {
    if (!filePath) return;
    this.currentPlayingPath = filePath;
    const dockEl = document.getElementById("bottom-player-dock");
    if (dockEl) dockEl.classList.remove("hidden");

    const res = await this.api("prepare_stream", filePath);
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Não foi possível reproduzir esta faixa.", "error");
      return;
    }

    const libMatch = Array.isArray(this.libraryCache) ? this.libraryCache.find((t) => t.file_path === filePath) : null;
    const displayTitle = res.title || (libMatch && libMatch.title) || title || res.file_name || "Faixa em reprodução";
    const displayArtist = res.artist || (libMatch && libMatch.artist) || artist || "Central Studio";
    const titleEl = document.getElementById("dock-track-title");
    if (titleEl) titleEl.textContent = `${displayArtist} — ${displayTitle}`;
    const popTrack = document.getElementById("lyrics-popover-track");
    if (popTrack) popTrack.textContent = `${displayArtist} — ${displayTitle}`;

    const rawSynced = Array.isArray(res.synced_lyrics) ? res.synced_lyrics : [];
    this.syncedLyrics = rawSynced
      .map((item) => {
        if (Array.isArray(item) && item.length >= 2) return [Number(item[0]) || 0, String(item[1] || "")];
        if (item && typeof item === "object") return [Number(item.time_ms) || 0, String(item.text || "")];
        return null;
      })
      .filter(Boolean);
    this.plainLyrics = Array.isArray(res.plain_lyrics) ? res.plain_lyrics : [];
    this.renderLyricsStage();

    const lrcBtn = document.getElementById("dock-lyrics-btn");
    if (lrcBtn) {
      lrcBtn.classList.toggle("is-ready", this.syncedLyrics.length > 0 || this.plainLyrics.length > 0);
    }

    const coverSrc = res.cover_url || (libMatch && libMatch.cover_url) || "";
    const artImg = document.getElementById("dock-art-img");
    if (artImg) {
      if (coverSrc) {
        artImg.src = coverSrc;
        artImg.classList.remove("hidden");
        this.extractAmbientColorFromCover(coverSrc);
      } else {
        artImg.classList.add("hidden");
        this.applyDockAmbientColor("14, 59, 67");
      }
    }

    const streamUrl = res.stream_url || res.url;
    const audio = document.getElementById("html5-audio");
    if (audio && streamUrl) {
      this.ensureAudioGraph();
      audio.src = streamUrl;
      audio.play().catch(() => {
        this.setPlayIcon(true);
        this.startSpectrumLoop();
      });
    }
  },

  toggleAudioPlay() {
    const audio = document.getElementById("html5-audio");
    if (!audio) return;
    if (!audio.src || !this.currentPlayingPath) {
      const list = this.libraryCache || [];
      const firstTrack = list[0];
      if (firstTrack) {
        this.playTrack(firstTrack.file_path, firstTrack.title, firstTrack.artist);
      } else {
        this.showToast("Selecione uma música na Biblioteca para iniciar a reprodução.", "info");
      }
      return;
    }
    this.ensureAudioGraph();
    if (audio.paused) {
      audio.play().catch(() => {});
    } else {
      audio.pause();
    }
  },

  playAdjacentTrack(delta) {
    const list = this.libraryCache || [];
    if (!list.length) return;
    const currIdx = list.findIndex((t) => t.file_path === this.currentPlayingPath);
    const nextIdx = currIdx >= 0 ? (currIdx + delta + list.length) % list.length : 0;
    const target = list[nextIdx];
    if (target) {
      this.playTrack(target.file_path, target.title, target.artist);
    }
  },

  seekAudio(sliderVal) {
    const audio = document.getElementById("html5-audio");
    if (!audio || !audio.duration || !isFinite(audio.duration)) return;
    const ratio = Math.max(0, Math.min(1, Number(sliderVal) / 1000));
    audio.currentTime = ratio * audio.duration;
    this.updateWaveformProgress(ratio);
  },

  setVolume(val) {
    const audio = document.getElementById("html5-audio");
    const pct = Math.max(0, Math.min(100, Math.round(Number(val) || 0)));
    if (pct > 0) {
      this._lastVolumeBeforeMute = pct;
    }
    if (audio) {
      audio.volume = pct / 100;
    }
    this._syncVolumeFeedback(pct, true);
  },

  toggleAudioMute() {
    const audio = document.getElementById("html5-audio");
    const volSlider = document.getElementById("dock-vol");
    const currentPct = volSlider ? Math.round(Number(volSlider.value) || 0) : Math.round(((audio && audio.volume) || 0.88) * 100);
    if (currentPct > 0) {
      this._lastVolumeBeforeMute = currentPct;
      this.setVolume(0);
    } else {
      const restore = Math.max(20, this._lastVolumeBeforeMute || 88);
      this.setVolume(restore);
    }
  },

  setPlayIcon(isPlaying) {
    const svg = document.getElementById("dock-play-svg");
    const badge = document.getElementById("dock-art-badge");
    const dock = document.getElementById("bottom-player-dock");
    if (svg) {
      svg.innerHTML = isPlaying
        ? `<rect x="6" y="4" width="4" height="16" fill="currentColor"/><rect x="14" y="4" width="4" height="16" fill="currentColor"/>`
        : `<polygon points="5 3 19 12 5 21 5 3" fill="currentColor"/>`;
    }
    if (badge) {
      badge.classList.toggle("is-spinning", !!isPlaying);
    }
    if (dock) {
      dock.classList.toggle("is-playing", !!isPlaying);
      dock.dataset.spectrumState = isPlaying ? "playing" : "idle";
    }
  },

  updateWaveformProgress(ratio) {
    const wrap = document.getElementById("dock-waveform-bars");
    if (!wrap) return;
    const spans = wrap.querySelectorAll("span");
    const clamped = Math.max(0, Math.min(1, ratio));
    const activeCount = Math.round(spans.length * clamped);
    spans.forEach((sp, i) => {
      sp.classList.toggle("is-played", i < activeCount);
      sp.classList.toggle("is-playhead", activeCount > 0 && i === activeCount - 1);
    });
  },

  _syncWaveformSpans(bars, isPlaying) {
    const wrap = document.getElementById("dock-waveform-bars");
    if (!wrap) return;
    const spans = wrap.querySelectorAll("span");
    const n = spans.length;
    if (!n) return;
    const bLen = bars.length;
    for (let i = 0; i < n; i++) {
      if (!isPlaying) {
        spans[i].style.setProperty("--live-scale", "1");
        continue;
      }
      const mappedIdx = Math.min(bLen - 1, Math.floor((i / n) * bLen));
      const energy = bars[mappedIdx] || 0;
      const scale = 0.62 + energy * 0.78;
      spans[i].style.setProperty("--live-scale", scale.toFixed(3));
    }
  },

  _renderSpectrumCanvas(bars, peaks, isPlaying) {
    const canvas = document.getElementById("dock-live-spectrum");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cssW = canvas.clientWidth || 224;
    const cssH = canvas.clientHeight || 36;
    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, cssW, cssH);

    const count = bars.length;
    const gap = 3;
    const barW = Math.max(2.5, (cssW - gap * (count - 1)) / count);
    const baseLineY = cssH - 6;
    const maxBarH = baseLineY - 4;

    // Subtle acoustic baseline hairline
    ctx.fillStyle = "rgba(8, 28, 27, 0.11)";
    ctx.fillRect(0, baseLineY, cssW, 1);

    // Signature Dark Green -> Emerald -> Petrol Blue -> Oceanic Teal -> Turquoise spectrum gradient
    const barGrad = ctx.createLinearGradient(0, baseLineY, 0, 3);
    if (isPlaying) {
      barGrad.addColorStop(0, "#0B3B2E");
      barGrad.addColorStop(0.28, "#115E49");
      barGrad.addColorStop(0.56, "#0D4E5E");
      barGrad.addColorStop(0.80, "#197683");
      barGrad.addColorStop(1, "#2FA39A");
    } else {
      barGrad.addColorStop(0, "rgba(8, 28, 27, 0.24)");
      barGrad.addColorStop(1, "rgba(61, 82, 82, 0.28)");
    }

    const reflectGrad = ctx.createLinearGradient(0, baseLineY + 1, 0, cssH);
    reflectGrad.addColorStop(0, isPlaying ? "rgba(47, 163, 154, 0.24)" : "rgba(8, 28, 27, 0.05)");
    reflectGrad.addColorStop(1, "rgba(103, 196, 186, 0)");

    for (let i = 0; i < count; i++) {
      const level = Math.max(0.06, Math.min(1, bars[i] || 0.06));
      const peak = Math.max(level, Math.min(1, peaks[i] || level));
      const barH = Math.max(2.5, level * maxBarH);
      const x = i * (barW + gap);
      const y = baseLineY - barH;
      const radius = Math.min(barW / 2, barH / 2, 2);

      ctx.fillStyle = barGrad;
      ctx.beginPath();
      if (typeof ctx.roundRect === "function") {
        ctx.roundRect(x, y, barW, barH, [radius, radius, 1, 1]);
      } else {
        ctx.rect(x, y, barW, barH);
      }
      ctx.fill();

      const reflH = Math.min(5, Math.max(1.5, barH * 0.22));
      ctx.fillStyle = reflectGrad;
      ctx.fillRect(x, baseLineY + 1, barW, reflH);

      if (isPlaying && peak > 0.16) {
        const peakY = Math.max(2, baseLineY - peak * maxBarH - 2);
        ctx.fillStyle = "rgba(8, 28, 27, 0.80)";
        ctx.beginPath();
        if (typeof ctx.roundRect === "function") {
          ctx.roundRect(x, peakY, barW, 1.8, 1);
        } else {
          ctx.rect(x, peakY, barW, 1.8);
        }
        ctx.fill();
      }
    }

    ctx.restore();
  },

  drawIdleSpectrum() {
    this._ensureSpectrumBuffers();
    const count = this._spectrumBars.length;
    for (let i = 0; i < count; i++) {
      const idle = this._getIdleBarLevel(i, count, 0);
      this._spectrumBars[i] = idle;
      this._spectrumPeaks[i] = idle;
    }
    this._renderSpectrumCanvas(this._spectrumBars, this._spectrumPeaks, false);
    this._syncWaveformSpans(this._spectrumBars, false);
    const dock = document.getElementById("bottom-player-dock");
    if (dock) {
      dock.dataset.spectrumState = "idle";
      dock.dataset.spectrumEnergy = "0.00";
    }
  },

  startSpectrumLoop() {
    this.stopSpectrumLoop(false);
    this._ensureSpectrumBuffers();

    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const freqData = new Uint8Array(this.analyser ? this.analyser.frequencyBinCount : 128);
    this._spectrumLastTs = performance.now();

    const renderFrame = (now) => {
      if (document.hidden) {
        this.spectrumRafId = null;
        return;
      }
      const dt = Math.max(0.008, Math.min(0.06, (now - this._spectrumLastTs) / 1000));
      this._spectrumLastTs = now;

      const audio = document.getElementById("html5-audio");
      const isPlaying = !!(audio && !audio.paused && !audio.ended);
      const count = this._spectrumBars.length;

      let targetBands;
      if (isPlaying) {
        this._syntheticPhase += dt * 5.2;
        let maxRaw = 0;
        if (this.analyser) {
          if (freqData.length !== this.analyser.frequencyBinCount) {
            // Re-sync if analyser was created after loop started
            this.startSpectrumLoop();
            return;
          }
          this.analyser.getByteFrequencyData(freqData);
          for (let b = 0; b < freqData.length; b++) {
            if (freqData[b] > maxRaw) maxRaw = freqData[b];
          }
        }

        if (maxRaw > 6) {
          targetBands = this._computeLogSpectrumBands(freqData, count);
        } else {
          // Graceful musical fallback while audio buffer warms up
          targetBands = new Float32Array(count);
          const lowBoost = (this.eqGains.low || 0) / 36;
          const midBoost = (this.eqGains.mid || 0) / 36;
          const airBoost = (this.eqGains.air || 0) / 36;
          for (let i = 0; i < count; i++) {
            const p = i / Math.max(1, count - 1);
            const eqMod = p < 0.3 ? lowBoost : p < 0.72 ? midBoost : airBoost;
            const wave =
              0.38 +
              0.26 * Math.sin(this._syntheticPhase * 1.1 + i * 0.42) +
              0.16 * Math.cos(this._syntheticPhase * 1.85 - i * 0.68) +
              0.1 * Math.sin(this._syntheticPhase * 2.9 + i * 0.9);
            const arch = 0.55 + 0.45 * Math.sin(p * Math.PI);
            targetBands[i] = Math.max(0.08, Math.min(0.96, wave * arch + eqMod));
          }
        }
      } else {
        targetBands = new Float32Array(count);
        for (let i = 0; i < count; i++) {
          targetBands[i] = this._getIdleBarLevel(i, count, 0);
        }
      }

      // Exponential attack / silky release + 3-tap spatial wave blend + peak gravity
      const attackRate = prefersReduced ? 8 : 24;
      const releaseRate = prefersReduced ? 5 : 7.5;
      const peakFallRate = prefersReduced ? 0.35 : 0.54;
      const attackAlpha = 1 - Math.exp(-attackRate * dt);
      const releaseAlpha = 1 - Math.exp(-releaseRate * dt);

      const raw = new Float32Array(count);
      let maxDelta = 0;
      for (let i = 0; i < count; i++) {
        const prev = this._spectrumBars[i];
        const target = targetBands[i];
        const alpha = target >= prev ? attackAlpha : releaseAlpha;
        const next = prev + (target - prev) * alpha;
        raw[i] = next;
        const diff = Math.abs(next - target);
        if (diff > maxDelta) maxDelta = diff;
      }

      let energySum = 0;
      for (let i = 0; i < count; i++) {
        const left = raw[Math.max(0, i - 1)];
        const center = raw[i];
        const right = raw[Math.min(count - 1, i + 1)];
        const blended = center * 0.72 + (left + right) * 0.14;
        this._spectrumBars[i] = blended;
        this._spectrumPeaks[i] = Math.max(
          blended,
          Math.max(0.08, this._spectrumPeaks[i] - peakFallRate * dt)
        );
        energySum += blended;
      }

      const avgEnergy = energySum / count;
      this._renderSpectrumCanvas(this._spectrumBars, this._spectrumPeaks, isPlaying);
      this._syncWaveformSpans(this._spectrumBars, isPlaying);

      const dock = document.getElementById("bottom-player-dock");
      if (dock) {
        dock.dataset.spectrumState = isPlaying ? "playing" : "idle";
        dock.dataset.spectrumEnergy = avgEnergy.toFixed(2);
        dock.style.setProperty("--spectrum-energy", avgEnergy.toFixed(3));
      }

      // Keep running while playing OR smoothly settling down to idle contour
      if (isPlaying || maxDelta > 0.008) {
        this.spectrumRafId = requestAnimationFrame(renderFrame);
      } else {
        this.spectrumRafId = null;
        this.drawIdleSpectrum();
      }
    };

    this.spectrumRafId = requestAnimationFrame(renderFrame);
  },

  stopSpectrumLoop(redrawIdle = true) {
    if (this.spectrumRafId) {
      cancelAnimationFrame(this.spectrumRafId);
      this.spectrumRafId = null;
    }
    if (redrawIdle) {
      this.drawIdleSpectrum();
    }
  },

  toggleDockLyrics(forceState = null) {
    const pop = document.getElementById("dock-lyrics-popover");
    if (!pop) return;
    this.dockLyricsOpen = forceState !== null ? Boolean(forceState) : pop.classList.contains("hidden");
    if (this.dockLyricsOpen) {
      this.toggleDockEq(false);
    }
    if (window.StudioMotion && typeof window.StudioMotion.togglePopover === "function") {
      window.StudioMotion.togglePopover(pop, this.dockLyricsOpen);
    } else {
      pop.classList.toggle("hidden", !this.dockLyricsOpen);
    }
  },

  toggleDockEq(forceState = null) {
    const pop = document.getElementById("dock-eq-popover");
    const eqTrigger = document.getElementById("dock-eq-trigger");
    if (!pop) return;
    this.dockEqOpen = forceState !== null ? Boolean(forceState) : pop.classList.contains("hidden");
    if (this.dockEqOpen) {
      this.toggleDockLyrics(false);
    }
    if (window.StudioMotion && typeof window.StudioMotion.togglePopover === "function") {
      window.StudioMotion.togglePopover(pop, this.dockEqOpen);
    } else {
      pop.classList.toggle("hidden", !this.dockEqOpen);
    }
    if (eqTrigger) {
      eqTrigger.classList.toggle("is-active", this.dockEqOpen);
      eqTrigger.setAttribute("aria-expanded", String(this.dockEqOpen));
    }
  },

  setEqBand(band, dbValue) {
    const val = Math.max(-12, Math.min(12, Number(dbValue) || 0));
    this.eqGains[band] = val;
    const slider = document.getElementById(`eq-${band}-slider`);
    if (slider && Number(slider.value) !== val) slider.value = String(val);
    const lbl = document.getElementById(`eq-${band}-val`);
    if (lbl) lbl.textContent = `${val > 0 ? "+" : ""}${val.toFixed(1)} dB`;

    if (band === "low" && this.eqLowNode) this.eqLowNode.gain.value = val;
    if (band === "mid" && this.eqMidNode) this.eqMidNode.gain.value = val;
    if (band === "air" && this.eqAirNode) this.eqAirNode.gain.value = val;
  },

  applyEqPreset(presetKey) {
    const presets = {
      flat: { low: 0, mid: 0, air: 0 },
      vinyl: { low: 3.5, mid: 1.0, air: -2.0 },
      vocal: { low: -1.5, mid: 4.0, air: 1.5 },
      air: { low: 2.0, mid: -1.0, air: 4.5 },
    };
    const p = presets[presetKey] || presets.flat;
    this.eqPreset = presetKey;
    document.querySelectorAll(".eq-preset-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.preset === presetKey);
    });
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.querySelector(".eq-preset-pills"),
        ".eq-preset-pill",
        false
      );
    }
    this.setEqBand("low", p.low);
    this.setEqBand("mid", p.mid);
    this.setEqBand("air", p.air);
  },

  renderLyricsStage() {
    const box = document.getElementById("dock-lyrics-scroll");
    const ticker = document.getElementById("dock-lyric-line");
    if (!box) return;

    if (this.syncedLyrics && this.syncedLyrics.length > 0) {
      if (ticker) ticker.textContent = this.syncedLyrics[0][1] || "♪ Letra sincronizada pronta";
      box.innerHTML = this.syncedLyrics
        .map(([ms, line], idx) => {
          const sec = Math.floor(ms / 1000);
          return `
          <button type="button" class="lyric-stage-line ${idx === 0 ? "is-active" : ""}" data-action="seek-lyric-line" data-time-ms="${ms}" data-lyric-idx="${idx}">
            <span class="lyric-time-chip">${this.fmtSec(sec)}</span>
            <span>${this.esc(line)}</span>
          </button>`;
        })
        .join("");
      return;
    }

    if (this.plainLyrics && this.plainLyrics.length > 0) {
      if (ticker) ticker.textContent = this.plainLyrics[0] || "♪ Letra disponível";
      box.innerHTML = this.plainLyrics
        .map((line) => `<div class="lyric-stage-line"><span>${this.esc(line)}</span></div>`)
        .join("");
      return;
    }

    if (ticker) ticker.textContent = "Monitoramento acústico ativo • Clique em LRC";
    box.innerHTML = `<p class="dock-lyrics-empty">Nenhuma letra sincronizada (.LRC) embutida nesta faixa. Use "Buscar Letra .LRC" no editor para adicionar.</p>`;
  },

  seekLyricLine(timeMs) {
    const audio = document.getElementById("html5-audio");
    if (!audio || !isFinite(timeMs)) return;
    if (audio.duration && isFinite(audio.duration)) {
      audio.currentTime = Math.min(audio.duration, Math.max(0, timeMs / 1000));
    }
    this.updateSyncedLyrics(timeMs);
  },

  updateSyncedLyrics(currentMs) {
    if (!this.syncedLyrics || !this.syncedLyrics.length) return;
    let activeIdx = 0;
    for (let i = 0; i < this.syncedLyrics.length; i++) {
      if (currentMs >= this.syncedLyrics[i][0]) {
        activeIdx = i;
      } else {
        break;
      }
    }
    const lineText = this.syncedLyrics[activeIdx] ? this.syncedLyrics[activeIdx][1] : "";
    const ticker = document.getElementById("dock-lyric-line");
    if (ticker && lineText) {
      ticker.textContent = lineText;
    }
    const box = document.getElementById("dock-lyrics-scroll");
    if (!box) return;
    const rows = box.querySelectorAll(".lyric-stage-line");
    rows.forEach((r, idx) => {
      const isAct = idx === activeIdx;
      if (isAct && !r.classList.contains("is-active")) {
        r.classList.add("is-active");
        if (this.dockLyricsOpen) {
          r.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      } else if (!isAct) {
        r.classList.remove("is-active");
      }
    });
  },

  extractAmbientColorFromCover(coverUrl) {
    if (!coverUrl) return;
    const img = new Image();
    img.crossOrigin = "Anonymous";
    img.addEventListener("load", () => {
      try {
        const c = document.createElement("canvas");
        c.width = 16;
        c.height = 16;
        const ctx = c.getContext("2d");
        if (!ctx) return;
        ctx.drawImage(img, 0, 0, 16, 16);
        const data = ctx.getImageData(0, 0, 16, 16).data;
        let r = 0, g = 0, b = 0, count = 0;
        for (let i = 0; i < data.length; i += 4) {
          r += data[i];
          g += data[i + 1];
          b += data[i + 2];
          count++;
        }
        if (count > 0) {
          this.applyDockAmbientColor(`${Math.round(r / count)}, ${Math.round(g / count)}, ${Math.round(b / count)}`);
        }
      } catch (_) {
        this.applyDockAmbientColor("14, 59, 67");
      }
    });
    img.addEventListener("error", () => {
      this.applyDockAmbientColor("14, 59, 67");
    });
    img.src = coverUrl;
  },

  applyDockAmbientColor(rgbTuple) {
    const dock = document.getElementById("bottom-player-dock");
    if (dock) {
      dock.style.setProperty("--dock-ambient-rgb", rgbTuple);
    }
  },

  closeMiniPlayer() {
    const audio = document.getElementById("html5-audio");
    if (audio) audio.pause();
    this.setPlayIcon(false);
    this.toggleDockLyrics(false);
    this.toggleDockEq(false);
    const dock = document.getElementById("bottom-player-dock");
    if (dock) {
      dock.classList.add("hidden");
      dock.classList.remove("is-playing");
      dock.dataset.spectrumState = "idle";
    }
  },
};
