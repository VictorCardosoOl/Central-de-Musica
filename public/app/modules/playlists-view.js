/* Central Studio — Aba Playlists & iPhone (Exportação M3U8 / Apple Music XML / PLS + Guia PC → iPhone) */

window.StudioPlaylistsMixin = {
  playlistsWorkspace: {
    playlists: [],
    library_count: 0,
    itunes_detected: false,
    itunes_dir: "",
    playlists_dir: "Músicas\\CentralDeMusica\\Playlists",
  },
  plSourceKey: "library",
  plOrderedPaths: [],
  plSelectedPaths: new Set(),
  plFilterText: "",
  plIphoneGuideMode: "cloud",
  plCopyToItunes: false,

  async initPlaylistsView(preselect = null) {
    if (!this.libraryCache || !this.libraryCache.length) {
      const tracks = (await this.api("get_library", "", true)) || [];
      this.libraryCache = tracks;
    }
    const ws = await this.api("get_playlists_workspace");
    if (ws && ws.ok) {
      this.playlistsWorkspace = ws;
    }

    const itunesNote = document.getElementById("pl-itunes-status");
    const itunesChk = document.getElementById("pl-chk-itunes-copy");
    if (itunesNote) {
      if (this.playlistsWorkspace.itunes_detected) {
        itunesNote.textContent = `Pasta automática do iTunes/Apple Music detectada: ${this.playlistsWorkspace.itunes_dir}`;
        itunesNote.classList.add("is-ready");
      } else {
        itunesNote.textContent =
          "Dica: salve o arquivo .M3U8 ou .XML na pasta Playlists e importe no Apple Music / iTunes no PC.";
        itunesNote.classList.remove("is-ready");
      }
    }
    if (itunesChk) {
      itunesChk.disabled = !this.playlistsWorkspace.itunes_detected;
      if (!this.playlistsWorkspace.itunes_detected) {
        itunesChk.checked = false;
        this.plCopyToItunes = false;
      }
    }

    if (preselect && Array.isArray(preselect.file_paths) && preselect.file_paths.length) {
      this.plSourceKey = "custom";
      this.plOrderedPaths = [...preselect.file_paths];
      this.plSelectedPaths = new Set(preselect.file_paths);
      const nameInput = document.getElementById("pl-name-input");
      if (nameInput) nameInput.value = preselect.name || "Minha Playlist";
    } else if (!this.plOrderedPaths.length) {
      const firstPl = (this.playlistsWorkspace.playlists || [])[0];
      if (firstPl) {
        this.selectPlaylistSource(firstPl.id, true);
      } else {
        this.selectPlaylistSource("library", true);
      }
    }

    this.renderPlaylistSources();
    this.renderPlaylistTracksList();
    this.setIphoneGuideMode(this.plIphoneGuideMode || "cloud");
  },

  renderPlaylistSources() {
    const box = document.getElementById("pl-source-pills");
    if (!box) return;
    const pls = this.playlistsWorkspace.playlists || [];
    const pills = [
      ...pls.map((p) => ({
        key: p.id,
        label: `${p.name} (${p.track_count})`,
      })),
      {
        key: "library",
        label: `Toda a Biblioteca (${(this.libraryCache || []).length})`,
      },
    ];
    box.innerHTML = pills
      .map(
        (p) =>
          `<button type="button" class="pill-tab${this.plSourceKey === p.key ? " active" : ""}" data-action="pl-select-source" data-pl-src="${this.esc(p.key)}">${this.esc(p.label)}</button>`
      )
      .join("");
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(box, ".pill-tab", !box.classList.contains("glider-ready"));
    }
  },

  selectPlaylistSource(sourceKey, silent = false) {
    this.plSourceKey = sourceKey || "library";
    const nameInput = document.getElementById("pl-name-input");
    if (this.plSourceKey === "library") {
      const allPaths = (this.libraryCache || []).map((t) => t.file_path);
      this.plOrderedPaths = allPaths;
      this.plSelectedPaths = new Set(allPaths);
      if (nameInput && !silent) nameInput.value = "Biblioteca Central Studio";
      else if (nameInput && !nameInput.value.trim()) nameInput.value = "Biblioteca Central Studio";
    } else {
      const pl = (this.playlistsWorkspace.playlists || []).find((x) => x.id === this.plSourceKey);
      if (pl) {
        this.plOrderedPaths = [...(pl.file_paths || [])];
        this.plSelectedPaths = new Set(pl.file_paths || []);
        if (nameInput) nameInput.value = pl.name || "Playlist YouTube";
      }
    }
    this.renderPlaylistSources();
    this.renderPlaylistTracksList();
  },

  filterPlaylistTracks(query) {
    this.plFilterText = (query || "").trim().toLowerCase();
    this.renderPlaylistTracksList();
  },

  togglePlaylistTrack(filePath, checked) {
    if (checked) this.plSelectedPaths.add(filePath);
    else this.plSelectedPaths.delete(filePath);
    this.updatePlaylistSelectionBadge();
  },

  selectAllPlaylistTracks(checked) {
    const byPath = new Map((this.libraryCache || []).map((t) => [t.file_path, t]));
    this.plOrderedPaths.forEach((fp) => {
      const t = byPath.get(fp);
      if (!t) return;
      const q = this.plFilterText;
      const ok =
        !q ||
        (t.title || "").toLowerCase().includes(q) ||
        (t.artist || "").toLowerCase().includes(q) ||
        (t.album || "").toLowerCase().includes(q);
      if (ok) {
        if (checked) this.plSelectedPaths.add(fp);
        else this.plSelectedPaths.delete(fp);
      }
    });
    this.renderPlaylistTracksList();
  },

  movePlaylistTrack(idx, delta) {
    const target = idx + delta;
    if (target < 0 || target >= this.plOrderedPaths.length) return;
    const arr = this.plOrderedPaths;
    const [moved] = arr.splice(idx, 1);
    arr.splice(target, 0, moved);
    this.renderPlaylistTracksList();
  },

  updatePlaylistSelectionBadge() {
    const badge = document.getElementById("pl-selected-count");
    const count = this.plOrderedPaths.filter((fp) => this.plSelectedPaths.has(fp)).length;
    if (badge) {
      badge.textContent = `${count} de ${this.plOrderedPaths.length} faixa(s) selecionada(s)`;
    }
  },

  renderPlaylistTracksList() {
    const box = document.getElementById("pl-tracks-list");
    if (!box) return;
    const byPath = new Map((this.libraryCache || []).map((t) => [t.file_path, t]));
    const q = this.plFilterText;

    const rows = this.plOrderedPaths
      .map((fp, idx) => ({ fp, idx, track: byPath.get(fp) }))
      .filter((row) => {
        if (!row.track) return false;
        if (!q) return true;
        return (
          (row.track.title || "").toLowerCase().includes(q) ||
          (row.track.artist || "").toLowerCase().includes(q) ||
          (row.track.album || "").toLowerCase().includes(q)
        );
      });

    this.updatePlaylistSelectionBadge();

    if (!rows.length) {
      box.innerHTML = `<div class="mgr-empty-state"><strong>Nenhuma faixa nesta lista</strong><p class="muted-sm">Baixe uma playlist na aba Início &amp; Fila ou limpe o filtro de busca.</p></div>`;
      return;
    }

    this.clearScopeRefs("playlists");
    box.innerHTML = rows
      .map(({ fp, idx, track }) => {
        const refId = this.registerItemRef({ file_path: fp }, "playlists");
        const checked = this.plSelectedPaths.has(fp);
        const dur = track.duration_sec > 0 ? this.fmtSec(track.duration_sec) : "--:--";
        const art = track.cover_url
          ? `<img src="${this.esc(track.cover_url)}" alt="" loading="lazy" />`
          : ICONS.music;
        return `
        <div class="pl-track-row${checked ? " is-checked" : ""}">
          <label class="pl-track-check">
            <input type="checkbox" class="pl-track-chk" ${checked ? "checked" : ""} data-pl-check="${refId}" aria-label="Incluir ${this.esc(track.title)} na playlist" />
            <span class="pl-track-num">${String(idx + 1).padStart(2, "0")}</span>
            <div class="pl-track-art" data-cover-tilt="14">${art}</div>
            <div class="pl-track-meta">
              <strong>${this.esc(track.title)}</strong>
              <span class="muted-sm">${this.esc(track.artist)} • ${this.esc(track.album || "Singles")}</span>
            </div>
          </label>
          <div class="pl-track-actions">
            <span class="pl-track-dur">${this.esc(dur)}</span>
            <button type="button" class="btn btn-xs btn-subtle" data-action="pl-move-up" data-idx="${idx}" title="Subir na playlist" aria-label="Subir faixa ${idx + 1}">↑</button>
            <button type="button" class="btn btn-xs btn-subtle" data-action="pl-move-down" data-idx="${idx}" title="Descer na playlist" aria-label="Descer faixa ${idx + 1}">↓</button>
          </div>
        </div>`;
      })
      .join("");
  },

  setIphoneGuideMode(mode) {
    const nextMode = mode === "usb" ? "usb" : "cloud";
    const changed = this.plIphoneGuideMode !== nextMode;
    this.plIphoneGuideMode = nextMode;
    document.querySelectorAll("#pl-guide-tabs .pill-tab").forEach((b) => {
      const act = b.dataset.guide === this.plIphoneGuideMode;
      b.classList.toggle("active", act);
      b.setAttribute("aria-selected", act ? "true" : "false");
    });
    const cloudEl = document.getElementById("pl-guide-cloud");
    const usbEl = document.getElementById("pl-guide-usb");
    if (cloudEl) cloudEl.classList.toggle("hidden", this.plIphoneGuideMode !== "cloud");
    if (usbEl) usbEl.classList.toggle("hidden", this.plIphoneGuideMode !== "usb");
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(document.getElementById("pl-guide-tabs"), ".pill-tab", !changed);
      if (changed) {
        window.StudioMotion.animateSubPanelEnter(this.plIphoneGuideMode === "cloud" ? cloudEl : usbEl);
      }
    }
  },

  _buildBrowserPlaylistText(name, tracks, format) {
    const clean = (s) => String(s || "").replace(/[\r\n]+/g, " ").trim();
    if (format === "pls") {
      const lines = ["[playlist]", `X-PlaylistName=${clean(name)}`];
      tracks.forEach((t, i) => {
        lines.push(`File${i + 1}=${clean(t.file_path)}`);
        lines.push(`Title${i + 1}=${clean(t.artist)} - ${clean(t.title)}`);
        lines.push(`Length${i + 1}=${t.duration_sec > 0 ? Math.round(t.duration_sec) : -1}`);
      });
      lines.push(`NumberOfEntries=${tracks.length}`, "Version=2");
      return lines.join("\n") + "\n";
    }
    if (format === "xml") {
      const escXml = (s) =>
        clean(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
      const itemsXml = tracks
        .map(
          (t, i) =>
            `    <key>${i + 1}</key><dict><key>Track ID</key><integer>${i + 1}</integer><key>Name</key><string>${escXml(t.title)}</string><key>Artist</key><string>${escXml(t.artist)}</string><key>Album</key><string>${escXml(t.album || "Singles")}</string><key>Location</key><string>file://localhost/${encodeURI(clean(t.file_path).replace(/\\/g, "/"))}</string></dict>`
        )
        .join("\n");
      const refsXml = tracks
        .map((_, i) => `        <dict><key>Track ID</key><integer>${i + 1}</integer></dict>`)
        .join("\n");
      return `<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple Computer//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0">\n<dict>\n  <key>Tracks</key>\n  <dict>\n${itemsXml}\n  </dict>\n  <key>Playlists</key>\n  <array>\n    <dict>\n      <key>Name</key><string>${escXml(name)}</string>\n      <key>Playlist Items</key>\n      <array>\n${refsXml}\n      </array>\n    </dict>\n  </array>\n</dict>\n</plist>\n`;
    }
    const lines = ["#EXTM3U", `#PLAYLIST:${clean(name)}`];
    tracks.forEach((t) => {
      const dur = t.duration_sec > 0 ? Math.round(t.duration_sec) : -1;
      lines.push(`#EXTINF:${dur},${clean(t.artist)} - ${clean(t.title)}`);
      lines.push(clean(t.file_path));
    });
    return lines.join("\n") + "\n";
  },

  async exportCustomPlaylist(format = "m3u8") {
    const nameEl = document.getElementById("pl-name-input");
    const name = (nameEl && nameEl.value.trim()) || "Playlist Central Studio";
    const selectedPaths = this.plOrderedPaths.filter((fp) => this.plSelectedPaths.has(fp));
    if (!selectedPaths.length) {
      this.showToast("Selecione pelo menos uma música para gerar a playlist.", "warning");
      return;
    }

    const res = await this.api("export_custom_playlist", {
      name,
      format,
      file_paths: selectedPaths,
      copy_to_itunes: Boolean(this.plCopyToItunes),
    });

    if (res && res.web_fallback) {
      const byPath = new Map((this.libraryCache || []).map((t) => [t.file_path, t]));
      const tracks = selectedPaths.map((fp) => byPath.get(fp)).filter(Boolean);
      const content = this._buildBrowserPlaylistText(name, tracks, format);
      const mime = format === "xml" ? "application/xml" : "audio/x-mpegurl";
      const blob = new Blob([content], { type: `${mime};charset=utf-8` });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "playlist";
      a.href = url;
      a.download = `${slug}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      this.showToast(`Arquivo ${a.download} gerado com ${tracks.length} faixa(s)!`, "success");
      return;
    }

    if (res && res.ok) {
      const outLbl = document.getElementById("pl-export-feedback");
      if (outLbl) {
        outLbl.textContent = `Salvo em: ${res.file_path}`;
        outLbl.classList.remove("hidden");
      }
    } else if (res && res.error) {
      this.showToast(res.error, "error");
    }
  },

  async openPlaylistsFolder() {
    await this.api("open_playlists_folder");
  },
};
