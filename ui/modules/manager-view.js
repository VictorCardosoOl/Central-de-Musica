/* Central Studio — Gestão da Biblioteca, Staging Inbox, Duplicatas & Montador de Álbuns */

(function () {
  window.StudioManagerMixin = {
    async initManagerView() {
      this.libraryCache = (await this.api("get_library", "", true)) || [];
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
      if (!this.stagingProposals.length) {
        await this.scanStagingInbox(false);
      }
      await this.loadDuplicatesAndVersions(true);
    },

    async importLegacyDownloads() {
      const res = await this.api("import_legacy_downloads");
      if (res && res.ok) {
        await this.scanStagingInbox(false);
        await this.loadDuplicatesAndVersions(true);
      } else if (res && res.error) {
        this.showToast(res.error, "warning");
      }
    },

    switchManagerTab(subKey, opts = {}) {
      this.activeManagerSub = subKey;
      document.querySelectorAll(".manager-subtabs .pill-tab").forEach((b) => {
        const isAct = b.dataset.sub === subKey;
        b.classList.toggle("active", isAct);
        b.setAttribute("aria-selected", isAct ? "true" : "false");
      });
      ["inbox", "duplicates", "builder", "health"].forEach((k) => {
        const el = document.getElementById(`mgr-sub-${k}`);
        if (el) el.classList.toggle("hidden", k !== subKey);
      });
      if (!opts.fromHistory && typeof this.pushNavHistory === "function") {
        this.pushNavHistory("manager", subKey);
      }
      if (typeof this.updateBreadcrumb === "function") {
        this.updateBreadcrumb();
      }
      if (subKey === "builder") {
        this.renderBuilderSourceTracks();
        this.renderBuilderSelectedTracks();
      } else if (subKey === "health") {
        this.loadCurationHealth();
      } else if (subKey === "duplicates") {
        this.loadDuplicatesAndVersions(false);
      } else if (subKey === "inbox") {
        this.renderStagingList();
      }
    },

    async scanStagingInbox(lookupOnline = true) {
      document.getElementById("staging-list-container").innerHTML = `<p class="loading-state">Varrendo arquivos inseridos/soltos e consultando catálogo...</p>`;
      if (lookupOnline) {
        this.showToast("Consultando Deezer, iTunes BR e MusicBrainz para arquivos novos/soltos...", "info");
      }
      const res = await this.api("scan_staging_inbox", lookupOnline);
      if (!res || !res.ok) return;
      this.stagingProposals = res.proposals || [];
      const cntEl = document.getElementById("mgr-tab-inbox-count");
      if (cntEl) {
        cntEl.textContent = String(this.stagingProposals.length);
        cntEl.classList.toggle("hidden", this.stagingProposals.length === 0);
      }
      this.renderStagingList();
      if (lookupOnline) {
        if (!this.stagingProposals.length) {
          this.showToast("Nenhum arquivo novo ou fora do padrão encontrado.", "success");
        } else {
          this.showToast(`${this.stagingProposals.length} arquivo(s) pronto(s) para revisão e curadoria.`, "info");
        }
      }
    },

    renderStagingList() {
      const box = document.getElementById("staging-list-container");
      this.clearScopeRefs("staging");
      if (!this.stagingProposals.length) {
        box.innerHTML = `<p class="muted-sm" style="text-align:center;padding:42px 0;">Nenhum arquivo novo ou solto pendente. Cole arquivos na pasta <code>CentralDeMusica</code> e clique em Escanear.</p>`;
        return;
      }

      box.innerHTML = this.stagingProposals
        .map((p, idx) => {
          const refId = this.registerItemRef({ file_path: p.source_path, title: p.title, artist: p.artist }, "staging");
          const thumbHtml = p.cover_b64
            ? `<img src="${this.esc(p.cover_b64)}" alt="Capa" />`
            : ICONS.music;
          const reasonBadges = (p.reasons || []).map((r) => `<span class="mini-tag warn">${this.esc(r)}</span>`).join("");
          const covStatus = p.cover_quality === "ok"
            ? `<span class="mini-tag lrc">Capa ${this.esc(p.cover_dims || "1:1")}</span>`
            : `<span class="mini-tag danger">${this.esc(p.cover_dims ? `Capa ${p.cover_dims}` : "Sem Capa")}</span>`;
          const lrcStatus = p.has_lyrics
            ? `<span class="mini-tag lrc">Com Letra</span>`
            : `<span class="mini-tag">Sem Letra</span>`;
          return `
        <div class="staging-card">
          <div class="staging-card-head">
            <div class="staging-thumb">${thumbHtml}</div>
            <div style="flex:1;min-width:0;">
              <div class="staging-paths">
                <span class="path-old">${this.esc(p.current_rel_path)}</span>
                <span>→</span>
                <span class="path-new" id="stg-preview-${idx}">${this.esc(p.suggested_rel_path)}</span>
                ${p.is_instrumental ? '<span class="mini-tag inst">Instrumental</span>' : ""}
                ${p.matched_online ? '<span class="mini-tag lrc">Ficha Online</span>' : ""}
              </div>
              <div class="lib-pills" style="margin-top:0;">
                ${covStatus}
                ${lrcStatus}
                ${reasonBadges}
              </div>
            </div>
          </div>
          <div class="staging-inputs">
            <select class="modern-select" style="padding:5px 7px;" data-stg-idx="${idx}" data-stg-field="origin" aria-label="Origem">
              <option value="Nacional" ${p.origin === "Nacional" ? "selected" : ""}>Nacional (BR)</option>
              <option value="Internacional" ${p.origin === "Internacional" ? "selected" : ""}>Internacional</option>
            </select>
            <input type="text" class="compact-input" value="${this.esc(p.genre)}" placeholder="Gênero (Tag)" data-stg-idx="${idx}" data-stg-field="genre" aria-label="Gênero" />
            <input type="text" class="compact-input" value="${this.esc(p.album_artist)}" placeholder="Artista" data-stg-idx="${idx}" data-stg-field="album_artist" aria-label="Artista" />
            <input type="text" class="compact-input" value="${this.esc(p.album)}" placeholder="Álbum" data-stg-idx="${idx}" data-stg-field="album" aria-label="Álbum" />
            <input type="text" class="compact-input" value="${this.esc(p.title)}" placeholder="Título da Música" data-stg-idx="${idx}" data-stg-field="title" aria-label="Título" />
            <input type="text" class="compact-input" value="${this.esc(p.year)}" placeholder="Ano" data-stg-idx="${idx}" data-stg-field="year" aria-label="Ano" />
          </div>
          <div class="staging-actions-row">
            <button type="button" class="btn btn-xs btn-soft" data-action="stg-autocomplete" data-stg-idx="${idx}">Auto-Completar Ficha</button>
            <button type="button" class="btn btn-xs btn-soft" data-action="stg-fetch-lyrics" data-stg-idx="${idx}">Buscar Letra .LRC</button>
            <button type="button" class="btn btn-xs btn-subtle" data-action="edit-lib-track" data-ref="${refId}">Editar Completo</button>
            <button type="button" class="btn btn-xs btn-subtle" data-action="play-track" data-ref="${refId}">${ICONS.play}<span>Ouvir</span></button>
            <button type="button" class="btn btn-xs btn-primary" style="margin-left:auto;" data-action="stg-apply-one" data-stg-idx="${idx}">Salvar &amp; Organizar</button>
          </div>
        </div>`;
        })
        .join("");
    },

    async autocompleteStagingItem(idx) {
      const p = this.stagingProposals[idx];
      if (!p) return;
      this.showToast(`Buscando ficha oficial para '${p.title}'...`, "info");
      const r = await this.api("autocomplete_staging_item", p.source_path, p.album_artist || p.artist, p.title);
      if (!r || !r.ok) {
        this.showToast((r && r.error) || "Ficha não encontrada.", "warning");
        return;
      }
      if (r.title) p.title = r.title;
      if (r.artist) p.artist = r.artist;
      if (r.album_artist) p.album_artist = r.album_artist;
      if (r.album) p.album = r.album;
      if (r.year) p.year = String(r.year).slice(0, 4);
      if (r.origin) p.origin = r.origin;
      if (r.genre) p.genre = r.genre;
      if (r.isrc) p.isrc = r.isrc;
      if (r.composer) p.composer = r.composer;
      p.matched_online = true;
      if (r.cover_b64) {
        p.cover_b64 = r.cover_b64;
        p.cover_quality = "ok";
        p.cover_dims = r.cover_dims || "800×800";
      }
      this.renderStagingList();
      this.showToast(`Ficha de '${p.title}' preenchida!`, "success");
    },

    async fetchStagingLyrics(idx) {
      const p = this.stagingProposals[idx];
      if (!p) return;
      this.showToast(`Buscando letra para '${p.title}'...`, "info");
      const r = await this.api("fetch_staging_lyrics", p.source_path, p.album_artist || p.artist, p.title, p.origin);
      if (r && r.ok && r.lyrics) {
        p.has_lyrics = true;
        await this.api("save_track_metadata", p.source_path, { synced_lyrics: r.lyrics }, false);
        this.renderStagingList();
        this.showToast(`Letra salva em '${p.title}'!`, "success");
      } else {
        this.showToast((r && r.error) || "Letra não encontrada no LRCLIB.", "warning");
      }
    },

    async applySingleStagingProposal(idx) {
      const p = this.stagingProposals[idx];
      if (!p) return;
      await this.api("apply_staging_batch", [p]);
      this.stagingProposals.splice(idx, 1);
      this.renderStagingList();
    },

    async loadDuplicatesAndVersions(silent = false) {
      const box = document.getElementById("duplicates-list-container");
      if (!silent && box) {
        box.innerHTML = `<p class="loading-state">Analisando SHA-256, ISRC, versões Ao Vivo/Acústico e parcerias...</p>`;
      }
      const res = await this.api("get_duplicates_and_versions");
      if (!res) return;
      this.duplicatesData = res;
      const tot = (res.counts && res.counts.total_groups) || 0;
      const badge = document.getElementById("mgr-tab-dup-count");
      if (badge) {
        badge.textContent = String(tot);
        badge.classList.toggle("hidden", tot === 0);
      }
      this.renderDuplicatesAndVersions();
    },

    setDuplicateFilter(filterKey) {
      this.dupFilter = filterKey || "all";
      document.querySelectorAll("#dup-filter-tabs .pill-tab").forEach((b) => {
        b.classList.toggle("active", b.dataset.filter === this.dupFilter);
      });
      this.renderDuplicatesAndVersions();
    },

    renderDuplicatesAndVersions() {
      const box = document.getElementById("duplicates-list-container");
      if (!box) return;
      this.clearScopeRefs("duplicates");
      const groups = (this.duplicatesData.groups || []).filter(
        (g) => this.dupFilter === "all" || g.classification === this.dupFilter
      );
      if (!groups.length) {
        box.innerHTML = `<p class="muted-sm" style="text-align:center;padding:42px 0;">Nenhum grupo de duplicatas ou regravações encontrado neste filtro.</p>`;
        return;
      }

      box.innerHTML = groups
        .map((g) => {
          const clsBadge =
            g.classification === "exact_duplicate"
              ? `<span class="mini-tag danger">${this.esc(g.label)}</span>`
              : g.classification === "possible_duplicate"
              ? `<span class="mini-tag warn">${this.esc(g.label)}</span>`
              : `<span class="mini-tag lrc">${this.esc(g.label)}</span>`;
          const nuanceChips = (g.nuances || [])
            .map((n) => `<span class="mini-tag">${this.esc(n)}</span>`)
            .join("");
          const rows = (g.items || [])
            .map((it) => {
              const refId = this.registerItemRef({
                file_path: it.file_path,
                title: it.title,
                artist: it.artist,
              }, "duplicates");
              const isRec = it.file_path === g.recommended_keep;
              const artHtml = it.cover_url
                ? `<img src="${this.esc(it.cover_url)}" alt="Capa" />`
                : ICONS.music;
              const durTxt = it.duration_sec > 0 ? this.fmtSec(it.duration_sec) : "--:--";
              const mb = (it.file_size / (1024 * 1024)).toFixed(2);
              return `
              <div class="dup-item-row">
                <div class="dup-item-art">${artHtml}</div>
                <div style="flex:1;min-width:0;">
                  <strong style="font-size:12.5px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                    ${this.esc(it.artist)} — ${this.esc(it.title)}
                    ${isRec ? '<span class="mini-tag lrc" style="margin-left:6px;">Maior Qualidade</span>' : ""}
                  </strong>
                  <span class="muted-sm" style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                    ${this.esc(it.rel_path)} • Álbum: ${this.esc(it.album)}${it.year ? ` (${this.esc(it.year)})` : ""} • ${durTxt} • ${it.bitrate_kbps || 0} kbps • ${mb} MB
                  </span>
                </div>
                <div class="toolbar-actions">
                  <button type="button" class="btn btn-xs btn-success-soft" data-action="play-track" data-ref="${refId}">${ICONS.play}<span>Ouvir</span></button>
                  <button type="button" class="btn btn-xs btn-soft" data-action="edit-lib-track" data-ref="${refId}">Editar</button>
                  <button type="button" class="btn btn-xs btn-subtle" data-action="reveal-track" data-ref="${refId}" title="Abrir na pasta">${ICONS.folder}</button>
                  ${g.classification !== "different_version" ? `<button type="button" class="btn btn-xs btn-subtle" data-action="mark-version-distinct" data-ref="${refId}" title="Confirmar que esta é uma regravação ou versão diferente">É Outra Versão</button>` : ""}
                  <button type="button" class="btn btn-xs btn-danger-ghost" data-action="delete-track" data-ref="${refId}" title="Excluir este arquivo específico">${ICONS.trash}</button>
                </div>
              </div>`;
            })
            .join("");

          return `
          <div class="dup-group-card">
            <div class="dup-group-head">
              <strong style="font-family:var(--font-display);font-size:14px;">${this.esc(g.song_key)}</strong>
              ${clsBadge}
            </div>
            <div class="dup-nuances">${nuanceChips}</div>
            ${rows}
          </div>`;
        })
        .join("");
    },

    async markVersionDistinct(filePath) {
      const res = await this.api("mark_version_distinct", filePath, "Regravação / versão distinta confirmada");
      if (res && res.ok) {
        await this.loadDuplicatesAndVersions(true);
      }
    },

    updateStagingField(idx, field, val) {
      const p = this.stagingProposals[idx];
      if (!p) return;
      p[field] = val;
      if (field === "album_artist") p.artist = val;
      const prevEl = document.getElementById(`stg-preview-${idx}`);
      if (prevEl) {
        const tmpl = (this.state && this.state.settings && this.state.settings.folder_template) || "nacional_artista";
        if (tmpl === "nacional_artista") {
          prevEl.textContent = `${p.origin} / ${p.album_artist} / ${p.title}`;
        } else if (tmpl === "artista") {
          prevEl.textContent = `${p.album_artist} / ${p.title}`;
        } else {
          prevEl.textContent = `${p.origin} / ${p.album_artist} / (${p.year}) ${p.album} / ${String(p.track_number).padStart(2, "0")} - ${p.title}`;
        }
      }
    },

    async applyStagingProposals() {
      if (!this.stagingProposals.length) {
        this.showToast("Escaneie músicas soltas primeiro.", "warning");
        return;
      }
      await this.api("apply_staging_batch", this.stagingProposals);
      this.stagingProposals = [];
      this.renderStagingList();
    },

    renderBuilderSourceTracks() {
      const q = (document.getElementById("builder-source-filter").value || "").trim().toLowerCase();
      const listEl = document.getElementById("builder-source-list");
      const addedPaths = new Set(this.builderTracks.map((t) => t.file_path));

      const filtered = this.libraryCache.filter((t) => {
        if (!t.exists || addedPaths.has(t.file_path)) return false;
        if (!q) return true;
        return t.title.toLowerCase().includes(q) || t.artist.toLowerCase().includes(q) || t.album.toLowerCase().includes(q);
      });

      this.clearScopeRefs("builder");
      if (!filtered.length) {
        listEl.innerHTML = `<p class="muted-sm" style="text-align:center;padding:28px 0;">Nenhuma faixa disponível para este filtro.</p>`;
        return;
      }

      listEl.innerHTML = filtered
        .map((t) => {
          const refId = this.registerItemRef({ file_path: t.file_path }, "builder");
          return `
          <div class="builder-track-row">
            <div style="flex:1;min-width:0;">
              <strong style="font-size:12px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${this.esc(t.title)}</strong>
              <span class="muted-sm">${this.esc(t.artist)} • Álbum atual: ${this.esc(t.album)}</span>
            </div>
            <button type="button" class="btn btn-xs btn-soft" data-action="builder-add-track" data-ref="${refId}">Incluir</button>
          </div>`;
        })
        .join("");
    },

    addTrackByPathToBuilder(filePath) {
      const found = this.libraryCache.find((t) => t.file_path === filePath);
      if (!found) return;
      this.addTrackToBuilderObj(found);
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    },

    addTrackToBuilderObj(t) {
      if (this.builderTracks.some((x) => x.file_path === t.file_path)) return;
      this.builderTracks.push({
        file_path: t.file_path,
        new_title: t.title,
        artist: t.artist,
        origin: t.origin || "Nacional",
        genre: t.genre || "Rock",
      });
      if (this.builderTracks.length === 1) {
        const artEl = document.getElementById("bld-album-artist");
        const genEl = document.getElementById("bld-genre");
        const orgEl = document.getElementById("bld-origin");
        if (!artEl.value) artEl.value = t.artist;
        if (!genEl.value && t.genre && t.genre !== "Outros") genEl.value = t.genre;
        if (t.origin) orgEl.value = t.origin;
      }
    },

    addAllFilteredToBuilder() {
      const q = (document.getElementById("builder-source-filter").value || "").trim().toLowerCase();
      const addedPaths = new Set(this.builderTracks.map((t) => t.file_path));
      this.libraryCache.forEach((t) => {
        if (!t.exists || addedPaths.has(t.file_path)) return;
        if (!q || t.title.toLowerCase().includes(q) || t.artist.toLowerCase().includes(q) || t.album.toLowerCase().includes(q)) {
          this.addTrackToBuilderObj(t);
        }
      });
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    },

    renderBuilderSelectedTracks() {
      const box = document.getElementById("builder-selected-list");
      if (!this.builderTracks.length) {
        box.innerHTML = `<p class="muted-sm" style="text-align:center;padding:26px 0;">Adicione músicas da coluna à esquerda para montar seu álbum personalizado.</p>`;
        return;
      }

      box.innerHTML = this.builderTracks
        .map(
          (t, idx) => `
        <div class="builder-track-row">
          <span class="builder-track-num">${String(idx + 1).padStart(2, "0")}</span>
          <input type="text" class="compact-input" style="flex:1;" value="${this.esc(t.new_title)}" data-builder-title-idx="${idx}" title="Renomear esta música no novo álbum" aria-label="Título da faixa ${idx + 1}" />
          <button type="button" class="btn btn-xs btn-subtle" data-action="builder-move-up" data-idx="${idx}" title="Subir faixa">Subir</button>
          <button type="button" class="btn btn-xs btn-subtle" data-action="builder-move-down" data-idx="${idx}" title="Descer faixa">Descer</button>
          <button type="button" class="btn btn-xs btn-danger-ghost" data-action="builder-remove" data-idx="${idx}" title="Remover" aria-label="Remover faixa ${idx + 1}">${ICONS.close}</button>
        </div>`
        )
        .join("");
    },

    moveBuilderTrack(idx, delta) {
      const target = idx + delta;
      if (target < 0 || target >= this.builderTracks.length) return;
      const tmp = this.builderTracks[idx];
      this.builderTracks[idx] = this.builderTracks[target];
      this.builderTracks[target] = tmp;
      this.renderBuilderSelectedTracks();
    },

    removeBuilderTrack(idx) {
      this.builderTracks.splice(idx, 1);
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    },

    clearAlbumBuilder() {
      this.builderTracks = [];
      this.builderHasCustomCover = false;
      document.getElementById("builder-cover-img").classList.add("hidden");
      document.getElementById("builder-cover-ph").classList.remove("hidden");
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    },

    async pickBuilderCover() {
      const r = await this.api("pick_album_builder_cover");
      if (r && r.ok && r.cover_b64) {
        this.builderHasCustomCover = true;
        const img = document.getElementById("builder-cover-img");
        img.src = r.cover_b64;
        img.classList.remove("hidden");
        document.getElementById("builder-cover-ph").classList.add("hidden");
      }
    },

    async submitCustomAlbum() {
      const albumName = document.getElementById("bld-album-name").value.trim();
      const albumArtist = document.getElementById("bld-album-artist").value.trim();
      const origin = document.getElementById("bld-origin").value;
      const genre = document.getElementById("bld-genre").value.trim() || "Outros";
      const year = document.getElementById("bld-year").value.trim() || "2026";
      const isComp = document.getElementById("bld-compilation").checked;

      if (!albumName) {
        this.showToast("Digite um nome para o novo álbum.", "warning");
        return;
      }
      if (!this.builderTracks.length) {
        this.showToast("Inclua pelo menos uma música na lista do álbum.", "warning");
        return;
      }

      const res = await this.api("create_custom_album", {
        tracks: this.builderTracks,
        album_name: albumName,
        album_artist: albumArtist || "Artista",
        origin,
        genre,
        year,
        is_compilation: isComp,
        use_picked_cover: this.builderHasCustomCover,
      });

      if (res && res.ok) {
        this.selectedLibraryPaths.clear();
        this.clearAlbumBuilder();
        this.libraryCache = (await this.api("get_library", "", false)) || [];
        this.renderBuilderSourceTracks();
      } else if (res && res.error) {
        this.showToast(res.error, "error");
      }
    },

    async loadCurationHealth() {
      document.getElementById("curation-items-container").innerHTML = `<p class="loading-state">Auditando metadados e pastas da coleção...</p>`;
      const data = await this.api("get_curation_issues");
      if (!data) return;
      this.curationData = data;
      this.renderCurationDashboard();
    },

    setCurationFilter(filterKey) {
      this.activeCurationFilter = filterKey;
      this.renderCurationDashboard();
    },

    renderCurationDashboard() {
      const c = this.curationData.counts || {};
      const f = this.activeCurationFilter;
      document.getElementById("curation-filter-cards").innerHTML = `
        <div class="kpi-card clickable ${f === "missing_cover" ? "active-filter" : ""}" role="button" tabindex="0" data-action="set-curation-filter" data-filter="${f === "missing_cover" ? "all" : "missing_cover"}">
          <span>Sem Capa 1:1</span><strong>${c.missing_cover || 0}</strong><small>Clique para filtrar</small>
        </div>
        <div class="kpi-card clickable ${f === "missing_lyrics" ? "active-filter" : ""}" role="button" tabindex="0" data-action="set-curation-filter" data-filter="${f === "missing_lyrics" ? "all" : "missing_lyrics"}">
          <span>Sem Letra .LRC</span><strong>${c.missing_lyrics || 0}</strong><small>Clique para filtrar</small>
        </div>
        <div class="kpi-card clickable ${f === "missing_genre" ? "active-filter" : ""}" role="button" tabindex="0" data-action="set-curation-filter" data-filter="${f === "missing_genre" ? "all" : "missing_genre"}">
          <span>Sem Gênero / Ano</span><strong>${c.missing_genre || 0}</strong><small>Clique para filtrar</small>
        </div>
        <div class="kpi-card clickable ${f === "outside_structure" ? "active-filter" : ""}" role="button" tabindex="0" data-action="set-curation-filter" data-filter="${f === "outside_structure" ? "all" : "outside_structure"}">
          <span>Fora do Padrão de Pastas</span><strong>${c.outside_structure || 0}</strong><small>Clique para filtrar</small>
        </div>
      `;

      const items = (this.curationData.items || []).filter(
        (it) => f === "all" || (it.issues || []).includes(f)
      );
      const box = document.getElementById("curation-items-container");
      this.clearScopeRefs("curation");
      if (!items.length) {
        box.innerHTML = `<p class="muted-sm" style="text-align:center;padding:36px 0;">Nenhuma pendência encontrada neste filtro.</p>`;
        return;
      }

      const issueNames = {
        missing_cover: "Sem Capa",
        missing_lyrics: "Sem .LRC",
        missing_genre: "Sem Gênero/Ano",
        outside_structure: "Fora da Pasta Oficial",
      };

      box.innerHTML = items
        .map((it) => {
          const refId = this.registerItemRef({ file_path: it.file_path, title: it.title, artist: it.artist }, "curation");
          const badges = (it.issues || []).map((k) => {
            let lbl = issueNames[k] || k;
            if (k === "missing_cover" && it.cover_dims) lbl = `Capa ${it.cover_dims}`;
            return `<span class="mini-tag">${this.esc(lbl)}</span>`;
          }).join(" ");
          return `
          <div class="queue-row">
            <div class="queue-row-top">
              <input type="checkbox" class="curation-chk" data-path="${this.esc(it.file_path)}" checked aria-label="Selecionar ${this.esc(it.title)}" />
              <span class="q-badge">${this.esc(it.origin)}</span>
              <span class="q-title" role="button" tabindex="0" data-action="edit-lib-track" data-ref="${refId}">${this.esc(it.artist)} — ${this.esc(it.title)} <small class="muted-sm">(${this.esc(it.rel_path)})</small></span>
              <div style="display:flex;gap:4px;align-items:center;">${badges} <button type="button" class="btn btn-xs btn-soft" data-action="edit-lib-track" data-ref="${refId}">Editar</button></div>
            </div>
          </div>`;
        })
        .join("");
      this.animateQueueRowsEntrance(box);
    },

    async fixSelectedCurationItems() {
      const chks = Array.from(document.querySelectorAll(".curation-chk:checked"));
      const paths = chks.map((el) => el.getAttribute("data-path")).filter(Boolean);
      if (!paths.length) {
        this.showToast("Marque pelo menos uma música para corrigir.", "warning");
        return;
      }
      await this.api("fix_curation_batch", paths);
    },

    async reorganizeWholeLibrary() {
      await this.api("reorganize_library_structure", false);
    },
  };
})();
