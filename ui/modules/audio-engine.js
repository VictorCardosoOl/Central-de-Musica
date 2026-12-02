/* Central Studio — Motor WebAudio, FFT Spectrum Analyzer, 3-Band Biquad EQ & Palco .LRC */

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
  _syntheticPhase: 0,

  fmtSec(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  },

  setupAudioEngine() {
    const audio = document.getElementById("html5-audio");
    if (!audio) return;

    audio.volume = 0.88;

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
      this.startSpectrumLoop();
    });

    audio.addEventListener("pause", () => {
      this.setPlayIcon(false);
    });

    audio.addEventListener("ended", () => {
      this.setPlayIcon(false);
      this.playAdjacentTrack(1);
    });

    this.drawIdleSpectrum();
  },

  ensureAudioGraph() {
    const audio = document.getElementById("html5-audio");
    if (!audio) return;
    if (!this.audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      this.audioCtx = new Ctx();
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 128;
      this.analyser.smoothingTimeConstant = 0.78;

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
    const res = await this.api("prepare_playback", filePath);
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Não foi possível reproduzir esta faixa.", "error");
      return;
    }

    const displayTitle = res.title || title || "Faixa em reprodução";
    const displayArtist = res.artist || artist || "Central Studio";
    document.getElementById("dock-track-title").textContent = `${displayArtist} — ${displayTitle}`;
    const popTrack = document.getElementById("lyrics-popover-track");
    if (popTrack) popTrack.textContent = `${displayArtist} — ${displayTitle}`;

    this.syncedLyrics = Array.isArray(res.synced_lyrics) ? res.synced_lyrics : [];
    this.plainLyrics = Array.isArray(res.plain_lyrics) ? res.plain_lyrics : [];
    this.renderLyricsStage();

    const lrcBtn = document.getElementById("dock-lyrics-btn");
    if (lrcBtn) {
      lrcBtn.classList.toggle("is-ready", this.syncedLyrics.length > 0 || this.plainLyrics.length > 0);
    }

    const artImg = document.getElementById("dock-art-img");
    if (artImg) {
      if (res.cover_url) {
        artImg.src = res.cover_url;
        artImg.classList.remove("hidden");
        this.extractAmbientColorFromCover(res.cover_url);
      } else {
        artImg.classList.add("hidden");
        this.applyDockAmbientColor("9, 9, 11");
      }
    }

    const audio = document.getElementById("html5-audio");
    if (audio && res.url) {
      this.ensureAudioGraph();
      audio.src = res.url;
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
      const firstTrack = (this.libraryCache || [])[0];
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
    if (!audio) return;
    audio.volume = Math.max(0, Math.min(1, Number(val) / 100));
  },

  setPlayIcon(isPlaying) {
    const svg = document.getElementById("dock-play-svg");
    const badge = document.getElementById("dock-art-badge");
    if (svg) {
      svg.innerHTML = isPlaying
        ? `<rect x="6" y="4" width="4" height="16" fill="currentColor"/><rect x="14" y="4" width="4" height="16" fill="currentColor"/>`
        : `<polygon points="5 3 19 12 5 21 5 3" fill="currentColor"/>`;
    }
    if (badge) {
      badge.classList.toggle("is-spinning", !!isPlaying);
    }
  },

  updateWaveformProgress(ratio) {
    const wrap = document.getElementById("dock-waveform-bars");
    if (!wrap) return;
    const spans = wrap.querySelectorAll("span");
    const activeCount = Math.round(spans.length * Math.max(0, Math.min(1, ratio)));
    spans.forEach((sp, i) => {
      sp.classList.toggle("is-played", i < activeCount);
    });
  },

  drawIdleSpectrum() {
    const canvas = document.getElementById("dock-mini-spectrum");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const barCount = 16;
    const step = w / barCount;
    const barW = Math.max(2, step - 2);
    for (let i = 0; i < barCount; i++) {
      const idleH = 4 + Math.round(Math.sin(i * 0.65) * 2 + 2);
      const x = i * step + 1;
      const y = h - idleH - 2;
      ctx.fillStyle = "rgba(250, 250, 250, 0.35)";
      ctx.fillRect(x, y, barW, idleH);
    }
  },

  startSpectrumLoop() {
    this.stopSpectrumLoop();
    const canvas = document.getElementById("dock-mini-spectrum");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const freqData = new Uint8Array(this.analyser ? this.analyser.frequencyBinCount : 64);

    const renderFrame = () => {
      const audio = document.getElementById("html5-audio");
      const isPlaying = !!(audio && !audio.paused && !audio.ended);
      if (this.analyser && isPlaying) {
        this.analyser.getByteFrequencyData(freqData);
      }

      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      const barCount = 18;
      const step = w / barCount;
      const barW = Math.max(2.5, step - 1.8);
      this._syntheticPhase += 0.14;

      const grad = ctx.createLinearGradient(0, h, 0, 0);
      grad.addColorStop(0, "#A1A1AA");
      grad.addColorStop(0.65, "#E4E4E7");
      grad.addColorStop(1, "#FFFFFF");

      for (let i = 0; i < barCount; i++) {
        let val = freqData[i] || 0;
        if (isPlaying && val < 8) {
          val = 65 + Math.sin(this._syntheticPhase + i * 0.55) * 48 + Math.cos(this._syntheticPhase * 1.4 - i) * 28;
        }
        const norm = Math.max(0.12, Math.min(1, val / 255));
        const barH = Math.max(3, Math.round(norm * (h - 4)));
        const x = i * step + 1;
        const y = h - barH - 1;
        ctx.fillStyle = grad;
        ctx.fillRect(x, y, barW, barH);
      }

      if (isPlaying) {
        this.spectrumRafId = requestAnimationFrame(renderFrame);
      } else {
        this.drawIdleSpectrum();
      }
    };

    this.spectrumRafId = requestAnimationFrame(renderFrame);
  },

  stopSpectrumLoop() {
    if (this.spectrumRafId) {
      cancelAnimationFrame(this.spectrumRafId);
      this.spectrumRafId = null;
    }
    this.drawIdleSpectrum();
  },

  toggleDockLyrics(forceState = null) {
    const pop = document.getElementById("dock-lyrics-popover");
    if (!pop) return;
    this.dockLyricsOpen = forceState !== null ? Boolean(forceState) : pop.classList.contains("hidden");
    if (this.dockLyricsOpen) {
      this.toggleDockEq(false);
    }
    pop.classList.toggle("hidden", !this.dockLyricsOpen);
  },

  toggleDockEq(forceState = null) {
    const pop = document.getElementById("dock-eq-popover");
    if (!pop) return;
    this.dockEqOpen = forceState !== null ? Boolean(forceState) : pop.classList.contains("hidden");
    if (this.dockEqOpen) {
      this.toggleDockLyrics(false);
    }
    pop.classList.toggle("hidden", !this.dockEqOpen);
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

    if (ticker) ticker.textContent = "Monitoramento acústico ativo • Clique em .LRC para ver letras";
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
    img.onload = () => {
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
        this.applyDockAmbientColor("9, 9, 11");
      }
    };
    img.src = coverUrl;
  },

  applyDockAmbientColor(rgbTuple) {
    const dock = document.getElementById("bottom-player-dock");
    if (dock) {
      dock.style.setProperty("--dock-ambient-rgb", rgbTuple);
    }
  },
};
