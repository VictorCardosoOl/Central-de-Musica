/* Central Studio — Gerenciador & Inspetor de Tags ID3v2.4 Avançadas no Painel Lateral */

const ID3_SIDEBAR_SPECS = [
  { id: "TIT2", field: "title", label: "Título", group: "core", placeholder: "Título da faixa" },
  { id: "TPE1", field: "artist", label: "Artista", group: "core", placeholder: "Artista principal" },
  { id: "TPE2", field: "album_artist", label: "Artista do Álbum", group: "core", placeholder: "Artista do álbum" },
  { id: "TALB", field: "album", label: "Álbum", group: "core", placeholder: "Nome do álbum" },
  { id: "TCON", field: "genre", label: "Gênero", group: "core", placeholder: "Ex: MPB, Rock Nacional" },
  { id: "TDRC", field: "year", label: "Ano", group: "core", placeholder: "YYYY" },
  { id: "TCOM", field: "composer", label: "Compositor", group: "core", placeholder: "Nome do compositor" },
  { id: "TSRC", field: "isrc", label: "ISRC", group: "technical", placeholder: "Ex: BREMI8600001" },
  { id: "TBPM", field: "bpm", label: "BPM", group: "technical", placeholder: "Ex: 126" },
  { id: "TKEY", field: "key", label: "Tonalidade", group: "technical", placeholder: "Ex: Em (9A)" },
  { id: "TRCK", field: "track_number", label: "Faixa", group: "technical", placeholder: "Ex: 06/12" },
  { id: "TPOS", field: "disc_number", label: "Disco", group: "technical", placeholder: "Ex: 1/1" },
  { id: "TDOR", field: "orig_year", label: "Ano Original", group: "technical", placeholder: "YYYY" },
  { id: "TPUB", field: "publisher", label: "Selo / Gravadora", group: "technical", placeholder: "Ex: EMI-Odeon" },
  { id: "TCOP", field: "copyright", label: "Copyright", group: "technical", placeholder: "Ex: ℗ 1986 EMI" },
  { id: "TENC", field: "encoder", label: "Codificador", group: "technical", placeholder: "Ex: LAME 3.100" },
  { id: "COMM", field: "comment", label: "Nota Arquivística", group: "technical", placeholder: "Observações do master" },
];

function validateId3FrameClient(frameId, rawValue) {
  const id = String(frameId || "").trim().toUpperCase();
  const value = String(rawValue || "").trim();

  if (!value) {
    if (id === "TIT2" || id === "TPE1") {
      return { ok: false, normalized: "", error: `${id}: campo obrigatório.` };
    }
    return { ok: true, normalized: "" };
  }

  switch (id) {
    case "TSRC": {
      const compact = value.replace(/[-\s]/g, "").toUpperCase();
      if (!/^[A-Z]{2}[A-Z0-9]{3}\d{7}$/.test(compact)) {
        return {
          ok: false,
          normalized: compact,
          error: "ISRC inválido (12 caracteres, ex: BREMI8600001).",
        };
      }
      return { ok: true, normalized: compact };
    }
    case "TBPM": {
      const num = Number(value);
      if (!Number.isFinite(num) || num < 20 || num > 320) {
        return {
          ok: false,
          normalized: value,
          error: "BPM deve ficar entre 20 e 320.",
        };
      }
      return { ok: true, normalized: String(Math.round(num)) };
    }
    case "TDRC":
    case "TDOR": {
      if (!/^\d{4}(-\d{2}(-\d{2})?)?$/.test(value)) {
        return {
          ok: false,
          normalized: value,
          error: "Use ano YYYY ou data YYYY-MM-DD.",
        };
      }
      return { ok: true, normalized: value };
    }
    case "TRCK":
    case "TPOS": {
      if (!/^\d{1,3}(\/\d{1,3})?$/.test(value)) {
        return {
          ok: false,
          normalized: value,
          error: "Use N ou N/Total (ex: 06/12).",
        };
      }
      return { ok: true, normalized: value };
    }
    default:
      return { ok: true, normalized: value };
  }
}

