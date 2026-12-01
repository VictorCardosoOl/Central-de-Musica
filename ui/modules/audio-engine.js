/* Central Studio — Motor WebAudio, Equalizador 3 Bandas (Biquad), Espectro RTA 60fps, Ambient Halo e Letras .LRC */

(function () {
  "use strict";

  window.StudioAudioMixin = {
    _fftPeaks: new Float32Array(16),
    eqLowNode: null,
    eqMidNode: null,
    eqAirNode: null,
    eqGains: { low: 0, mid: 0, air: 0 },
    _activeLyricIdx: -1,

    setupAudioEngine() {
      const audio = document.getElementById("html5-audio");
      audio.volume = 0.88;
      this.renderIdleMiniSpectrum();
      const artImg = document.getElementById("dock-art-img");
      if (artImg) {
        artImg.addEventListener("error", () => {
          artImg.classList.add("hidden");
        });
      }

      audio.addEventListener("timeupdate", () => {
        const dur = audio.duration || 0;
        const cur = audio.currentTime || 0;
        if (dur > 0) {
          const val = Math.round((cur / dur) * 1000);
          document.getElementById("dock-seek").value = val;
          document.getElementById("dock-time-lbl").textContent = `${this.fmtSec(cur)} / ${this.fmtSec(dur)}`;
          this.updateWaveformProgress(val / 10);
        }
        this.updateSyncedLyrics(cur * 1000);
      });

      audio.addEventListener("play", () => this.startSpectrumLoop());
      audio.addEventListener("pause", () => this.stopSpectrumLoop());
      audio.addEventListener("ended", () => {
        this.setPlayIcon(false);
        this.stopSpectrumLoop();
      });

      document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
          if (this.spectrumRafId !== null) {
            cancelAnimationFrame(this.spectrumRafId);
            this.spectrumRafId = null;
          }
        } else if (audio && !audio.paused && !audio.ended) {
          this.startSpectrumLoop();
        }
      });
    },

    prepareMiniSpectrumCanvas() {
      const miniCanvas = document.getElementById("dock-mini-spectrum");
      if (!miniCanvas) return null;
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const cssW = 76;
      const cssH = 26;
      if (miniCanvas.width !== Math.round(cssW * dpr) || miniCanvas.height !== Math.round(cssH * dpr)) {
        miniCanvas.width = Math.round(cssW * dpr);
        miniCanvas.height = Math.round(cssH * dpr);
      }
      const ctx = miniCanvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { ctx, w: cssW, h: cssH };
    },

    drawStudioRtaGrid(ctx, w, h) {
      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = "rgba(167, 243, 208, 0.09)";
      ctx.lineWidth = 0.75;
      for (const ratio of [0.24, 0.52, 0.80]) {
        const y = Math.round(h * ratio) + 0.5;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
        ctx.stroke();
      }
    },

    renderIdleMiniSpectrum() {
      const surface = this.prepareMiniSpectrumCanvas();
      if (!surface) return;
      const { ctx, w, h } = surface;
      this.drawStudioRtaGrid(ctx, w, h);

      const bands = 16;
      const slotW = w / bands;
      const barW = Math.max(2.2, slotW - 1.8);
      const idleContour = [0.22, 0.28, 0.34, 0.26, 0.38, 0.44, 0.32, 0.24, 0.30, 0.42, 0.35, 0.27, 0.31, 0.25, 0.20, 0.16];

      for (let i = 0; i < bands; i++) {
        const x = i * slotW + 0.9;
        const barH = Math.max(2.5, idleContour[i] * (h - 6));
        const y = h - barH - 1;
        ctx.fillStyle = "rgba(52, 211, 153, 0.26)";
        ctx.beginPath();
        if (ctx.roundRect) {
          ctx.roundRect(x, y, barW, barH, 1.5);
        } else {
          ctx.rect(x, y, barW, barH);
        }
        ctx.fill();

        ctx.fillStyle = "rgba(167, 243, 208, 0.42)";
        ctx.fillRect(x, Math.max(1, y - 2), barW, 1.2);
      }
    },

    ensureAudioGraph() {
      if (this.audioCtx) return;
      const AudioContextCls = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextCls) return;

      this.audioCtx = new AudioContextCls();
      const audioEl = document.getElementById("html5-audio");
      const source = this.audioCtx.createMediaElementSource(audioEl);

      // 3-Band Parametric Studio Equalizer (Low 80Hz / Mid 1.2kHz / Air 10kHz)
      this.eqLowNode = this.audioCtx.createBiquadFilter();
      this.eqLowNode.type = "lowshelf";
      this.eqLowNode.frequency.value = 80;
      this.eqLowNode.gain.value = this.eqGains.low;

      this.eqMidNode = this.audioCtx.createBiquadFilter();
      this.eqMidNode.type = "peaking";
      this.eqMidNode.frequency.value = 1200;
      this.eqMidNode.Q.value = 1.1;
      this.eqMidNode.gain.value = this.eqGains.mid;

      this.eqAirNode = this.audioCtx.createBiquadFilter();
      this.eqAirNode.type = "highshelf";
      this.eqAirNode.frequency.value = 10000;
      this.eqAirNode.gain.value = this.eqGains.air;

      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.78;
      this.analyser.minDecibels = -88;
      this.analyser.maxDecibels = -12;

      source.connect(this.eqLowNode);
      this.eqLowNode.connect(this.eqMidNode);
      this.eqMidNode.connect(this.eqAirNode);
      this.eqAirNode.connect(this.analyser);
      this.analyser.connect(this.audioCtx.destination);
    },

    toggleDockLyrics(forceState) {
      const lrcPop = document.getElementById("dock-lyrics-popover");
      const eqPop = document.getElementById("dock-eq-popover");
      if (!lrcPop) return;
      const nextOpen = typeof forceState === "boolean" ? forceState : lrcPop.classList.contains("hidden");
      if (nextOpen && eqPop) eqPop.classList.add("hidden");
      lrcPop.classList.toggle("hidden", !nextOpen);
      if (nextOpen) {
        this.renderLyricsStage();
      }
    },

    toggleDockEq(forceState) {
      const eqPop = document.getElementById("dock-eq-popover");
      const lrcPop = document.getElementById("dock-lyrics-popover");
      if (!eqPop) return;
      const nextOpen = typeof forceState === "boolean" ? forceState : eqPop.classList.contains("hidden");
      if (nextOpen && lrcPop) lrcPop.classList.add("hidden");
      eqPop.classList.toggle("hidden", !nextOpen);
    },

    setEqBand(band, dbValue, keepPresetActive = false) {
      const clamped = Math.max(-12, Math.min(12, Number(dbValue) || 0));
      this.eqGains[band] = clamped;

      const slider = document.getElementById(`eq-${band}-slider`);
      if (slider && parseFloat(slider.value) !== clamped) {
        slider.value = String(clamped);
      }
      const label = document.getElementById(`eq-${band}-val`);
      if (label) {
        const sign = clamped > 0 ? "+" : "";
        label.textContent = `${sign}${clamped.toFixed(1)} dB`;
      }

      if (band === "low" && this.eqLowNode) this.eqLowNode.gain.value = clamped;
      if (band === "mid" && this.eqMidNode) this.eqMidNode.gain.value = clamped;
      if (band === "air" && this.eqAirNode) this.eqAirNode.gain.value = clamped;

      if (!keepPresetActive) {
        document.querySelectorAll(".eq-preset-pill").forEach((b) => b.classList.remove("active"));
      }

      const eqBadge = document.getElementById("dock-eq-badge");
      if (eqBadge) {
        const isFlat = this.eqGains.low === 0 && this.eqGains.mid === 0 && this.eqGains.air === 0;
        eqBadge.textContent = isFlat ? "EQ" : "DSP";
      }
    },

    applyEqPreset(presetKey) {
      const presets = {
        flat: { low: 0.0, mid: 0.0, air: 0.0 },
        vinyl: { low: 3.5, mid: 1.0, air: -1.5 },
        vocal: { low: -1.0, mid: 4.0, air: 2.0 },
        air: { low: 2.5, mid: -1.0, air: 4.5 },
      };
      const cfg = presets[presetKey] || presets.flat;
      this.setEqBand("low", cfg.low, true);
      this.setEqBand("mid", cfg.mid, true);
      this.setEqBand("air", cfg.air, true);

      document.querySelectorAll(".eq-preset-pill").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.preset === presetKey);
      });
    },

    extractAmbientColorFromCover(coverUrl) {
      if (!coverUrl) {
        this.applyDockAmbientColor("52, 211, 153");
        return;
      }
      const img = new Image();
      img.crossOrigin = "Anonymous";
      img.addEventListener("load", () => {
        try {
          const cvs = document.createElement("canvas");
          cvs.width = 16;
          cvs.height = 16;
          const ctx = cvs.getContext("2d");
          ctx.drawImage(img, 0, 0, 16, 16);
          const pixels = ctx.getImageData(0, 0, 16, 16).data;
          let rSum = 0;
          let gSum = 0;
          let bSum = 0;
          let weightSum = 0;

          for (let i = 0; i < pixels.length; i += 4) {
            const r = pixels[i];
            const g = pixels[i + 1];
            const b = pixels[i + 2];
            const a = pixels[i + 3];
            if (a < 128) continue;
            const max = Math.max(r, g, b);
            const min = Math.min(r, g, b);
            const sat = max === 0 ? 0 : (max - min) / max;
            const lum = (r + g + b) / 3;
            const w = (sat + 0.15) * (lum > 24 && lum < 240 ? 1.4 : 0.35);
            rSum += r * w;
            gSum += g * w;
            bSum += b * w;
            weightSum += w;
          }

          if (weightSum > 0) {
            let r = Math.round(rSum / weightSum);
            let g = Math.round(gSum / weightSum);
            let b = Math.round(bSum / weightSum);
            const maxChannel = Math.max(r, g, b, 1);
            if (maxChannel < 150) {
              const boost = 175 / maxChannel;
              r = Math.min(255, Math.round(r * boost));
              g = Math.min(255, Math.round(g * boost));
              b = Math.min(255, Math.round(b * boost));
            }
            this.applyDockAmbientColor(`${r}, ${g}, ${b}`);
          } else {
            this.applyDockAmbientColor("52, 211, 153");
          }
        } catch (_err) {
          this.applyDockAmbientColor("52, 211, 153");
        }
      });
      img.addEventListener("error", () => this.applyDockAmbientColor("52, 211, 153"));
      img.src = coverUrl;
    },

    applyDockAmbientColor(rgbTupleStr) {
      ["bottom-player-dock", "dock-lyrics-popover", "dock-eq-popover"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.style.setProperty("--dock-ambient-rgb", rgbTupleStr);
      });
    },

    startSpectrumLoop() {
      if (!this.analyser || this.spectrumRafId !== null) return;
      const data = new Uint8Array(this.analyser.frequencyBinCount);
      const waveBars = document.querySelectorAll(".dock-waveform-bars span");
      const bands = 16;
      const bandRanges = [
        [0, 1], [1, 2], [2, 3], [3, 5],
        [5, 7], [7, 10], [10, 13], [13, 17],
        [17, 22], [22, 28], [28, 35], [35, 44],
        [44, 55], [55, 68], [68, 84], [84, 108],
      ];

      const draw = () => {
        const audio = document.getElementById("html5-audio");
        if (!audio || audio.paused || audio.ended) {
          this.spectrumRafId = null;
          this.renderIdleMiniSpectrum();
          return;
        }
        if (document.hidden) {
          this.spectrumRafId = null;
          return;
        }
        this.spectrumRafId = requestAnimationFrame(draw);
        this.analyser.getByteFrequencyData(data);

        const surface = this.prepareMiniSpectrumCanvas();
        if (surface) {
          const { ctx, w, h } = surface;
          this.drawStudioRtaGrid(ctx, w, h);

          const grad = ctx.createLinearGradient(0, 1, 0, h - 1);
          grad.addColorStop(0, "#A7F3D0");
          grad.addColorStop(0.48, "#34D399");
          grad.addColorStop(1, "#0D9668");

          const slotW = w / bands;
          const barW = Math.max(2.2, slotW - 1.8);
          const topPoints = [];

          for (let i = 0; i < bands; i++) {
            const [startBin, endBin] = bandRanges[i];
            let sum = 0;
            let count = 0;
            for (let b = startBin; b < endBin && b < data.length; b++) {
              sum += data[b];
              count++;
            }
            const avg = count > 0 ? sum / count / 255.0 : 0;
            const boosted = Math.min(1, avg * (1 + i * 0.025));

            if (boosted >= this._fftPeaks[i]) {
              this._fftPeaks[i] = boosted;
            } else {
              this._fftPeaks[i] = Math.max(0.08, this._fftPeaks[i] - 0.016);
            }

            const barH = Math.max(2.5, boosted * (h - 4));
            const x = i * slotW + 0.9;
            const y = h - barH - 1;
            topPoints.push({ x: x + barW * 0.5, y });

            ctx.fillStyle = grad;
            ctx.beginPath();
            if (ctx.roundRect) {
              ctx.roundRect(x, y, barW, barH, 1.5);
            } else {
              ctx.rect(x, y, barW, barH);
            }
            ctx.fill();

            const peakH = Math.max(2.5, this._fftPeaks[i] * (h - 4));
            const peakY = Math.max(1, h - peakH - 2.4);
            ctx.fillStyle = "#ECFDF5";
            ctx.fillRect(x, peakY, barW, 1.3);
          }

          if (topPoints.length > 1) {
            ctx.strokeStyle = "rgba(167, 243, 208, 0.55)";
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(topPoints[0].x, topPoints[0].y);
            for (let i = 1; i < topPoints.length; i++) {
              ctx.lineTo(topPoints[i].x, topPoints[i].y);
            }
            ctx.stroke();
          }
        }

        if (waveBars.length) {
          const binCount = data.length;
          waveBars.forEach((bar, idx) => {
            const binIdx = Math.min(binCount - 1, Math.floor((idx / waveBars.length) * (binCount * 0.65)));
            const energy = data[binIdx] / 255.0;
            const liveScale = (0.86 + energy * 0.44).toFixed(3);
            bar.style.setProperty("--live-scale", liveScale);
          });
        }
      };
      this.spectrumRafId = requestAnimationFrame(draw);
    },

    stopSpectrumLoop() {
      if (this.spectrumRafId !== null) {
        cancelAnimationFrame(this.spectrumRafId);
        this.spectrumRafId = null;
      }
      this.renderIdleMiniSpectrum();
      const waveBars = document.querySelectorAll(".dock-waveform-bars span");
      waveBars.forEach((bar) => bar.style.removeProperty("--live-scale"));
    },

    async playTrack(filePath, title, artist) {
      const res = await this.api("prepare_stream", filePath);
      if (!res || !res.ok) {
        this.showToast((res && res.error) || "Não foi possível abrir o stream.", "error");
        return;
      }

      this.ensureAudioGraph();
      if (this.audioCtx && this.audioCtx.state === "suspended") {
        await this.audioCtx.resume();
      }

      const audio = document.getElementById("html5-audio");
      audio.src = res.stream_url;
      this.currentPlayingPath = filePath;
      await audio.play();
      this.setPlayIcon(true);

      const label = artist ? `${artist} — ${title}` : title;
      document.getElementById("dock-track-title").textContent = label;
      const popTitle = document.getElementById("lyrics-popover-track");
      if (popTitle) popTitle.textContent = label;

      const libTrack = (this.libraryCache || []).find((t) => t.file_path === filePath);
      const coverSrc = res.cover_url || (libTrack ? (libTrack.cover_url || libTrack.cover_data_url || "") : "");
      const artImg = document.getElementById("dock-art-img");
      if (artImg) {
        if (coverSrc) {
          artImg.src = coverSrc;
          artImg.classList.remove("hidden");
        } else {
          artImg.removeAttribute("src");
          artImg.classList.add("hidden");
        }
      }
      this.extractAmbientColorFromCover(coverSrc);

      this.syncedLyrics = res.synced_lyrics || [];
      this.plainLyrics = res.plain_lyrics || [];
      this._activeLyricIdx = -1;
      this.renderLyricsStage();
    },

    getPlayableQueue() {
      if (Array.isArray(this.libraryCache) && this.libraryCache.length > 0) {
        return this.libraryCache.filter((t) => t && t.file_path);
      }
      if (typeof this.getCompletedPool === "function" && this.state) {
        return this.getCompletedPool(this.state).filter((t) => t && t.file_path);
      }
      return [];
    },

    async playAdjacentTrack(delta) {
      const queue = this.getPlayableQueue();
      if (!queue.length) {
        this.showToast("Nenhuma faixa disponível na Biblioteca para alternar.", "info");
        return;
      }
      const audio = document.getElementById("html5-audio");
      if (delta < 0 && audio && audio.src && audio.currentTime > 3) {
        audio.currentTime = 0;
        return;
      }
      let idx = this.currentPlayingPath
        ? queue.findIndex((t) => t.file_path === this.currentPlayingPath)
        : -1;
      if (idx === -1) {
        idx = delta > 0 ? 0 : queue.length - 1;
      } else {
        idx = (idx + delta + queue.length) % queue.length;
      }
      const target = queue[idx];
      if (target) {
        await this.playTrack(target.file_path, target.title, target.artist);
      }
    },

    async toggleAudioPlay() {
      const audio = document.getElementById("html5-audio");
      if (!audio.src) {
        if (this.libraryCache && this.libraryCache.length > 0) {
          const first = this.libraryCache[0];
          await this.playTrack(first.file_path, first.title, first.artist);
          return;
        }
        this.switchView("library");
        return;
      }
      if (audio.paused) {
        if (this.audioCtx && this.audioCtx.state === "suspended") await this.audioCtx.resume();
        await audio.play();
        this.setPlayIcon(true);
      } else {
        audio.pause();
        this.setPlayIcon(false);
      }
    },

    setPlayIcon(playing) {
      const svg = document.getElementById("dock-play-svg");
      svg.innerHTML = playing
        ? `<rect x="6" y="4" width="4" height="16" fill="currentColor"/><rect x="14" y="4" width="4" height="16" fill="currentColor"/>`
        : `<polygon points="5 3 19 12 5 21 5 3" fill="currentColor"/>`;
      const dock = document.querySelector(".bottom-dock");
      if (dock) {
        dock.classList.toggle("is-playing", Boolean(playing));
      }
    },

    seekAudio(val) {
      const audio = document.getElementById("html5-audio");
      const pct = Math.max(0, Math.min(100, parseFloat(val) / 10.0));
      this.updateWaveformProgress(pct);
      if (audio.duration > 0) audio.currentTime = (parseFloat(val) / 1000.0) * audio.duration;
    },

    async seekLyricLine(timeMs) {
      const audio = document.getElementById("html5-audio");
      if (!audio) return;
      if (!audio.src && this.libraryCache && this.libraryCache.length > 0) {
        const first = this.libraryCache[0];
        await this.playTrack(first.file_path, first.title, first.artist);
      }
      const targetSec = Math.max(0, (Number(timeMs) || 0) / 1000);
      if (audio.duration > 0) {
        audio.currentTime = Math.min(audio.duration, targetSec);
        const pct = (audio.currentTime / audio.duration) * 100;
        this.updateWaveformProgress(pct);
        document.getElementById("dock-seek").value = Math.round(pct * 10);
      }
      this.updateSyncedLyrics(targetSec * 1000);
    },

    updateWaveformProgress(pct) {
      const bars = document.querySelectorAll(".dock-waveform-bars span");
      if (!bars.length) return;
      const activeCount = Math.round((pct / 100) * bars.length);
      bars.forEach((bar, i) => {
        bar.classList.toggle("is-played", i < activeCount);
        bar.classList.toggle("is-playhead", activeCount > 0 && i === activeCount - 1);
      });
    },

    setVolume(val) {
      document.getElementById("html5-audio").volume = parseFloat(val) / 100.0;
    },

    renderLyricsStage() {
      if (this.syncedLyrics.length > 0) {
        document.getElementById("dock-lyric-line").textContent = this.syncedLyrics[0].text;
      } else if (this.plainLyrics.length > 0) {
        document.getElementById("dock-lyric-line").textContent = this.plainLyrics[0];
      } else {
        document.getElementById("dock-lyric-line").textContent = "Reproduzindo áudio de alta fidelidade";
      }

      const scrollBox = document.getElementById("dock-lyrics-scroll");
      if (!scrollBox) return;

      if (this.syncedLyrics.length > 0) {
        scrollBox.innerHTML = this.syncedLyrics
          .map((line, idx) => {
            const sec = Math.floor((line.time_ms || 0) / 1000);
            const isAct = idx === Math.max(0, this._activeLyricIdx);
            return `<button type="button" class="lyric-stage-line${isAct ? " is-active" : ""}" data-action="seek-lyric-line" data-time-ms="${line.time_ms || 0}" data-lrc-idx="${idx}">
            <span class="lyric-time-chip">${this.fmtSec(sec)}</span>
            <span>${this.esc(line.text)}</span>
          </button>`;
          })
          .join("");
      } else if (this.plainLyrics.length > 0) {
        scrollBox.innerHTML = this.plainLyrics
          .map(
            (txt, idx) =>
              `<div class="lyric-stage-line${idx === 0 ? " is-active" : ""}"><span>${this.esc(txt)}</span></div>`
          )
          .join("");
      } else {
        scrollBox.innerHTML = `<p class="dock-lyrics-empty">Toque em qualquer faixa da Biblioteca para carregar a letra sincronizada (.LRC / SYLT).</p>`;
      }
    },

    updateSyncedLyrics(posMs) {
      if (!this.syncedLyrics.length) return;
      let activeIdx = 0;
      for (let i = 0; i < this.syncedLyrics.length; i++) {
        if (posMs >= this.syncedLyrics[i].time_ms) activeIdx = i;
        else break;
      }
      if (activeIdx >= 0 && activeIdx !== this._activeLyricIdx) {
        this._activeLyricIdx = activeIdx;
        const lineTxt = this.syncedLyrics[activeIdx].text;
        document.getElementById("dock-lyric-line").textContent = lineTxt;

        const scrollBox = document.getElementById("dock-lyrics-scroll");
        if (scrollBox) {
          scrollBox.querySelectorAll(".lyric-stage-line").forEach((el, idx) => {
            const isMatch = idx === activeIdx;
            el.classList.toggle("is-active", isMatch);
            if (isMatch && !document.getElementById("dock-lyrics-popover")?.classList.contains("hidden")) {
              el.scrollIntoView({ block: "nearest", behavior: "smooth" });
            }
          });
        }
      }
    },
  };
})();
