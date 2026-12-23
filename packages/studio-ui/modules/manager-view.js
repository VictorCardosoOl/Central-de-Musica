/* Central Studio — Curadoria Inteligente, Staging Inbox, Duplicatas & Montador de Álbuns */

window.StudioManagerMixin = {
  async initManagerView() {
    await this.scanStagingInbox(false);
    await this.loadDuplicatesAndVersions(true);
    await this.loadCurationHealth();
    if (!this.libraryCache.length) {
      const tracks = (await this.api("get_library", "", false)) || [];
      this.libraryCache = tracks;
    }
    this.renderBuilderSourceTracks();
    this.renderBuilderSelectedTracks();
  },

  switchManagerTab(subKey, opts = {}) {
    this.activeManagerSub = subKey || "inbox";
    ["inbox", "duplicates", "health", "builder"].forEach((k) => {
      const el = document.getElementById(`mgr-sub-${k}`);
      if (el) el.classList.toggle("hidden", k !== this.activeManagerSub);
    });
    document.querySelectorAll(".manager-subtabs .pill-tab").forEach((btn) => {
      const isAct = btn.dataset.sub === this.activeManagerSub;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    if (!opts.fromHistory) {
      this.pushNavHistory("manager", this.activeManagerSub);
    }
    this.updateBreadcrumb();
    const activePanel = document.getElementById(`mgr-sub-${this.activeManagerSub}`);
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.querySelector(".manager-subtabs"),
        ".pill-tab",
        Boolean(opts.immediate)
      );
      window.StudioMotion.animateSubPanelEnter(activePanel);
      if (activePanel) {
        window.StudioMotion.syncSegmentedGliders(true, activePanel);
      }
    }
    if (this.activeManagerSub === "duplicates") this.loadDuplicatesAndVersions(true);
    if (this.activeManagerSub === "health") this.loadCurationHealth();
    if (this.activeManagerSub === "builder") {
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    }
  },

  async importLegacyDownloads() {
    this.showToast("Importando músicas da pasta antiga...", "info");
    const res = await this.api("import_legacy_downloads");
    if (res && res.ok) {
      await this.pollSnapshot(false);
      await this.scanStagingInbox(false);
    }
  },

  async scanStagingInbox(fetchOnline = true) {
    const box = document.getElementById("staging-list-container");
    if (box && fetchOnline) {
      box.innerHTML = `<p class="muted-sm" style="grid-column:1/-1;text-align:center;padding:32px 0;">Escaneando arquivos novos e consultando metadados oficiais...</p>`;
    }
    const res = await this.api("scan_staging_inbox", fetchOnline);
    this.stagingProposals = (res && res.proposals) || [];
    const badge = document.getElementById("mgr-tab-inbox-count");
    if (badge) {
      badge.textContent = String(this.stagingProposals.length);
      badge.classList.toggle("hidden", this.stagingProposals.length === 0);
    }
    this.renderStagingList();
  },

  renderStagingList() {
    const box = document.getElementById("staging-list-container");
    if (!box) return;
    if (!this.stagingProposals.length) {
      box.innerHTML = `
        <div class="mgr-empty-state">
          <strong>Nenhum arquivo solto pendente</strong>
          <p class="muted-sm">Todos os arquivos em <code>Músicas\\CentralDeMusica</code> já estão organizados nas pastas de artista.</p>
        </div>`;
      return;
    }

    box.innerHTML = this.stagingProposals
      .map((p, idx) => {
        const thumb = p.cover_b64
          ? `<img src="${this.esc(p.cover_b64)}" alt="Capa" />`
          : ICONS.music;
        const fileName = p.file_name || (p.source_path ? p.source_path.split(/[\\/]/).pop() : "faixa.mp3");
        const lrcStatus = p.has_lrc || p.has_lyrics
          ? `<span class="mini-tag ok">Letra .LRC</span>`
          : `<span class="mini-tag warn">Sem letra</span>`;
        const curRel = p.current_rel_dir || p.current_rel_path || ".";
        const dstRel = p.target_rel_path || p.suggested_rel_path || "";
        return `
        <article class="staging-card">
          <div class="staging-card-head">
            <div class="staging-thumb" data-cover-tilt="12">${thumb}</div>
            <div class="staging-head-meta">
              <div class="staging-file-line">
                <strong>${this.esc(fileName)}</strong>
                ${lrcStatus}
              </div>
              <div class="staging-paths">
                <span class="path-old">${this.esc(curRel)}</span>
                <span class="path-arrow">→</span>
                <span class="path-new" id="stg-path-new-${idx}">${this.esc(dstRel)}</span>
              </div>
            </div>
            <div class="staging-actions-row">
              <button type="button" class="btn btn-xs btn-subtle" data-action="stg-autocomplete" data-stg-idx="${idx}">Completar tags</button>
              <button type="button" class="btn btn-xs btn-subtle" data-action="stg-fetch-lyrics" data-stg-idx="${idx}">Buscar letra</button>
              <button type="button" class="btn btn-xs btn-primary" data-action="stg-apply-one" data-stg-idx="${idx}">Organizar</button>
            </div>
          </div>
          <div class="staging-inputs">
            <label class="stg-field">
              <span>Título</span>
              <input type="text" class="compact-input" value="${this.esc(p.title)}" data-stg-idx="${idx}" data-stg-field="title" aria-label="Título" placeholder="Título da música" />
            </label>
            <label class="stg-field">
              <span>Artista</span>
              <input type="text" class="compact-input" value="${this.esc(p.artist)}" data-stg-idx="${idx}" data-stg-field="artist" aria-label="Artista" placeholder="Artista" />
            </label>
            <label class="stg-field">
              <span>Álbum</span>
              <input type="text" class="compact-input" value="${this.esc(p.album)}" data-stg-idx="${idx}" data-stg-field="album" aria-label="Álbum" placeholder="Álbum" />
            </label>
            <label class="stg-field">
              <span>Gênero</span>
              <input type="text" class="compact-input" value="${this.esc(p.genre)}" data-stg-idx="${idx}" data-stg-field="genre" aria-label="Gênero" placeholder="Gênero" />
            </label>
            <label class="stg-field">
              <span>Pasta raiz</span>
              <select class="modern-select compact" data-stg-idx="${idx}" data-stg-field="origin" aria-label="Origem">
                <option value="Nacional" ${p.origin === "Nacional" ? "selected" : ""}>Nacional</option>
                <option value="Internacional" ${p.origin !== "Nacional" ? "selected" : ""}>Internacional</option>
              </select>
            </label>
          </div>
        </article>`;
      })
      .join("");
  },

  updateStagingField(idx, field, val) {
    const item = this.stagingProposals[idx];
    if (!item) return;
    item[field] = val;
    if (field === "artist") {
      item.album_artist = val;
    }
    const originFolder = item.origin === "Nacional" ? "Nacional" : "Internacional";
    const computedRel = `${originFolder}/${item.artist || "Artista"}/${item.artist || "Artista"} - ${item.title || "Faixa"}.mp3`;
    item.target_rel_path = computedRel;
    item.suggested_rel_path = computedRel;
    const pathEl = document.getElementById(`stg-path-new-${idx}`);
    if (pathEl) pathEl.textContent = computedRel;
  },

  async autocompleteStagingItem(idx) {
    const item = this.stagingProposals[idx];
    if (!item) return;
    const pathArg = item.source_path || item.file_path;
    const r = await this.api("autocomplete_staging_item", pathArg, item.artist, item.title);
    if (r && r.ok) {
      Object.assign(item, {
        title: r.title || item.title,
        artist: r.artist || item.artist,
        album_artist: r.album_artist || item.album_artist || r.artist || item.artist,
        album: r.album || item.album,
        genre: r.genre || item.genre,
        origin: r.origin || item.origin,
        cover_b64: r.cover_b64 || item.cover_b64,
      });
      this.updateStagingField(idx, "title", item.title);
      this.renderStagingList();
      this.showToast(`Ficha de "${item.title}" atualizada!`, "success");
    }
  },

  async fetchStagingLyrics(idx) {
    const item = this.stagingProposals[idx];
    if (!item) return;
    const pathArg = item.source_path || item.file_path;
    const r = await this.api("fetch_staging_lyrics", pathArg, item.artist, item.title, item.origin);
    if (r && r.ok) {
      item.synced_lyrics = r.lyrics || "";
      item.has_lrc = Boolean(item.synced_lyrics);
      item.has_lyrics = item.has_lrc;
      this.renderStagingList();
      this.showToast("Letra sincronizada anexada à proposta!", "success");
    }
  },

  async applySingleStagingProposal(idx) {
    const item = this.stagingProposals[idx];
    if (!item) return;
    await this.api("apply_staging_batch", [item]);
    await this.scanStagingInbox(false);
  },

  async applyStagingProposals() {
    if (!this.stagingProposals.length) {
      this.showToast("Nenhuma proposta pendente para aplicar.", "info");
      return;
    }
    await this.api("apply_staging_batch", this.stagingProposals);
    await this.scanStagingInbox(false);
  },

  async loadDuplicatesAndVersions(silent = false) {
    if (!silent) this.showToast("Analisando impressões acústicas e versões...", "info");
    const res = await this.api("get_duplicates_and_versions");
    if (res && (res.ok || Array.isArray(res.groups))) {
      this.duplicatesData = res;
      const badge = document.getElementById("mgr-tab-dup-count");
      const totalGroups = (res.groups || []).length;
      if (badge) {
        badge.textContent = String(totalGroups);
        badge.classList.toggle("hidden", totalGroups === 0);
      }
      this.renderDuplicatesList();
    }
  },

  setDuplicateFilter(filterKey) {
    this.dupFilter = filterKey || "all";
    document.querySelectorAll("#dup-filter-tabs .pill-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === this.dupFilter);
    });
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.getElementById("dup-filter-tabs"),
        ".pill-tab",
        false
      );
    }
    this.renderDuplicatesList();
  },

  renderDuplicatesList() {
    const box = document.getElementById("duplicates-list-container");
    if (!box) return;
    const groups = (this.duplicatesData.groups || []).filter((g) => {
      if (this.dupFilter === "all") return true;
      if (g.classification) return g.classification === this.dupFilter;
      const items = g.items || g.tracks || [];
      return items.some((it) => it.status === this.dupFilter || it.classification === this.dupFilter);
    });
    if (!groups.length) {
      box.innerHTML = `
        <div class="mgr-empty-state">
          <strong>Nenhuma duplicata encontrada neste filtro</strong>
          <p class="muted-sm">Suas gravações de estúdio, versões ao vivo e parcerias estão organizadas sem conflitos.</p>
        </div>`;
      return;
    }

    this.clearScopeRefs("duplicates");
    box.innerHTML = groups
      .map((g) => {
        const nuancesHtml = (g.nuances || [])
          .map((n) => `<span class="mini-tag">${this.esc(n)}</span>`)
          .join("");
        const tracks = g.tracks || g.items || [];
        const groupTitle = g.title || g.song_key || "Grupo de Faixas";
        const rowsHtml = tracks
          .map((t) => {
            const refId = this.registerItemRef({ file_path: t.file_path, title: t.title, artist: t.artist }, "duplicates");
            const rawFmt = (t.format || "MP3").toUpperCase();
            const fmtLabel = /KBPS|BIT|FLAC/i.test(rawFmt) ? rawFmt : `${rawFmt} · ${t.bitrate_kbps || 320} KBPS`;
            const isKeep = Boolean(g.recommended_keep && g.recommended_keep === t.file_path) || Boolean(t.is_best);
            const hasLrc = Boolean(t.has_lrc || t.has_lyrics);
            return `
            <div class="dup-item-row">
              <div class="dup-item-main">
                <div class="dup-item-art" data-cover-tilt="12">${t.cover_url ? `<img src="${this.esc(t.cover_url)}" alt="" />` : ICONS.music}</div>
                <div class="dup-item-info">
                  <div class="dup-item-title-line">
                    <strong>${this.esc(t.title)}</strong>
                    ${isKeep ? `<span class="mini-tag ok">Maior Qualidade</span>` : ""}
                    <span class="mini-tag">${this.esc(fmtLabel)}</span>
                    ${hasLrc ? `<span class="mini-tag ok">Letra .LRC</span>` : ""}
                  </div>
                  <div class="muted-sm">${this.esc(t.artist)} • ${this.esc(t.album || "Single")} ${t.year ? `(${this.esc(t.year)})` : ""}</div>
                </div>
              </div>
              <div class="dup-item-actions">
                <button type="button" class="btn btn-xs btn-subtle" data-action="play-track" data-ref="${refId}">Ouvir</button>
                <button type="button" class="btn btn-xs btn-subtle" data-action="edit-lib-track" data-ref="${refId}">Editar</button>
                <button type="button" class="btn btn-xs btn-subtle" data-action="reveal-track" data-ref="${refId}" title="Abrir na pasta">Pasta</button>
                <button type="button" class="btn btn-xs btn-soft" data-action="mark-version-distinct" data-ref="${refId}">É Outra Versão</button>
                <button type="button" class="btn btn-xs btn-danger-ghost" data-action="delete-track" data-ref="${refId}" title="Remover arquivo">✕</button>
              </div>
            </div>`;
          })
          .join("");

        return `
        <article class="dup-group-card">
          <div class="dup-group-head">
            <strong>${this.esc(groupTitle)}</strong>
            <div class="dup-nuances">${nuancesHtml}</div>
          </div>
          ${rowsHtml}
        </article>`;
      })
      .join("");
  },

  async markVersionDistinct(filePath) {
    await this.api("mark_version_distinct", filePath, "Regravação / versão distinta confirmada");
    await this.loadDuplicatesAndVersions(true);
  },

  renderBuilderSourceTracks() {
    const box = document.getElementById("builder-source-list");
    if (!box) return;
    const q = (document.getElementById("builder-source-filter")?.value || "").trim().toLowerCase();
    const list = (this.libraryCache || []).filter(
      (t) => !q || (t.title || "").toLowerCase().includes(q) || (t.artist || "").toLowerCase().includes(q) || (t.album || "").toLowerCase().includes(q)
    );
    this.clearScopeRefs("builder-src");
    if (!list.length) {
      box.innerHTML = `<p class="muted-sm" style="text-align:center;padding:24px 0;">Nenhuma faixa encontrada.</p>`;
      return;
    }
    box.innerHTML = list
      .map((t) => {
        const refId = this.registerItemRef({ file_path: t.file_path }, "builder-src");
        const isAdded = this.builderTracks.some((x) => x.file_path === t.file_path);
        return `
        <div class="builder-track-row ${isAdded ? "is-added" : ""}">
          <div class="builder-row-art" data-cover-tilt="12">${t.cover_url ? `<img src="${this.esc(t.cover_url)}" alt="" />` : ICONS.music}</div>
          <div class="builder-row-copy">
            <strong>${this.esc(t.title)}</strong>
            <div class="muted-sm">${this.esc(t.artist)} • ${this.esc(t.album)}</div>
          </div>
          <button type="button" class="btn btn-xs ${isAdded ? "btn-subtle" : "btn-soft"}" data-action="builder-add-track" data-ref="${refId}">${isAdded ? "Incluída" : "Incluir"}</button>
        </div>`;
      })
      .join("");
  },

  addTrackToBuilderObj(track) {
    if (!track) return;
    if (this.builderTracks.some((x) => x.file_path === track.file_path)) return;
    this.builderTracks.push({
      file_path: track.file_path,
      artist: track.artist,
      new_title: track.title,
      cover_url: track.cover_url || "",
    });
  },

  addTrackByPathToBuilder(filePath) {
    const found = (this.libraryCache || []).find((t) => t.file_path === filePath);
    if (found) {
      this.addTrackToBuilderObj(found);
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    }
  },

  addAllFilteredToBuilder() {
    const q = (document.getElementById("builder-source-filter")?.value || "").trim().toLowerCase();
    (this.libraryCache || [])
      .filter((t) => !q || (t.title || "").toLowerCase().includes(q) || (t.artist || "").toLowerCase().includes(q) || (t.album || "").toLowerCase().includes(q))
      .forEach((t) => this.addTrackToBuilderObj(t));
    this.renderBuilderSourceTracks();
    this.renderBuilderSelectedTracks();
  },

  removeBuilderTrack(idx) {
    this.builderTracks.splice(idx, 1);
    this.renderBuilderSourceTracks();
    this.renderBuilderSelectedTracks();
  },

  moveBuilderTrack(idx, delta) {
    const next = idx + delta;
    if (next < 0 || next >= this.builderTracks.length) return;
    const [moved] = this.builderTracks.splice(idx, 1);
    this.builderTracks.splice(next, 0, moved);
    this.renderBuilderSelectedTracks();
  },

  clearAlbumBuilder() {
    this.builderTracks = [];
    this.renderBuilderSourceTracks();
    this.renderBuilderSelectedTracks();
  },

  renderBuilderSelectedTracks() {
    const box = document.getElementById("builder-selected-list");
    if (!box) return;
    if (!this.builderTracks.length) {
      box.innerHTML = `<div class="mgr-builder-empty">Selecione músicas na lista ao lado para montar o álbum.</div>`;
      return;
    }
    box.innerHTML = this.builderTracks
      .map(
        (t, idx) => `
        <div class="builder-track-row">
          <span class="builder-track-num">${String(idx + 1).padStart(2, "0")}</span>
          <input type="text" class="compact-input mgr-rect-input builder-title-input" value="${this.esc(t.new_title)}" data-builder-title-idx="${idx}" aria-label="Nome da faixa ${idx + 1}" />
          <div class="builder-track-actions">
            <button type="button" class="btn btn-xs btn-subtle" data-action="builder-move-up" data-idx="${idx}" title="Subir">↑</button>
            <button type="button" class="btn btn-xs btn-subtle" data-action="builder-move-down" data-idx="${idx}" title="Descer">↓</button>
            <button type="button" class="btn btn-xs btn-danger-ghost" data-action="builder-remove" data-idx="${idx}" title="Remover">✕</button>
          </div>
        </div>`
      )
      .join("");
  },

  async pickBuilderCover() {
    const r = await this.api("pick_album_builder_cover");
    if (r && r.ok && r.cover_b64) {
      this.builderHasCustomCover = true;
      const img = document.getElementById("builder-cover-img");
      const ph = document.getElementById("builder-cover-ph");
      if (img && ph) {
        img.src = r.cover_b64;
        img.classList.remove("hidden");
        ph.classList.add("hidden");
      }
    }
  },

  async submitCustomAlbum() {
    const albumName = document.getElementById("bld-album-name")?.value.trim();
    const albumArtist = document.getElementById("bld-album-artist")?.value.trim();
    if (!albumName || !this.builderTracks.length) {
      this.showToast("Informe o nome do álbum e adicione ao menos uma faixa.", "warning");
      return;
    }
    const payload = {
      album_name: albumName,
      album_artist: albumArtist || this.builderTracks[0].artist,
      origin: document.getElementById("bld-origin")?.value || "Nacional",
      genre: document.getElementById("bld-genre")?.value.trim() || "Pop & Rock",
      year: document.getElementById("bld-year")?.value.trim() || "2026",
      is_compilation: Boolean(document.getElementById("bld-compilation")?.checked),
      use_picked_cover: this.builderHasCustomCover,
      use_custom_cover: this.builderHasCustomCover,
      tracks: this.builderTracks.map((t, idx) => ({ ...t, track_number: idx + 1 })),
    };
    const res = await this.api("create_custom_album", payload);
    if (res && res.ok) {
      this.clearAlbumBuilder();
      await this.loadLibrary(false);
    }
  },

  async loadCurationHealth() {
    const res = await this.api("get_curation_issues");
    if (res && (res.ok || Array.isArray(res.items))) {
      this.curationData = res;
      this.renderCurationHealth();
    }
  },

  setCurationFilter(filterKey) {
    this.activeCurationFilter = filterKey || "all";
    this.renderCurationHealth();
  },

  renderCurationHealth() {
    const cardsBox = document.getElementById("curation-filter-cards");
    const itemsBox = document.getElementById("curation-items-container");
    if (!cardsBox || !itemsBox) return;

    const c = this.curationData.counts || {};
    const allItems = this.curationData.items || [];
    const cards = [
      { key: "all", label: "Com pendências", val: allItems.length },
      { key: "missing_cover", label: "Sem capa 1:1", val: c.missing_cover || 0 },
      { key: "missing_lyrics", label: "Sem letra .LRC", val: c.missing_lyrics || 0 },
      ...(c.missing_genre !== undefined ? [{ key: "missing_genre", label: "Sem gênero", val: c.missing_genre || 0 }] : []),
      ...(c.outside_structure !== undefined ? [{ key: "outside_structure", label: "Fora da estrutura", val: c.outside_structure || 0 }] : []),
      ...(c.missing_year ? [{ key: "missing_year", label: "Sem ano", val: c.missing_year }] : []),
    ];
    cardsBox.innerHTML = cards
      .map((k) => {
        const isActive = (this.activeCurationFilter || "all") === k.key;
        return `
        <button type="button" class="pill-tab ${isActive ? "active" : ""}" data-action="set-curation-filter" data-filter="${k.key}">
          <span>${this.esc(k.label)}</span>
          <span class="mgr-filter-count">${k.val}</span>
        </button>`;
      })
      .join("");

    const issueLabelMap = {
      missing_lyrics: "Sem letra .LRC",
      missing_cover: "Sem capa 1:1",
      missing_genre: "Sem gênero",
      outside_structure: "Fora da estrutura",
      missing_year: "Sem ano",
    };

    const filtered = allItems.filter((it) => {
      if (!this.activeCurationFilter || this.activeCurationFilter === "all") return true;
      return (it.issues || []).includes(this.activeCurationFilter);
    });

    if (!filtered.length) {
      itemsBox.innerHTML = `
        <div class="mgr-empty-state">
          <strong>Nenhuma pendência neste filtro</strong>
          <p class="muted-sm">Todas as músicas verificadas possuem capa 1:1, ano e letra sincronizada.</p>
        </div>`;
      return;
    }

    this.clearScopeRefs("curation-health");
    itemsBox.innerHTML = filtered
      .map((it) => {
        const cachedTrack = (this.libraryCache || []).find((t) => t.file_path === it.file_path) || it;
        const coverUrl = it.cover_url || cachedTrack.cover_url || "";
        const refId = this.registerItemRef({ file_path: it.file_path, title: it.title, artist: it.artist }, "curation-health");
        const badgesHtml = (it.issues || [])
          .map((code) => `<span class="mini-tag warn">${this.esc(issueLabelMap[code] || code)}</span>`)
          .join("");
        return `
        <div class="builder-track-row mgr-health-row">
          <label class="check-item mgr-health-check">
            <input type="checkbox" class="curation-chk" checked data-file-path="${this.esc(it.file_path)}" />
            <div class="builder-row-art" data-cover-tilt="12">${coverUrl ? `<img src="${this.esc(coverUrl)}" alt="" />` : ICONS.music}</div>
            <div class="mgr-health-meta">
              <strong>${this.esc(it.title)}</strong>
              <div class="muted-sm">${this.esc(it.artist)} • ${this.esc(it.album)} ${it.year ? `(${this.esc(it.year)})` : ""}</div>
            </div>
          </label>
          <div class="mgr-health-actions">
            ${badgesHtml}
            <button type="button" class="btn btn-xs btn-subtle" data-action="edit-lib-track" data-ref="${refId}">Editar</button>
          </div>
        </div>`;
      })
      .join("");
  },

  async fixSelectedCurationItems() {
    const chks = Array.from(document.querySelectorAll(".curation-chk:checked"));
    const paths = chks.map((c) => c.dataset.filePath).filter(Boolean);
    if (!paths.length) {
      this.showToast("Selecione ao menos uma faixa para corrigir.", "info");
      return;
    }
    await this.api("batch_enrich_tracks", paths, true, true, true);
    await this.loadCurationHealth();
  },

  async reorganizeWholeLibrary() {
    const res = await this.api("reorganize_library_structure", false);
    if (res && res.ok) {
      await this.loadCurationHealth();
    }
  },
};