window.StudioId3SidebarMixin = {
  id3SelectedPath: null,
  id3ActiveTab: "technical",
  id3Draft: null,
  id3Errors: {},
  id3Dirty: false,
  id3Collapsed: false,
  id3Saving: false,

  initId3Sidebar() {
    const select = document.getElementById("id3-track-select");
    if (select) {
      select.addEventListener("change", (e) => {
        this.syncId3SidebarToTrack(e.target.value, true);
      });
    }

    const body = document.getElementById("sidebar-id3-body");
    if (body) {
      body.addEventListener("input", (e) => {
        const target = e.target;
        if (!target || !target.dataset) return;
        if (target.dataset.id3Frame) {
          this.onId3FieldInput(target.dataset.id3Frame, target.dataset.id3Field, target.value);
        } else if (target.dataset.txxxIdx !== undefined) {
          this.onId3TxxxInput(parseInt(target.dataset.txxxIdx, 10), target.dataset.txxxPart, target.value);
        }
      });

      body.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && (e.target.id === "id3-new-txxx-desc" || e.target.id === "id3-new-txxx-val")) {
          e.preventDefault();
          this.addId3TxxxFrame();
        }
      });
    }
  },

  refreshId3SidebarTrackOptions() {
    const select = document.getElementById("id3-track-select");
    const tracks = Array.isArray(this.libraryCache) ? this.libraryCache : [];
    if (!select) return;

    if (!tracks.length) {
      select.innerHTML = `<option value="">Nenhuma faixa na biblioteca</option>`;
      this.id3SelectedPath = null;
      this.id3Draft = null;
      this.renderId3Sidebar();
      return;
    }

    const existingStillPresent = tracks.some((t) => t.file_path === this.id3SelectedPath);
    if (!this.id3SelectedPath || !existingStillPresent) {
      this.id3SelectedPath =
        (this.currentPlayingPath && tracks.some((t) => t.file_path === this.currentPlayingPath)
          ? this.currentPlayingPath
          : tracks[0].file_path);
    }

    select.innerHTML = tracks
      .map((t) => {
        const selected = t.file_path === this.id3SelectedPath ? "selected" : "";
        return `<option value="${this.esc(t.file_path)}" ${selected}>${this.esc(t.artist)} — ${this.esc(t.title)}</option>`;
      })
      .join("");

    if (!this.id3Dirty || !this.id3Draft) {
      this._loadId3DraftFromTrack(this.id3SelectedPath);
    }
    this.renderId3Sidebar();
  },

  syncId3SidebarToTrack(filePath, force = false) {
    if (!filePath) return;
    if (this.id3Dirty && !force && filePath !== this.id3SelectedPath) {
      return;
    }
    this.id3SelectedPath = filePath;
    const select = document.getElementById("id3-track-select");
    if (select && select.value !== filePath) {
      select.value = filePath;
    }
    this._loadId3DraftFromTrack(filePath);
    this.renderId3Sidebar();
  },

  _loadId3DraftFromTrack(filePath) {
    const tracks = Array.isArray(this.libraryCache) ? this.libraryCache : [];
    const track = tracks.find((t) => t.file_path === filePath) || tracks[0] || null;
    if (!track) {
      this.id3Draft = null;
      this.id3Errors = {};
      this.id3Dirty = false;
      return;
    }
    this.id3SelectedPath = track.file_path;
    const draft = {
      file_path: track.file_path,
      format: track.format || "MP3 320 kbps",
      cover_dims: track.cover_dims || "1000×1000",
      has_lrc: Boolean(track.has_lrc),
      custom_txxx: Array.isArray(track.custom_txxx)
        ? track.custom_txxx.map((item) => ({
            desc: String(item.desc || "").trim(),
            value: String(item.value ?? "").trim(),
          }))
        : [],
    };
    ID3_SIDEBAR_SPECS.forEach((spec) => {
      const val = track[spec.field];
      draft[spec.field] = typeof val === "string" ? val : val != null ? String(val) : "";
    });
    this.id3Draft = draft;
    this.id3Errors = {};
    this.id3Dirty = false;
  },

  setId3Tab(tabKey) {
    if (!["core", "technical", "txxx"].includes(tabKey)) return;
    this.id3ActiveTab = tabKey;
    this.renderId3Sidebar();
  },

  toggleId3SidebarCollapse() {
    this.id3Collapsed = !this.id3Collapsed;
    const panel = document.getElementById("sidebar-id3-panel");
    const btn = document.getElementById("id3-collapse-btn");
    if (panel) panel.classList.toggle("is-collapsed", this.id3Collapsed);
    if (btn) btn.setAttribute("aria-expanded", String(!this.id3Collapsed));
  },

  onId3FieldInput(frameId, fieldKey, value) {
    if (!this.id3Draft) return;
    this.id3Draft[fieldKey] = value;
    this.id3Dirty = true;

    const check = validateId3FrameClient(frameId, value);
    if (!check.ok) {
      this.id3Errors[frameId] = check.error;
    } else {
      delete this.id3Errors[frameId];
    }

    const row = document.querySelector(`.id3-frame-row[data-frame-id="${frameId}"]`);
    if (row) {
      row.classList.toggle("has-error", !check.ok);
      const errEl = row.querySelector(".id3-frame-error");
      if (errEl) {
        errEl.textContent = check.ok ? "" : check.error;
        errEl.classList.toggle("hidden", check.ok);
      }
    }
    this._syncId3ActionBar();
  },

  onId3TxxxInput(index, part, value) {
    if (!this.id3Draft || !Array.isArray(this.id3Draft.custom_txxx) || !this.id3Draft.custom_txxx[index]) {
      return;
    }
    this.id3Draft.custom_txxx[index][part] = value;
    this.id3Dirty = true;
    this._syncId3ActionBar();
  },

  addId3TxxxFrame() {
    if (!this.id3Draft) return;
    const descEl = document.getElementById("id3-new-txxx-desc");
    const valEl = document.getElementById("id3-new-txxx-val");
    const errEl = document.getElementById("id3-txxx-form-err");
    const rawDesc = descEl ? descEl.value.trim() : "";
    const rawVal = valEl ? valEl.value.trim() : "";

    if (!rawDesc || !rawVal) {
      if (errEl) {
        errEl.textContent = "Informe a chave TXXX e o valor antes de adicionar.";
        errEl.classList.remove("hidden");
      }
      return;
    }
    if (errEl) {
      errEl.textContent = "";
      errEl.classList.add("hidden");
    }

    const normalizedDesc = rawDesc.toUpperCase().replace(/[^A-Z0-9_ -]/g, "").replace(/\s+/g, "_");
    if (!normalizedDesc) {
      if (errEl) {
        errEl.textContent = "Use letras ou números na chave TXXX.";
        errEl.classList.remove("hidden");
      }
      return;
    }

    const existingIdx = this.id3Draft.custom_txxx.findIndex((f) => f.desc === normalizedDesc);
    if (existingIdx >= 0) {
      this.id3Draft.custom_txxx[existingIdx].value = rawVal;
    } else {
      this.id3Draft.custom_txxx.push({ desc: normalizedDesc, value: rawVal });
    }
    this.id3Dirty = true;
    this.renderId3Sidebar();
  },

  removeId3TxxxFrame(index) {
    if (!this.id3Draft || !Array.isArray(this.id3Draft.custom_txxx)) return;
    this.id3Draft.custom_txxx.splice(index, 1);
    this.id3Dirty = true;
    this.renderId3Sidebar();
  },

  resetId3Sidebar() {
    if (!this.id3SelectedPath) return;
    this._loadId3DraftFromTrack(this.id3SelectedPath);
    this.renderId3Sidebar();
    this.showToast("Alterações não salvas descartadas.", "info");
  },

  async enrichId3Sidebar() {
    if (!this.id3Draft || !this.id3SelectedPath) return;
    const res = await this.api(
      "autocomplete_track_metadata",
      this.id3SelectedPath,
      this.id3Draft.artist || "",
      this.id3Draft.title || ""
    );
    if (!res || !res.ok) {
      this.showToast("Não foi possível consultar provedores ID3v2.4.", "error");
      return;
    }
    if (!this.id3Draft.isrc && res.isrc) this.id3Draft.isrc = res.isrc;
    if (!this.id3Draft.bpm && res.bpm) this.id3Draft.bpm = res.bpm;
    if (!this.id3Draft.composer && res.composer) this.id3Draft.composer = res.composer;
    if (!this.id3Draft.album && res.album) this.id3Draft.album = res.album;
    if (!this.id3Draft.genre && res.genre) this.id3Draft.genre = res.genre;
    if (!this.id3Draft.year && res.year) this.id3Draft.year = res.year;
    if (!this.id3Draft.orig_year && res.orig_year) this.id3Draft.orig_year = res.orig_year;
    if (!this.id3Draft.encoder) this.id3Draft.encoder = "Central Studio EBU R128 · ID3v2.4";
    this.id3Dirty = true;
    this.renderId3Sidebar();
    this.showToast("Campos ID3v2.4 preenchidos. Clique em Salvar ID3 para gravar.", "info");
  },

  async saveId3Sidebar() {
    if (!this.id3Draft || !this.id3SelectedPath || this.id3Saving) return;

    // Validate all frames before saving
    const nextErrors = {};
    const payload = {};
    ID3_SIDEBAR_SPECS.forEach((spec) => {
      const val = this.id3Draft[spec.field] || "";
      const check = validateId3FrameClient(spec.id, val);
      if (!check.ok) {
        nextErrors[spec.id] = check.error;
      } else {
        payload[spec.field] = check.normalized;
      }
    });

    this.id3Errors = nextErrors;
    if (Object.keys(nextErrors).length > 0) {
      // Jump to the tab containing the first error so the user immediately sees it
      const firstErrId = Object.keys(nextErrors)[0];
      const spec = ID3_SIDEBAR_SPECS.find((s) => s.id === firstErrId);
      if (spec) this.id3ActiveTab = spec.group;
      this.renderId3Sidebar();
      this.showToast("Corrija os campos ID3v2.4 destacados antes de salvar.", "warning");
      return;
    }

    payload.custom_txxx = (this.id3Draft.custom_txxx || [])
      .filter((f) => f && String(f.desc || "").trim())
      .map((f) => ({
        desc: String(f.desc).trim().toUpperCase().replace(/\s+/g, "_"),
        value: String(f.value ?? "").trim(),
      }));

    this.id3Saving = true;
    this._syncId3ActionBar();

    const res = await this.api("save_track_metadata", this.id3SelectedPath, payload, false);
    this.id3Saving = false;

    if (!res || !res.ok) {
      this._syncId3ActionBar();
      this.showToast((res && res.error) || "Erro ao gravar tags ID3v2.4.", "error");
      return;
    }

    // Update local libraryCache immediately so every view stays in sync
    if (Array.isArray(this.libraryCache)) {
      const idx = this.libraryCache.findIndex((t) => t.file_path === this.id3SelectedPath);
      if (idx >= 0) {
        Object.assign(this.libraryCache[idx], payload, res.track || {});
      }
    }

    if (this.currentPlayingPath === this.id3SelectedPath) {
      const titleEl = document.getElementById("dock-track-title");
      if (titleEl) {
        titleEl.textContent = `${payload.artist || "Central Studio"} — ${payload.title || "Faixa"}`;
      }
    }

    this._loadId3DraftFromTrack(this.id3SelectedPath);
    this.refreshId3SidebarTrackOptions();
    if (typeof this.renderLibraryList === "function") {
      this.renderLibraryList();
    }
    this.showToast("Tags ID3v2.4 salvas com sucesso no arquivo.", "success");
  },

  _syncId3ActionBar() {
    const saveBtn = document.getElementById("id3-save-btn");
    const enrichBtn = document.getElementById("id3-enrich-btn");
    const resetBtn = document.getElementById("id3-reset-btn");
    const countEl = document.getElementById("id3-frame-count");
    const errorCount = Object.keys(this.id3Errors || {}).length;

    if (saveBtn) {
      saveBtn.disabled = !this.id3Dirty || this.id3Saving || errorCount > 0;
      saveBtn.textContent = this.id3Saving ? "Salvando..." : "Salvar ID3";
    }
    if (enrichBtn) {
      enrichBtn.classList.toggle("hidden", !!this.id3Dirty);
    }
    if (resetBtn) {
      resetBtn.classList.toggle("hidden", !this.id3Dirty);
    }
    if (countEl && this.id3Draft) {
      const stdPopulated = ID3_SIDEBAR_SPECS.filter((s) => String(this.id3Draft[s.field] || "").trim().length > 0).length;
      const txxxCount = (this.id3Draft.custom_txxx || []).length;
      const binCount = (this.id3Draft.cover_dims ? 1 : 0) + (this.id3Draft.has_lrc ? 1 : 0);
      const total = stdPopulated + txxxCount + binCount;
      countEl.textContent = this.id3Dirty ? `${total} · alterado` : `${total} frames`;
    }
  },

  renderId3Sidebar() {
    const listEl = document.getElementById("sidebar-id3-list");
    const panel = document.getElementById("sidebar-id3-panel");
    if (!listEl || !panel) return;

    panel.querySelectorAll(".id3-tab-btn").forEach((btn) => {
      const active = btn.dataset.id3Tab === this.id3ActiveTab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    if (!this.id3Draft) {
      listEl.innerHTML = `<p class="id3-empty-note">Carregue ou selecione uma faixa para inspecionar e editar frames ID3v2.4.</p>`;
      this._syncId3ActionBar();
      return;
    }

    if (this.id3ActiveTab === "txxx") {
      const customFrames = this.id3Draft.custom_txxx || [];
      const rowsHtml = customFrames.length
        ? customFrames
            .map(
              (frame, idx) => `
          <div class="id3-txxx-row">
            <div class="id3-txxx-head">
              <span class="id3-frame-code">TXXX:${this.esc(frame.desc)}</span>
              <button
                type="button"
                class="id3-txxx-del"
                data-action="id3-remove-txxx"
                data-txxx-idx="${idx}"
                aria-label="Remover frame TXXX ${this.esc(frame.desc)}"
                title="Remover frame"
              >×</button>
            </div>
            <input
              type="text"
              class="id3-frame-input"
              value="${this.esc(frame.value)}"
              data-txxx-idx="${idx}"
              data-txxx-part="value"
              aria-label="Valor do frame TXXX ${this.esc(frame.desc)}"
              placeholder="Valor do frame"
            />
          </div>`
            )
            .join("")
        : `<p class="id3-empty-note">Nenhum frame TXXX personalizado nesta faixa.</p>`;

      listEl.innerHTML = `
        <div class="id3-binary-summary">
          <span>APIC · ${this.esc(this.id3Draft.cover_dims || "1000×1000")} 1:1</span>
          <span aria-hidden="true">·</span>
          <span>SYLT · ${this.id3Draft.has_lrc ? ".LRC ativa" : "Ausente"}</span>
        </div>
        <div class="id3-txxx-list">${rowsHtml}</div>
        <div class="id3-txxx-adder">
          <div class="id3-txxx-adder-fields">
            <input
              type="text"
              id="id3-new-txxx-desc"
              class="id3-frame-input"
              placeholder="Chave (ex: CATALOGNUMBER)"
              aria-label="Chave do novo frame TXXX"
            />
            <input
              type="text"
              id="id3-new-txxx-val"
              class="id3-frame-input"
              placeholder="Valor do frame"
              aria-label="Valor do novo frame TXXX"
            />
          </div>
          <p class="id3-frame-error hidden" id="id3-txxx-form-err" role="alert"></p>
          <button type="button" class="btn btn-xs btn-subtle id3-add-txxx-btn" data-action="id3-add-txxx">
            + Adicionar frame TXXX
          </button>
        </div>
      `;
      this._syncId3ActionBar();
      return;
    }

    const specs = ID3_SIDEBAR_SPECS.filter((s) => s.group === this.id3ActiveTab);
    const framesHtml = specs
      .map((spec) => {
        const val = this.id3Draft[spec.field] || "";
        const err = this.id3Errors[spec.id] || "";
        const inputId = `id3-input-${spec.id.toLowerCase()}`;
        return `
        <div class="id3-frame-row ${err ? "has-error" : ""}" data-frame-id="${spec.id}">
          <div class="id3-frame-label-row">
            <label for="${inputId}" class="id3-frame-label">${this.esc(spec.label)}</label>
            <span class="id3-frame-code">${spec.id}</span>
          </div>
          <input
            type="text"
            id="${inputId}"
            class="id3-frame-input"
            value="${this.esc(val)}"
            placeholder="${this.esc(spec.placeholder)}"
            data-id3-frame="${spec.id}"
            data-id3-field="${spec.field}"
            aria-invalid="${err ? "true" : "false"}"
          />
          <p class="id3-frame-error ${err ? "" : "hidden"}" role="alert">${this.esc(err)}</p>
        </div>`;
      })
      .join("");

    const binaryLine =
      this.id3ActiveTab === "technical"
        ? `<div class="id3-binary-summary">
            <span>APIC · ${this.esc(this.id3Draft.cover_dims || "1000×1000")} JPEG</span>
            <span aria-hidden="true">·</span>
            <span>SYLT · ${this.id3Draft.has_lrc ? ".LRC embutida" : "Sem .LRC"}</span>
          </div>`
        : "";

    listEl.innerHTML = `${binaryLine}${framesHtml}`;
    this._syncId3ActionBar();
  },
};
