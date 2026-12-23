/* Central Studio — Frontend Controller Principal (CSP-Safe) */
/* Constantes, Áudio WebAudio e Modais carregados de ui/modules/*.js */

const App = {
  state: null,
  activeView: "home",
  activeManagerSub: "inbox",
  queueCategory: "Todos",
  queueStage: "pending",
  multiUrlExpanded: false,
  extraUrlSlots: ["", ""],
  syncedLyrics: [],
  plainLyrics: [],
  audioCtx: null,
  analyser: null,
  spectrumRafId: null,
  editorDirty: false,
  drawerMode: "queue",
  editingTrackPath: null,
  libraryCache: [],
  libFilter: "all",
  libGenreFilter: "",
  libArtistFilter: "",
  libSort: "recent",
  libViewMode: "grid",
  libRenderLimit: 120,
  libShowArtistsView: false,
  selectedArtistGalleryName: "",
  artistPhotosCache: {},
  _artistPhotosRequested: new Set(),
  selectedLibraryPaths: new Set(),
  stagingProposals: [],
  duplicatesData: { groups: [], counts: {} },
  dupFilter: "all",
  builderTracks: [],
  builderHasCustomCover: false,
  curationData: { counts: {}, items: [] },
  activeCurationFilter: "all",
  dismissedSummaryId: null,
  lastBannerSignature: "",
  lastQueueSignature: "",
  wasProcessing: false,
  viewScrollTop: { home: 0, library: 0, playlists: 0, manager: 0, settings: 0 },
  navHistory: [{ view: "home", sub: "pending" }],
  navHistoryIdx: 0,
  _librarySearchTimer: null,
  _confirmCallback: null,
  _actionItems: new Map(),
  _actionScopes: new Map(),
  _actionSeq: 0,
  _pollInFlight: false,
  _pollTimer: null,
  _lastApiErrorToastTs: 0,
  _tiltRafId: null,
  _settingsInitialized: false,

  async api(method, ...args) {
    if (window.pywebview) {
      if (window.pywebview.api && typeof window.pywebview.api[method] === "function") {
        try {
          return await window.pywebview.api[method](...args);
        } catch (err) {
          const now = Date.now();
          if (method !== "get_snapshot" && now - this._lastApiErrorToastTs > 6000) {
            this._lastApiErrorToastTs = now;
            this.showToast(`Falha ao executar (${method}). Tente novamente ou abra Ajustes → Diagnóstico do Sistema.`, "error");
          }
          return null;
        }
      }
      return method === "get_snapshot" ? this.state : null;
    }
    try {
      const resp = await fetch("/api/rpc", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method, args }),
      });
      if (!resp.ok) return method === "get_snapshot" ? this.state : null;
      return await resp.json();
    } catch (_err) {
      if (method === "get_snapshot") {
        return this.state;
      }
      const now = Date.now();
      if (now - this._lastApiErrorToastTs > 6000) {
        this._lastApiErrorToastTs = now;
        this.showToast(`Servidor ocupado ao executar (${method}). Tente novamente em instantes.`, "warning");
      }
      return null;
    }
  },

  init() {
    this.loadFontsDeferred();
    this.buildSettingsCheckboxes();
    this.bindStaticControls();
    this.bindDelegatedEvents();
    this.bindCoverTilt3D();
    if (window.StudioA11y) {
      window.StudioA11y.bindTablistKeyboard(document);
    }
    this.setupAudioEngine();
    this.bindShortcuts();
    this.bindViewportScroll();
    if (window.StudioMotion) {
      window.StudioMotion.init();
    }
    this.updateHistoryButtons();
    this.updateBreadcrumb();
    this.loadLibrary(false);

    const scheduleNextPoll = () => {
      if (this._pollTimer) clearTimeout(this._pollTimer);
      const isDownloading = !!(this.state && this.state.is_processing && !this.state.is_paused);
      const isBusy = !!(this.state && (this.state.is_processing || this.state.is_analyzing));
      const delayMs = isDownloading ? 260 : isBusy ? 800 : 2200;
      this._pollTimer = setTimeout(runPollCycle, delayMs);
    };

    const runPollCycle = async () => {
      if (document.hidden || this._pollInFlight) {
        scheduleNextPoll();
        return;
      }
      this._pollInFlight = true;
      try {
        await this.pollSnapshot(false);
      } finally {
        this._pollInFlight = false;
        scheduleNextPoll();
      }
    };

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && !this._pollInFlight) {
        this.pollSnapshot(false);
      }
    });

    const startPolling = async () => {
      this._pollInFlight = true;
      try {
        await this.pollSnapshot(true);
      } finally {
        this._pollInFlight = false;
      }
      scheduleNextPoll();
    };

    window.addEventListener("pywebviewready", () => {
      this.pollSnapshot(true);
    });

    startPolling();
  },

  loadFontsDeferred() {
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      return;
    }
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:ital,wght@0,400;0,500;0,600;0,700;0,800;1,400;1,500;1,600;1,700&display=swap";
    document.head.appendChild(link);
  },

  clearScopeRefs(scope) {
    const ids = this._actionScopes.get(scope);
    if (!ids) return;
    ids.forEach((id) => this._actionItems.delete(id));
    ids.clear();
  },

  registerItemRef(payload, scope = "global") {
    if (scope === "global" && this._actionItems.size > 4000) {
      let n = 0;
      for (const k of this._actionItems.keys()) {
        this._actionItems.delete(k);
        if (++n >= 1000) break;
      }
    }
    const id = `ref_${++this._actionSeq}`;
    this._actionItems.set(id, payload);
    if (!this._actionScopes.has(scope)) {
      this._actionScopes.set(scope, new Set());
    }
    this._actionScopes.get(scope).add(id);
    return id;
  },

  bindCoverTilt3D() {
    if (window.StudioMotion && typeof window.StudioMotion.bindCoverTiltEngine === "function") {
      window.StudioMotion.bindCoverTiltEngine();
    }
  },

  buildSettingsCheckboxes() {
    const box = document.getElementById("cfg-checks-container");
    box.innerHTML = DSP_SWITCH_DEFS.map(
      ([key, label, isAdvanced]) => `
      <label class="check-item ${isAdvanced ? "advanced-only" : ""}">
        <input type="checkbox" id="chk-${key}" data-setting="${key}" />
        <span>${this.esc(label)}</span>
      </label>`
    ).join("");
  },

  bindStaticControls() {
    const omnibox = document.getElementById("omnibox-input");
    omnibox.addEventListener("focus", () => this.onOmniboxFocus());
    omnibox.addEventListener("keydown", (e) => {
      if (e.key === "Enter") this.submitOmnibox();
    });

    document.getElementById("sidebar-quality-select").addEventListener("change", (e) => {
      this.onQualityChange(e.target.value);
    });
    document.getElementById("queue-filter-input").addEventListener("input", () => {
      this.renderQueue(true);
    });
    document.getElementById("library-search-input").addEventListener("input", () => {
      this.onLibrarySearchInput();
    });
    document.getElementById("lib-filter-genre").addEventListener("change", (e) => {
      this.libGenreFilter = e.target.value;
      this.renderLibraryList();
      this.updateBreadcrumb();
    });
    document.getElementById("lib-filter-artist").addEventListener("change", (e) => {
      this.libArtistFilter = e.target.value;
      this.renderLibraryList();
      this.updateBreadcrumb();
    });
    document.getElementById("lib-sort-select").addEventListener("change", (e) => {
      this.libSort = e.target.value;
      this.renderLibraryList();
    });
    document.getElementById("builder-source-filter").addEventListener("input", () => {
      this.renderBuilderSourceTracks();
    });

    document.getElementById("mgr-auto-mode").addEventListener("change", (e) => {
      this.saveSetting("auto_organize_mode", e.target.value);
    });
    document.getElementById("mgr-template-select").addEventListener("change", (e) => {
      this.onFolderTemplateChange(e.target.value);
    });
    document.getElementById("cfg-complexity").addEventListener("change", (e) => {
      this.saveSetting("ui_complexity", e.target.value);
    });
    const cfgThemeEl = document.getElementById("cfg-theme");
    if (cfgThemeEl) {
      cfgThemeEl.addEventListener("change", (e) => {
        this.changeTheme(e.target.value);
      });
    }
    document.getElementById("cfg-folder").addEventListener("change", (e) => {
      this.saveSetting("download_folder", e.target.value);
    });
    document.getElementById("cfg-workers").addEventListener("change", (e) => {
      this.saveSetting("parallel_workers", parseInt(e.target.value, 10));
    });
    document.getElementById("cfg-dsp-preset").addEventListener("change", (e) => {
      this.saveSetting("dsp_preset", e.target.value);
    });
    document.getElementById("cfg-cookies").addEventListener("change", (e) => {
      this.saveSetting("cookies_file", e.target.value);
    });
    document.getElementById("cfg-proxy").addEventListener("change", (e) => {
      this.saveSetting("proxy_url", e.target.value);
    });
    document.getElementById("ed-crop-anchor").addEventListener("change", (e) => {
      this.saveSetting("cover_crop_anchor", e.target.value);
    });

    document.querySelectorAll(".editor-field").forEach((el) => {
      const evtName = el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input";
      el.addEventListener(evtName, () => this.syncEditor());
    });

    document.getElementById("dock-seek").addEventListener("input", (e) => this.seekAudio(e.target.value));
    document.getElementById("dock-vol").addEventListener("input", (e) => this.setVolume(e.target.value));
    const cmdInp = document.getElementById("cmd-search-input");
    cmdInp.addEventListener("input", (e) => this.filterCommands(e.target.value));
    cmdInp.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        this.moveCommandSelection(1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        this.moveCommandSelection(-1);
      } else if (e.key === "Enter") {
        e.preventDefault();
        this.execActiveCommand();
      }
    });

    ["low", "mid", "air"].forEach((band) => {
      const slider = document.getElementById(`eq-${band}-slider`);
      if (slider) {
        slider.addEventListener("input", (e) => this.setEqBand(band, parseFloat(e.target.value)));
      }
    });

    const previewCoverBox = document.querySelector("#hero-preview-card .cover-box");
    if (previewCoverBox) {
      previewCoverBox.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        this.cycleCoverAnchor();
      });
    }

    ["cmd-modal", "inspector-modal", "confirm-modal"].forEach((id) => {
      const overlay = document.getElementById(id);
      if (overlay) {
        overlay.addEventListener("click", (e) => {
          if (e.target === overlay) this.closeModals();
        });
      }
    });
  },

  bindDelegatedEvents() {
    document.addEventListener("click", (e) => {
      const target = e.target.closest("[data-action]");
      if (!target) return;
      const action = target.dataset.action;
      this.dispatchAction(action, target);
    });

    document.addEventListener("keydown", (e) => {
      const bottomNav = e.target && e.target.closest ? e.target.closest("#studio-bottom-nav") : null;
      if (bottomNav && (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "Home" || e.key === "End")) {
        const items = Array.from(bottomNav.querySelectorAll(".mobile-nav-item"));
        const idx = items.indexOf(e.target.closest(".mobile-nav-item"));
        if (idx >= 0 && items.length) {
          e.preventDefault();
          let nextIdx = idx;
          if (e.key === "ArrowRight") nextIdx = (idx + 1) % items.length;
          else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + items.length) % items.length;
          else if (e.key === "Home") nextIdx = 0;
          else if (e.key === "End") nextIdx = items.length - 1;
          items[nextIdx].focus();
        }
        return;
      }
      if (e.key !== "Enter" && e.key !== " ") return;
      const target = e.target.closest('[role="button"][data-action]');
      if (!target) return;
      e.preventDefault();
      this.dispatchAction(target.dataset.action, target);
    });

    document.addEventListener("change", (e) => {
      const el = e.target;
      if (el.dataset && el.dataset.setting) {
        this.toggleSetting(el.dataset.setting, el.checked);
        return;
      }
      if (el.dataset && el.dataset.queueCheck) {
        const item = this._actionItems.get(el.dataset.queueCheck);
        if (item) this.queueSelect("single", item.item_id, el.checked);
        return;
      }
      if (el.dataset && el.dataset.libCheck) {
        const item = this._actionItems.get(el.dataset.libCheck);
        if (item) this.toggleLibraryCardSelect(item.file_path, el.checked);
        return;
      }
      if (el.dataset && el.dataset.stgField) {
        const idx = parseInt(el.dataset.stgIdx, 10);
        this.updateStagingField(idx, el.dataset.stgField, el.value);
        return;
      }
      if (el.dataset && el.dataset.plCheck) {
        const item = this._actionItems.get(el.dataset.plCheck);
        if (item && typeof this.togglePlaylistTrack === "function") {
          this.togglePlaylistTrack(item.file_path, el.checked);
        }
        return;
      }
      if (el.id === "pl-chk-itunes-copy") {
        this.plCopyToItunes = !!el.checked;
      }
    });

    document.addEventListener("input", (e) => {
      const el = e.target;
      if (el.id === "pl-search-input" && typeof this.filterPlaylistTracks === "function") {
        this.filterPlaylistTracks(el.value);
      } else if (el.dataset && el.dataset.extraUrlIdx !== undefined) {
        this.extraUrlSlots[parseInt(el.dataset.extraUrlIdx, 10)] = el.value;
      } else if (el.dataset && el.dataset.stgField && el.tagName === "INPUT") {
        const idx = parseInt(el.dataset.stgIdx, 10);
        this.updateStagingField(idx, el.dataset.stgField, el.value);
      } else if (el.dataset && el.dataset.builderTitleIdx !== undefined) {
        const idx = parseInt(el.dataset.builderTitleIdx, 10);
        if (this.builderTracks[idx]) this.builderTracks[idx].new_title = el.value;
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && e.target.dataset && e.target.dataset.extraUrlIdx !== undefined) {
        this.submitOmnibox();
      }
    });
  },

  dispatchAction(action, target) {
    const refId = target.dataset.ref;
    const item = refId ? this._actionItems.get(refId) : null;

    switch (action) {
      case "switch-view":
        this.switchView(target.dataset.view);
        if (target.dataset.libScope) {
          this.setLibraryFilter(target.dataset.libScope);
        }
        break;
      case "nav-back": this.navigateHistory(-1); break;
      case "nav-forward": this.navigateHistory(1); break;
      case "breadcrumb-parent": this.onBreadcrumbParentClick(); break;
      case "scroll-to-top": this.scrollViewportToTop(); break;
      case "cycle-theme": this.cycleTheme(); break;
      case "toggle-clipboard-watch": this.toggleClipboardWatch(); break;
      case "toggle-dock-lyrics": this.toggleDockLyrics(); break;
      case "toggle-dock-eq": this.toggleDockEq(); break;
      case "apply-eq-preset": this.applyEqPreset(target.dataset.preset); break;
      case "seek-lyric-line": this.seekLyricLine(parseFloat(target.dataset.timeMs || "0")); break;
      case "close-mini-player":
        if (typeof this.closeMiniPlayer === "function") this.closeMiniPlayer();
        break;
      case "set-download-mode": this.setDownloadMode(target.dataset.mode); break;
      case "open-cmd-palette": this.openCommandPalette(); break;
      case "open-library-folder": this.openLibraryFolder(); break;
      case "toggle-multi-url": this.toggleMultiUrlDrawer(); break;
      case "paste-omnibox": this.pasteToOmnibox(); break;
      case "submit-omnibox": this.submitOmnibox(); break;
      case "add-extra-url": this.addExtraUrlSlot(); break;
      case "clear-extra-urls": this.clearExtraUrlSlots(); break;
      case "remove-extra-url": this.removeExtraUrlSlot(parseInt(target.dataset.idx, 10)); break;
      case "dismiss-summary": this.dismissBatchSummary(); break;
      case "set-queue-stage": this.setQueueStage(target.dataset.stage); break;
      case "focus-omnibox": document.getElementById("omnibox-input").focus(); break;
      case "pick-cd-folder": this.pickCdFolder(); break;
      case "pick-custom-cover": this.pickCustomCover(); break;
      case "fetch-official-tags": this.fetchOfficialTags(); break;
      case "fetch-lyrics": this.fetchLyrics(); break;
      case "open-drawer": this.toggleDrawer(true, "queue"); break;
      case "close-drawer": this.toggleDrawer(false); break;
      case "set-queue-cat": this.setQueueCategory(target.dataset.cat); break;
      case "retry-failed": this.retryFailedItems(); break;
      case "queue-select-all": this.queueSelect("all", "", true); break;
      case "queue-select-new": this.queueSelect("only_new"); break;
      case "queue-select-none": this.queueSelect("all", "", false); break;
      case "queue-clear":
        this.openConfirmModal(
          "Limpar fila de download",
          "Deseja remover todos os itens pendentes da fila atual?",
          "Limpar Fila",
          () => this.queueSelect("clear")
        );
        break;
      case "clear-session-completed": this.clearSessionCompleted(); break;
      case "open-album-builder-selected": this.openAlbumBuilderWithSelected(); break;
      case "set-lib-filter": this.setLibraryFilter(target.dataset.filter); break;
      case "open-artist-detail":
        if (item) this.openArtistDetail(item.artist);
        break;
      case "back-to-artists":
        this.selectedArtistGalleryName = "";
        this.renderLibraryList();
        this.updateBreadcrumb();
        break;
      case "play-artist-tracks":
        if (item && item.first_path) this.playTrack(item.first_path, item.first_title || "", item.artist || "");
        break;
      case "send-artist-to-playlists":
        if (item && item.artist) {
          const paths = (this.libraryCache || [])
            .filter((t) => (t.album_artist || t.artist || "").toLowerCase() === item.artist.toLowerCase())
            .map((t) => t.file_path);
          this.switchView("playlists", { resetScroll: true });
          if (typeof this.initPlaylistsView === "function") {
            this.initPlaylistsView({ name: item.artist, file_paths: paths });
          }
        }
        break;
      case "pl-select-source":
        if (typeof this.selectPlaylistSource === "function") this.selectPlaylistSource(target.dataset.plSrc);
        break;
      case "pl-select-all":
        if (typeof this.selectAllPlaylistTracks === "function") this.selectAllPlaylistTracks(true);
        break;
      case "pl-select-none":
        if (typeof this.selectAllPlaylistTracks === "function") this.selectAllPlaylistTracks(false);
        break;
      case "pl-export":
        if (typeof this.exportCustomPlaylist === "function") this.exportCustomPlaylist(target.dataset.plFmt || "m3u8");
        break;
      case "pl-open-folder":
        if (typeof this.openPlaylistsFolder === "function") this.openPlaylistsFolder();
        break;
      case "pl-guide-mode":
        if (typeof this.setIphoneGuideMode === "function") this.setIphoneGuideMode(target.dataset.guide);
        break;
      case "pl-move-up":
        if (typeof this.movePlaylistTrack === "function") this.movePlaylistTrack(parseInt(target.dataset.idx, 10), -1);
        break;
      case "pl-move-down":
        if (typeof this.movePlaylistTrack === "function") this.movePlaylistTrack(parseInt(target.dataset.idx, 10), 1);
        break;
      case "set-lib-view-mode": this.setLibraryViewMode(target.dataset.mode); break;
      case "load-more-library":
        this.libRenderLimit += 120;
        this.renderLibraryList();
        break;
      case "lib-batch-enrich": this.batchEnrichSelectedTracks(false); break;
      case "lib-batch-organize": this.batchEnrichSelectedTracks(true); break;
      case "lib-clear-selection": this.clearLibrarySelection(); break;
      case "edit-tags":
      case "edit-lib-track":
        if (item) this.openLibraryTrackEditor(item.file_path);
        break;
      case "sync-library": this.syncLibraryNow(); break;
      case "open-deduplicator": this.openDeduplicatorModal(); break;
      case "export-catalog": this.exportCatalog(); break;
      case "export-playlist-m3u":
        if (typeof this.exportFilteredPlaylist === "function") this.exportFilteredPlaylist("m3u");
        break;
      case "export-playlist-pls":
        if (typeof this.exportFilteredPlaylist === "function") this.exportFilteredPlaylist("pls");
        break;
      case "switch-mgr-tab": this.switchManagerTab(target.dataset.sub); break;
      case "import-legacy-downloads": this.importLegacyDownloads(); break;
      case "scan-staging": this.scanStagingInbox(true); break;
      case "scan-staging-local": this.scanStagingInbox(false); break;
      case "apply-staging": this.applyStagingProposals(); break;
      case "stg-autocomplete": this.autocompleteStagingItem(parseInt(target.dataset.stgIdx, 10)); break;
      case "stg-fetch-lyrics": this.fetchStagingLyrics(parseInt(target.dataset.stgIdx, 10)); break;
      case "stg-apply-one": this.applySingleStagingProposal(parseInt(target.dataset.stgIdx, 10)); break;
      case "load-duplicates": this.loadDuplicatesAndVersions(); break;
      case "set-dup-filter": this.setDuplicateFilter(target.dataset.filter); break;
      case "mark-version-distinct":
        if (item) this.markVersionDistinct(item.file_path);
        break;
      case "drawer-pick-cover": this.pickEditingTrackCover(); break;
      case "drawer-autocomplete": this.autocompleteEditingTrack(); break;
      case "drawer-fetch-lyrics": this.fetchEditingTrackLyrics(); break;
      case "drawer-play-track": this.playEditingTrack(); break;
      case "drawer-save-track": this.saveEditingTrackMetadata(); break;
      case "builder-add-filtered": this.addAllFilteredToBuilder(); break;
      case "builder-clear": this.clearAlbumBuilder(); break;
      case "pick-builder-cover": this.pickBuilderCover(); break;
      case "submit-custom-album": this.submitCustomAlbum(); break;
      case "fix-curation-selected": this.fixSelectedCurationItems(); break;
      case "reorganize-library": this.reorganizeWholeLibrary(); break;
      case "pick-download-folder": this.pickDownloadFolder(); break;
      case "pick-cookies-file": this.pickCookiesFile(); break;
      case "open-system-diagnostics": this.openSystemDiagnostics(); break;
      case "export-diagnostics-bundle": this.exportDiagnosticsBundle(); break;
      case "check-updates": this.checkForUpdates(); break;
      case "toggle-audio-play": this.toggleAudioPlay(); break;
      case "toggle-audio-mute":
        if (typeof this.toggleAudioMute === "function") this.toggleAudioMute();
        break;
      case "pulse-spectrum-stage":
        if (typeof this.triggerSpectrumImpulse === "function") this.triggerSpectrumImpulse();
        if (typeof this.toggleDockEq === "function") this.toggleDockEq();
        break;
      case "play-prev-track": this.playAdjacentTrack(-1); break;
      case "play-next-track": this.playAdjacentTrack(1); break;
      case "jump-to-playing-track": this.jumpToPlayingTrack(); break;
      case "pause-resume-queue": this.pauseResumeQueue(); break;
      case "cancel-queue": this.cancelQueue(); break;
      case "start-queue": this.startQueue(); break;
      case "toggle-item-pause":
        if (item) this.toggleItemPause(item.item_id);
        break;
      case "toggle-item-media-type":
        if (item) this.toggleItemMediaType(item.item_id);
        break;
      case "close-modals": this.closeModals(); break;
      case "confirm-modal-accept":
        if (typeof this._confirmCallback === "function") {
          const fn = this._confirmCallback;
          this.closeModals();
          fn();
        }
        break;
      case "exec-command":
        this.execCommand(parseInt(target.dataset.cmdIdx, 10));
        break;
      case "builder-move-up":
        this.moveBuilderTrack(parseInt(target.dataset.idx, 10), -1);
        break;
      case "builder-move-down":
        this.moveBuilderTrack(parseInt(target.dataset.idx, 10), 1);
        break;
      case "set-curation-filter":
        this.setCurationFilter(target.dataset.filter);
        break;
      case "retry-item":
        if (item) this.retryQueueItem(item.item_id);
        break;
      case "edit-queue-item":
        if (item) this.editQueueItem(item.item_id);
        break;
      case "play-track":
        if (item) this.playTrack(item.file_path, item.title, item.artist);
        break;
      case "open-folder":
        if (item) this.openFolderPath(item.folder_path || item.file_path);
        break;
      case "inspect-track":
        if (item) this.inspectTrack(item.file_path);
        break;
      case "open-spectrogram":
        if (item) this.openSpectrogram(item.file_path);
        break;
      case "reveal-track":
        if (item) this.revealTrackInFolder(item.file_path);
        break;
      case "delete-track":
        if (item) {
          this.openConfirmModal(
            "Excluir faixa da biblioteca",
            `Tem certeza que deseja apagar permanentemente "${item.title}" do disco e do catálogo?`,
            "Excluir Arquivo",
            () => this.deleteLibraryTrack(item.file_path)
          );
        }
        break;
      case "builder-add-track":
        if (item) this.addTrackByPathToBuilder(item.file_path);
        break;
      case "builder-remove":
        this.removeBuilderTrack(parseInt(target.dataset.idx, 10));
        break;
      default:
        break;
    }
  },

  async pollSnapshot(initial = false) {
    const snap = await this.api("get_snapshot");
    if (!snap) return;
    this.applyServerSnapshot(snap, initial);
  },

  applyServerSnapshot(snap, initial = false) {
    if (!snap) return;
    this.state = snap;

    (snap.toasts || []).forEach((t) => this.showToast(t.message, t.kind));

    document.documentElement.setAttribute("data-theme", "alabaster");
    const metaTheme = document.getElementById("meta-theme-color");
    if (metaTheme) {
      metaTheme.setAttribute("content", "#F4F7F5");
    }
    const libCnt = snap.library_count || 0;
    const navLibCount = document.getElementById("nav-lib-count");
    if (navLibCount) navLibCount.textContent = libCnt;
    const mobLibCount = document.getElementById("mob-lib-count");
    if (mobLibCount) mobLibCount.textContent = libCnt;
    const queuePendingCnt = snap.collection && Array.isArray(snap.collection.items)
      ? snap.collection.items.filter((it) => it.state !== "done").length
      : 0;
    const navQueueBadge = document.getElementById("nav-queue-count");
    const mobQueueBadge = document.getElementById("mob-queue-count");
    if (navQueueBadge) {
      navQueueBadge.textContent = String(queuePendingCnt);
      navQueueBadge.classList.toggle("hidden", queuePendingCnt <= 0);
      navQueueBadge.classList.toggle("is-pulsing", !!snap.is_processing);
    }
    if (mobQueueBadge) {
      mobQueueBadge.textContent = String(queuePendingCnt);
      mobQueueBadge.classList.toggle("hidden", queuePendingCnt <= 0);
    }
    const clipPill = document.getElementById("topbar-clip-pill");
    if (clipPill) {
      clipPill.classList.toggle("hidden", !(snap.settings && snap.settings.clipboard_watch));
    }
    const mgrBadge = document.getElementById("nav-mgr-badge");
    const mobMgrBadge = document.getElementById("mob-mgr-badge");
    const revCnt = snap.pending_review_count || 0;
    if (mgrBadge) {
      mgrBadge.textContent = String(revCnt);
      mgrBadge.classList.toggle("hidden", revCnt <= 0);
    }
    if (mobMgrBadge) {
      mobMgrBadge.textContent = String(revCnt);
      mobMgrBadge.classList.toggle("hidden", revCnt <= 0);
    }
    const activeFldLbl = document.getElementById("mgr-active-folder-lbl");
    if (activeFldLbl && snap.settings && snap.settings.download_folder) {
      activeFldLbl.textContent = snap.settings.download_folder;
    }
    const legBanner = document.getElementById("legacy-import-banner");
    if (legBanner) {
      const leg = snap.legacy_downloads || {};
      if (leg.has_legacy && leg.file_count > 0) {
        legBanner.classList.remove("hidden");
        document.getElementById("legacy-import-title").textContent = `${leg.file_count} música(s) encontrada(s) na pasta antiga Downloads\\CentralDeMusica`;
      } else {
        legBanner.classList.add("hidden");
      }
    }

    const badgeEl = document.getElementById("topbar-badge");
    if (badgeEl) {
      badgeEl.textContent = snap.status.badge || "PRONTO";
      badgeEl.className = "status-pill";
      if (snap.status.kind === "success") badgeEl.classList.add("is-success");
      else if (snap.status.kind === "warning") badgeEl.classList.add("is-warning");
      else if (snap.status.kind === "error") badgeEl.classList.add("is-error");
    }

    const dockStatusEl = document.getElementById("dock-status-text");
    const qmDock = (snap && snap.queue_metrics) || {};
    const dockItemsCount = (snap && snap.collection && snap.collection.items ? snap.collection.items.length : 0);
    const dockDoneCount = qmDock.done_count ?? qmDock.doneCount ?? 0;
    const dockSpeedLabel = qmDock.speed_label ?? qmDock.speedLabel ?? this.formatSpeedBps(qmDock.speed_bps ?? qmDock.speedBps ?? 0);
    const dockEtaLabel = qmDock.eta_label ?? qmDock.etaLabel ?? "--:--";
    if (snap.is_processing && dockItemsCount > 0) {
      dockStatusEl.textContent = snap.is_paused
        ? `Fila pausada · ${dockDoneCount}/${dockItemsCount}`
        : `${Math.min(dockDoneCount + 1, dockItemsCount)}/${dockItemsCount} · ${dockSpeedLabel} · ETA ${dockEtaLabel}`;
    } else {
      dockStatusEl.textContent = snap.status.text || "";
    }
    const pct = Math.round((snap.status.progress || 0) * 100);
    document.getElementById("dock-status-pct").textContent = `${pct}%`;
    const fillEl = document.getElementById("dock-progress-fill");
    fillEl.style.width = `${pct}%`;
    fillEl.classList.toggle("is-done", !snap.is_processing && snap.status.kind === "success" && pct >= 100);
    fillEl.classList.toggle("is-error", !snap.is_processing && snap.status.kind === "error");
    fillEl.classList.toggle("is-paused", !!snap.is_paused);

    const pendingSelected = snap.collection
      ? snap.collection.items.filter((i) => i.selected && i.state !== "done").length
      : 0;
    const dispatchEl = document.querySelector(".home-queue-dispatch");
    if (dispatchEl) {
      dispatchEl.classList.toggle("is-live", !!(snap.is_processing || pendingSelected > 0));
    }

    const dotEl = document.getElementById("stage-dot-pending");
    if (dotEl) dotEl.classList.toggle("is-pulsing", !!(snap.is_processing && !snap.is_paused));

    const btnAnalyze = document.getElementById("btn-analyze");
    btnAnalyze.disabled = snap.is_analyzing || snap.is_processing;
    btnAnalyze.querySelector("span").textContent = snap.is_analyzing ? "Analisando..." : "Analisar / Buscar";

    const btnPause = document.getElementById("btn-pause-queue");
    const btnCancel = document.getElementById("btn-cancel-queue");
    const btnStart = document.getElementById("btn-start-queue");

    if (snap.is_processing) {
      btnPause.classList.remove("hidden");
      btnCancel.classList.remove("hidden");
      btnPause.textContent = snap.is_paused ? "Retomar" : "Pausar";
      btnStart.disabled = true;
      btnStart.textContent = snap.is_paused ? "Pausado" : "Processando...";
    } else {
      btnPause.classList.add("hidden");
      btnCancel.classList.add("hidden");
      btnStart.disabled = false;
      const ext = this.getSelectedExt(snap.settings);
      btnStart.textContent = pendingSelected > 0 ? `Baixar ${ext} (${pendingSelected})` : `Baixar ${ext}`;
    }

    if ((initial || !this._settingsInitialized) && snap && snap.settings) {
      this.populateSettingsControls(snap);
      this._settingsInitialized = true;
    }

    if (!this.editorDirty && this.drawerMode === "queue") {
      this.populateEditorFields(snap.editor, snap.settings);
    }
    this.applyComplexityLabels(snap.settings.ui_complexity);

    const justFinished = this.wasProcessing && !snap.is_processing;
    this.wasProcessing = !!snap.is_processing;
    if (justFinished && snap.collection) {
      const pendingNow = (snap.collection.items || []).filter((it) => it.state !== "done");
      const doneNow = (snap.collection.items || []).filter((it) => it.state === "done");
      if (pendingNow.length === 0 && doneNow.length > 0) {
        this.setQueueStage("completed");
      }
    }

    this.renderQueueTelemetry(snap);
    this.renderCompletionBanner(snap.last_batch_summary);
    this.renderHomeWorkspace(snap);
  },

  formatSpeedBps(bps) {
    const val = Math.max(0, Number(bps) || 0);
    if (val <= 0) return "0 B/s";
    if (val >= 1024 * 1024) return `${(val / (1024 * 1024)).toFixed(1)} MB/s`;
    if (val >= 1024) return `${Math.round(val / 1024)} KB/s`;
    return `${Math.round(val)} B/s`;
  },

  formatSizeMb(bytes) {
    const val = Math.max(0, Number(bytes) || 0);
    return (val / (1024 * 1024)).toFixed(1);
  },

  formatEtaClock(sec) {
    if (sec === null || sec === undefined || !Number.isFinite(Number(sec)) || Number(sec) < 0) return "--:--";
    const total = Math.max(0, Math.round(Number(sec)));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    if (h > 0) return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  },

  renderQueueTelemetry(snap) {
    const strip = document.getElementById("queue-telemetry-strip");
    if (!strip) return;
    const items = (snap && snap.collection && snap.collection.items) || [];
    if (!items.length) {
      strip.classList.add("hidden");
      return;
    }
    strip.classList.remove("hidden");

    const qm = (snap && snap.queue_metrics) || {};
    const totalItems = items.length;
    const doneCount = typeof (qm.done_count ?? qm.doneCount) === "number"
      ? (qm.done_count ?? qm.doneCount)
      : items.filter((i) => i.state === "done").length;
    const audioCount = typeof (qm.audio_count ?? qm.audioCount) === "number"
      ? (qm.audio_count ?? qm.audioCount)
      : items.filter((i) => i.media_type !== "video").length;
    const videoCount = typeof (qm.video_count ?? qm.videoCount) === "number"
      ? (qm.video_count ?? qm.videoCount)
      : items.filter((i) => i.media_type === "video").length;
    const rawSpeedBps = qm.speed_bps ?? qm.speedBps;
    const speedBps = typeof rawSpeedBps === "number"
      ? rawSpeedBps
      : items.reduce((acc, it) => acc + (it.state === "active" && !it.paused && !snap.is_paused ? (it.speed_bps || 0) : 0), 0);
    const rawDownloadedBytes = qm.downloaded_bytes ?? qm.downloadedBytes;
    const downloadedBytes = typeof rawDownloadedBytes === "number"
      ? rawDownloadedBytes
      : items.reduce((acc, it) => acc + (it.downloaded_bytes || 0), 0);
    const rawTotalBytes = qm.total_bytes ?? qm.totalBytes;
    const totalBytes = typeof rawTotalBytes === "number"
      ? rawTotalBytes
      : items.reduce((acc, it) => acc + (it.total_bytes || 0), 0);
    const rawOverallProgress = qm.overall_progress ?? qm.progress;
    const pct = typeof rawOverallProgress === "number"
      ? Math.round(rawOverallProgress * 100)
      : Math.round((snap.status && snap.status.progress ? snap.status.progress : 0) * 100);
    const rawEtaSec = qm.eta_seconds ?? qm.etaSeconds;
    const rawEtaLabel = qm.eta_label ?? qm.etaLabel;
    const etaStr = rawEtaLabel || (snap.is_processing && !snap.is_paused ? this.formatEtaClock(rawEtaSec) : "--:--");

    const stageEl = document.getElementById("queue-stage-readout");
    const mediaEl = document.getElementById("queue-media-breakdown");
    const speedEl = document.getElementById("queue-speed-readout");
    const etaEl = document.getElementById("queue-eta-readout");
    const bytesEl = document.getElementById("queue-bytes-readout");
    const pctEl = document.getElementById("queue-total-pct");
    const barEl = document.getElementById("queue-total-progressbar");
    const fillEl = document.getElementById("queue-total-progress-fill");
    const pauseBtn = document.getElementById("queue-strip-pause-btn");
    const cancelBtn = document.getElementById("queue-strip-cancel-btn");

    if (stageEl) {
      let stageTxt = "PRONTO";
      let stageCls = "qt-stage-pill";
      if (snap.is_processing && snap.is_paused) {
        stageTxt = "PAUSADO";
        stageCls = "qt-stage-pill is-paused";
      } else if (snap.is_processing) {
        stageTxt = `BAIXANDO · ${Math.min(doneCount + 1, totalItems)}/${totalItems}`;
        stageCls = "qt-stage-pill is-active";
      } else if (doneCount === totalItems && totalItems > 0) {
        stageTxt = "CONCLUÍDO";
        stageCls = "qt-stage-pill is-done";
      }
      stageEl.textContent = stageTxt;
      stageEl.className = stageCls;
    }
    if (mediaEl) {
      mediaEl.textContent = `ÁUDIO ${audioCount} · VÍDEO ${videoCount}`;
    }
    if (speedEl) {
      const rawSpeedLabel = qm.speed_label ?? qm.speedLabel;
      speedEl.textContent = snap.is_paused ? "0 B/s" : (rawSpeedLabel || this.formatSpeedBps(speedBps));
      speedEl.classList.toggle("is-paused", !!snap.is_paused);
    }
    if (etaEl) {
      etaEl.textContent = snap.is_paused ? "PAUSADO" : etaStr;
    }
    if (bytesEl) {
      bytesEl.textContent = `${this.formatSizeMb(downloadedBytes)} / ${this.formatSizeMb(totalBytes)} MB`;
    }
    if (pctEl) {
      pctEl.textContent = `${pct}%`;
    }
    if (barEl) {
      barEl.setAttribute("aria-valuenow", String(pct));
    }
    if (fillEl) {
      fillEl.style.width = `${pct}%`;
      fillEl.classList.toggle("is-paused", !!snap.is_paused);
    }
    if (pauseBtn) {
      pauseBtn.classList.toggle("hidden", !snap.is_processing);
      pauseBtn.textContent = snap.is_paused ? "Retomar fila" : "Pausar fila";
    }
    if (cancelBtn) {
      cancelBtn.classList.toggle("hidden", !snap.is_processing);
    }
  },

  getSelectedExt(s) {
    if (s.download_mode === "video") return "MP4";
    const q = (s.quality || "").toUpperCase();
    if (q.includes("FLAC")) return "FLAC";
    if (q.includes("M4A")) return "M4A";
    if (q.includes("OPUS")) return "OPUS";
    return "MP3";
  },

  populateSettingsControls(snap) {
    const s = snap.settings;
    this.renderQualityDropdown(s.download_mode, s.quality);
    document.getElementById("sw-clipboard").checked = !!s.clipboard_watch;
    document.getElementById("sw-autotag-cd").checked = !!s.auto_watch_external_files;
    document.getElementById("cfg-complexity").value = s.ui_complexity || "Simples";
    const cfgThemeEl = document.getElementById("cfg-theme");
    if (cfgThemeEl) cfgThemeEl.value = "alabaster";
    document.getElementById("cfg-folder").value = s.download_folder || "";
    document.getElementById("cfg-workers").value = String(s.parallel_workers || 2);
    document.getElementById("cfg-cookies").value = s.cookies_file || "";
    document.getElementById("cfg-proxy").value = s.proxy_url || "";

    const dspSel = document.getElementById("cfg-dsp-preset");
    dspSel.innerHTML = (snap.dsp_presets || []).map((p) => `<option value="${this.esc(p)}">${this.esc(p)}</option>`).join("");
    dspSel.value = s.dsp_preset || "Original (Transparente)";

    const tmplSel = document.getElementById("mgr-template-select");
    if (tmplSel && snap.folder_templates) {
      tmplSel.innerHTML = Object.entries(snap.folder_templates)
        .map(([k, lbl]) => `<option value="${this.esc(k)}">${this.esc(lbl)}</option>`)
        .join("");
      tmplSel.value = s.folder_template || "nacional_artista";
      this.updateHierarchyChip(tmplSel.value, snap.folder_templates);
    }
    const autoModeEl = document.getElementById("mgr-auto-mode");
    if (autoModeEl) autoModeEl.value = s.auto_organize_mode || "autopilot";
    const normGenreEl = document.getElementById("mgr-norm-genre");
    if (normGenreEl) normGenreEl.checked = s.normalize_genres !== false;

    DSP_SWITCH_DEFS.forEach(([key]) => {
      const el = document.getElementById(`chk-${key}`);
      if (el) el.checked = !!s[key];
    });
  },

  updateHierarchyChip(templateKey, templatesMap) {
    const chip = document.getElementById("mgr-hierarchy-chip");
    if (!chip) return;
    const map = templatesMap || (this.state && this.state.folder_templates) || {};
    const label = map[templateKey] || "Nacional | Internacional / Artista / Faixa";
    chip.textContent = `PADRÃO ATIVO: ${label} • Instrumentais: Compositor - Música`;
  },

  async onFolderTemplateChange(val) {
    await this.saveSetting("folder_template", val);
    this.updateHierarchyChip(val);
  },

  renderQualityDropdown(mode, selectedVal) {
    const seg = document.getElementById("sidebar-mode-seg");
    document.querySelectorAll("#sidebar-mode-seg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    if (window.StudioMotion && seg) {
      window.StudioMotion.syncContainerGlider(seg, ".seg-btn", !seg.classList.contains("glider-ready"));
    }
    const opts = QUALITY_OPTIONS[mode] || QUALITY_OPTIONS.musica;
    const sel = document.getElementById("sidebar-quality-select");
    const shortLabel = (s) =>
      String(s)
        .replace(" — Máxima Compatibilidade", " · Studio")
        .replace(" (16-bit / 44.1 kHz)", " · 16-bit")
        .replace(" (Apple Hi-Res)", "")
        .replace(" (Transparente)", "");
    sel.innerHTML = opts.map((o) => `<option value="${this.esc(o)}">${this.esc(shortLabel(o))}</option>`).join("");
    sel.value = opts.includes(selectedVal) ? selectedVal : opts[0];
  },

  populateEditorFields(ed, settings) {
    if (!ed) return;
    const setVal = (id, val) => {
      const el = document.getElementById(id);
      if (el && document.activeElement !== el) el.value = val || "";
    };
    setVal("ed-title", ed.title);
    setVal("ed-artist", ed.artist);
    setVal("ed-album-artist", ed.album_artist);
    setVal("ed-album", ed.album);
    setVal("ed-composer", ed.composer);
    setVal("ed-year", ed.year);
    setVal("ed-orig-year", ed.orig_year);
    setVal("ed-origin", ed.origin);
    setVal("ed-genre", ed.genre);
    setVal("ed-isrc", ed.isrc);
    setVal("ed-bpm", ed.bpm);
    setVal("ed-key", ed.key);
    setVal("ed-clip-start", ed.clip_start);
    setVal("ed-clip-end", ed.clip_end);
    setVal("ed-lyrics", ed.synced_lyrics);
    document.getElementById("ed-instrumental").checked = !!ed.is_instrumental;
    document.getElementById("ed-compilation").checked = !!ed.compilation;
    document.getElementById("ed-explicit").checked = !!ed.explicit;
    document.getElementById("ed-crop-anchor").value = settings.cover_crop_anchor || "center";
  },

  applyComplexityLabels(mode) {
    const adv = mode === "Avançado";
    document.querySelectorAll(".advanced-only").forEach((el) => {
      el.classList.toggle("hidden", !adv);
    });
    const map = {
      title: adv ? "Título (TIT2 / ©nam)" : "Título da Música",
      artist: adv ? "Artista da Faixa (TPE1)" : "Artista Principal",
      album_artist: adv ? "Artista do Álbum (TPE2 / aART)" : "Artista do Álbum",
      album: adv ? "Álbum Oficial (TALB / ©alb)" : "Nome do Álbum Oficial",
      composer: adv ? "Compositores (TCOM / ©wrt)" : "Compositores (Banda & Autor)",
      year: adv ? "Data Lançamento (TDRC)" : "Ano / Data",
      orig_year: adv ? "Ano Original (TDOR)" : "Ano Original",
      genre: adv ? "Gênero (TCON)" : "Estilo Musical",
      isrc: adv ? "Código ISRC (TSRC)" : "Código ISRC",
      bpm: adv ? "Tempo BPM (TBPM)" : "Ritmo (BPM)",
      key: adv ? "Tom / Camelot (TKEY)" : "Tom Musical",
    };
    document.querySelectorAll("[data-lbl]").forEach((el) => {
      const k = el.getAttribute("data-lbl");
      if (map[k]) el.textContent = map[k];
    });
  },

  renderCompletionBanner(summary) {
    const banner = document.getElementById("completion-feedback-banner");
    if (!banner) return;

    if (!summary || summary.id === this.dismissedSummaryId) {
      banner.classList.add("hidden");
      this.lastBannerSignature = "";
      return;
    }

    const sig = JSON.stringify(summary);
    if (sig === this.lastBannerSignature && !banner.classList.contains("hidden")) {
      return;
    }
    this.lastBannerSignature = sig;

    const okCount = summary.completed_count || 0;
    const errCount = summary.failed_count || 0;
    const allFailed = okCount === 0 && errCount > 0;
    const hasErrors = okCount > 0 && errCount > 0;

    banner.classList.remove("hidden", "has-errors", "all-failed");
    if (allFailed) banner.classList.add("all-failed");
    else if (hasErrors) banner.classList.add("has-errors");

    const ringEl = document.getElementById("completion-banner-icon");
    ringEl.innerHTML = allFailed || hasErrors
      ? ICONS.alert
      : `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline class="check-stroke" points="20 6 9 17 4 12"/></svg>`;

    const titleEl = document.getElementById("completion-banner-title");
    const timeEl = document.getElementById("completion-banner-time");
    const descEl = document.getElementById("completion-banner-desc");
    const pathRow = document.getElementById("completion-banner-path-row");
    const pathEl = document.getElementById("completion-banner-path");
    const actionsEl = document.getElementById("completion-banner-actions");

    timeEl.textContent = summary.finished_at ? `Concluído às ${summary.finished_at}` : "Concluído";

    if (allFailed) {
      titleEl.textContent = `Não foi possível concluir ${errCount} download(s)`;
      descEl.textContent = "Verifique sua conexão ou tente baixar novamente os itens com erro.";
      pathRow.classList.add("hidden");
    } else if (hasErrors) {
      titleEl.textContent = `${okCount} concluído(s) e ${errCount} falha(s)`;
      const artistsTxt = (summary.artists || []).join(", ");
      descEl.textContent = artistsTxt
        ? `Faixas salvas na pasta de ${artistsTxt}. Você pode tentar novamente os itens com falha.`
        : "Faixas salvas por artista. Você pode tentar novamente os itens com falha.";
      if (summary.last_rel_path) {
        pathEl.textContent = summary.last_rel_path;
        pathRow.classList.remove("hidden");
      } else {
        pathRow.classList.add("hidden");
      }
    } else {
      titleEl.textContent = okCount === 1 ? "Download concluído com sucesso" : `${okCount} downloads concluídos com sucesso`;
      const artistsTxt = (summary.artists || []).join(", ");
      descEl.textContent = artistsTxt
        ? `Organizado automaticamente na pasta de ${artistsTxt} com capa e ficha técnica.`
        : "Organizado automaticamente por artista com capa e ficha técnica.";
      if (summary.last_rel_path) {
        pathEl.textContent = summary.last_rel_path;
        pathRow.classList.remove("hidden");
      } else {
        pathRow.classList.add("hidden");
      }
    }

    const summaryRef = this.registerItemRef({
      file_path: summary.last_file_path || "",
      folder_path: summary.last_dir || "",
      title: summary.last_title || "",
      artist: summary.last_artist || "",
    });
    const btns = [];
    if (okCount > 0 && summary.last_dir) {
      btns.push(
        `<button type="button" class="btn btn-sm btn-subtle" data-action="open-folder" data-ref="${summaryRef}">${ICONS.folder}<span>Abrir Pasta</span></button>`
      );
    }
    if (okCount > 0 && summary.last_file_path) {
      btns.push(
        `<button type="button" class="btn btn-sm btn-success-soft" data-action="play-track" data-ref="${summaryRef}">${ICONS.play}<span>Ouvir</span></button>`
      );
    }
    if (okCount > 0) {
      btns.push(
        `<button type="button" class="btn btn-sm btn-soft" data-action="set-queue-stage" data-stage="completed">Ver Concluídos</button>`
      );
    }
    if (errCount > 0) {
      btns.push(
        `<button type="button" class="btn btn-sm btn-danger-soft" data-action="retry-failed">${ICONS.retry}<span>Tentar falhas novamente</span></button>`
      );
    }
    actionsEl.innerHTML = btns.join("");
  },

  async dismissBatchSummary() {
    if (this.state && this.state.last_batch_summary) {
      this.dismissedSummaryId = this.state.last_batch_summary.id;
    }
    document.getElementById("completion-feedback-banner").classList.add("hidden");
    await this.api("dismiss_batch_summary");
  },

  getCompletedPool(snap) {
    const colItems = (snap && snap.collection && snap.collection.items) || [];
    const sessionCompleted = (snap && snap.session_completed) || [];
    const hasActiveCol = colItems.length > 0;
    const seenPaths = new Set();
    const seenIds = new Set();
    const merged = [];

    const colCover = (snap && snap.collection && snap.collection.cover_b64) || "";
    colItems
      .filter((it) => it.state === "done")
      .forEach((it) => {
        if (it.saved_path) seenPaths.add(it.saved_path);
        seenIds.add(it.item_id);
        merged.push({
          item_id: it.item_id,
          index: it.index,
          title: it.title,
          artist: it.uploader,
          category: it.category,
          file_path: it.saved_path || "",
          rel_path: it.rel_path || "",
          folder_path: it.folder_path || "",
          cover_url: it.cover_url || colCover || "",
          is_instrumental: !!it.is_instrumental,
          composer: it.composer || "",
          format: it.format || "",
          status_text: it.status_text || "Concluído",
          from_collection: true,
        });
      });

    // Quando há uma playlist/fila ativa, o contador de Concluídos reflete APENAS ela
    if (!hasActiveCol) {
      sessionCompleted.forEach((sc) => {
        if (sc.file_path && seenPaths.has(sc.file_path)) return;
        if (sc.item_id && seenIds.has(sc.item_id)) return;
        if (sc.file_path) seenPaths.add(sc.file_path);
        merged.push({
          item_id: sc.item_id || sc.file_path,
          index: merged.length + 1,
          title: sc.title,
          artist: sc.artist,
          category: sc.album || "Concluído",
          file_path: sc.file_path || "",
          rel_path: sc.rel_path || "",
          folder_path: sc.folder_path || "",
          cover_url: sc.cover_url || "",
          is_instrumental: !!sc.is_instrumental,
          composer: sc.composer || "",
          format: sc.format || "",
          status_text: sc.completed_at ? `Salvo às ${sc.completed_at}` : "Concluído",
          from_collection: false,
        });
      });
    }

    return merged;
  },

  renderHomeWorkspace(snap) {
    const col = snap ? snap.collection : null;
    const completedPool = this.getCompletedPool(snap);
    const hasCollection = !!(col && col.items && col.items.length > 0);
    const hasCompleted = completedPool.length > 0;

    const emptyEl = document.getElementById("home-empty-state");
    const workEl = document.getElementById("home-detected-workspace");
    const heroCard = document.getElementById("hero-preview-card");

    const pendingItems = hasCollection ? col.items.filter((it) => it.state !== "done") : [];
    const failedCount = pendingItems.filter((it) => it.state === "error").length;

    const badgePending = document.getElementById("badge-pending-count");
    const badgeCompleted = document.getElementById("badge-completed-count");
    const stageRetryBtn = document.getElementById("btn-stage-retry-failed");
    const stageRetryLbl = document.getElementById("stage-retry-failed-label");
    if (badgePending) badgePending.textContent = String(pendingItems.length);
    if (badgeCompleted) badgeCompleted.textContent = String(completedPool.length);
    if (stageRetryBtn) {
      stageRetryBtn.classList.toggle("hidden", failedCount === 0);
      stageRetryBtn.disabled = !!snap.is_processing;
      if (stageRetryLbl) {
        stageRetryLbl.textContent = `${failedCount} erro${failedCount === 1 ? "" : "s"} · Tentar todos`;
      }
    }

    const mixBanner = document.getElementById("queue-mix-notice");
    const mixText = document.getElementById("queue-mix-notice-text");
    if (mixBanner) {
      const showMix = !!(hasCollection && col.is_mix);
      mixBanner.classList.toggle("hidden", !showMix);
      if (showMix && mixText && col.mix_notice) {
        mixText.textContent = col.mix_notice;
      }
    }

    const retryAllBtn = document.getElementById("btn-retry-failed");
    if (retryAllBtn) retryAllBtn.classList.toggle("hidden", failedCount === 0 || !!snap.is_processing);

    const pendingActions = document.getElementById("queue-pending-actions");
    const completedActions = document.getElementById("queue-completed-actions");
    if (pendingActions) pendingActions.classList.toggle("hidden", this.queueStage === "completed");
    if (completedActions) completedActions.classList.toggle("hidden", this.queueStage !== "completed");

    if (!hasCollection && (this.queueStage === "pending" || !hasCompleted)) {
      emptyEl.classList.remove("hidden");
      workEl.classList.add("hidden");
      this.lastQueueSignature = "";
      return;
    }

    emptyEl.classList.add("hidden");
    workEl.classList.remove("hidden");
    if (heroCard) heroCard.classList.toggle("hidden", !hasCollection);

    if (hasCollection) {
      document.getElementById("preview-title").textContent = col.header_title;
      document.getElementById("preview-subtitle").textContent = col.header_subtitle;
      document.getElementById("preview-sample-path").textContent = `Destino: ${col.sample_path}`;

      const img = document.getElementById("preview-cover-img");
      const ph = document.getElementById("preview-cover-placeholder");
      if (col.cover_b64) {
        if (img.src !== col.cover_b64) img.src = col.cover_b64;
        img.classList.remove("hidden");
        ph.classList.add("hidden");
      } else {
        img.classList.add("hidden");
        ph.classList.remove("hidden");
      }
    }

    this.renderQueue();
  },

  setQueueStage(stageKey) {
    this.queueStage = stageKey === "completed" ? "completed" : "pending";
    document.querySelectorAll("#queue-stage-tabs .stage-tab").forEach((b) => {
      const isAct = b.dataset.stage === this.queueStage;
      b.classList.toggle("active", isAct);
      b.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    if (this.activeView === "home") {
      this.updateBreadcrumb();
    }
    if (this.state) {
      this.renderHomeWorkspace(this.state);
    } else {
      this.renderQueue(true);
    }
  },

  renderQueue(force = false) {
    if (!this.state) return;
    const col = this.state.collection;
    const items = (col && col.items) || [];
    const q = (document.getElementById("queue-filter-input").value || "").trim().toLowerCase();

    const pendingItems = items.filter((it) => it.state !== "done");
    const completedItems = this.getCompletedPool(this.state);

    const activePool = this.queueStage === "completed" ? completedItems : pendingItems;
    const filtered = activePool.filter((it) => {
      const catVal = it.category || "Todos";
      let catOk = this.queueCategory === "Todos" || catVal === this.queueCategory;
      if (this.queueCategory === "Erros") catOk = it.state === "error";
      if (!catOk && this.queueCategory === "Vídeos" && catVal === "Vídeo Único") catOk = true;
      if (!catOk && this.queueCategory === "Álbuns" && catVal === "Playlist") catOk = true;
      const artistTxt = (it.uploader || it.artist || "").toLowerCase();
      const titleTxt = (it.title || "").toLowerCase();
      const txtOk = !q || titleTxt.includes(q) || artistTxt.includes(q);
      return catOk && txtOk;
    });

    const sig = JSON.stringify({
      stage: this.queueStage,
      cat: this.queueCategory,
      q,
      proc: !!this.state.is_processing,
      paused: !!this.state.is_paused,
      colCover: (col && col.cover_b64) || "",
      rows: filtered.map((x) => [
        x.item_id,
        x.selected,
        x.state,
        !!x.paused,
        Math.round((x.progress || 0) * 100),
        Math.round(x.speed_bps || 0),
        Math.round(x.downloaded_bytes || 0),
        Math.round(x.total_bytes || 0),
        x.eta_seconds || 0,
        x.media_type || "",
        x.format || "",
        x.stage_label || "",
        x.status_text,
        x.in_history,
        x.rel_path,
        x.cover_url || "",
        x.error_detail,
        x.is_instrumental,
      ]),
    });
    if (!force && sig === this.lastQueueSignature) {
      return;
    }
    this.lastQueueSignature = sig;

    const container = document.getElementById("queue-list-container");
    this.clearScopeRefs("queue");
    if (!filtered.length) {
      const emptyMsg =
        this.queueStage === "completed"
          ? "Nenhum download concluído nesta sessão ainda. Inicie o download na aba Em andamento."
          : "Nenhum item pendente para baixar neste filtro. Veja a aba Concluídos ou limpe o filtro.";
      container.innerHTML = `<p class="muted-sm queue-empty-msg">${emptyMsg}</p>`;
      return;
    }

    const colFallbackCover = (col && col.cover_b64) || "";

    if (this.queueStage === "completed") {
      container.innerHTML = filtered
        .map((it) => {
          const refId = this.registerItemRef({
            item_id: it.item_id,
            file_path: it.file_path || "",
            folder_path: it.folder_path || "",
            title: it.title || "",
            artist: it.artist || "",
          }, "queue");
          const coverSrc = it.cover_url || colFallbackCover || "";
          const coverInner = coverSrc
            ? `<img src="${this.esc(coverSrc)}" alt="Capa de ${this.esc(it.title)}" width="48" height="48" loading="lazy" decoding="async" />`
            : `<span class="q-art-fallback" aria-hidden="true">${ICONS.music}</span>`;
          const coverActionAttrs = it.file_path
            ? `role="button" tabindex="0" data-action="play-track" data-ref="${refId}" aria-label="Ouvir ${this.esc(it.title)}"`
            : `aria-hidden="true"`;
          const instBadge = it.is_instrumental ? `<span class="q-badge inst">Instrumental</span>` : "";
          const fmtBadge = it.format ? `<span class="q-badge">${this.esc(it.format)}</span>` : "";
          const actionBtns = [];
          if (it.file_path) {
            actionBtns.push(
              `<button type="button" class="btn btn-xs btn-success-soft" data-action="play-track" data-ref="${refId}" title="Ouvir faixa">${ICONS.play}<span>Ouvir</span></button>`
            );
            actionBtns.push(
              `<button type="button" class="btn btn-xs btn-subtle" data-action="open-folder" data-ref="${refId}" title="Abrir pasta do artista">${ICONS.folder}<span>Pasta</span></button>`
            );
            actionBtns.push(
              `<button type="button" class="btn btn-xs btn-subtle" data-action="inspect-track" data-ref="${refId}" title="Inspecionar tags" aria-label="Inspecionar tags de ${this.esc(it.title)}">${ICONS.tag}</button>`
            );
          }
          const titleAttrs = it.file_path ? `role="button" tabindex="0" data-action="play-track" data-ref="${refId}"` : "";
          return `
          <div class="queue-row is-done">
            <div class="queue-row-top">
              <div class="q-cover-stage" ${coverActionAttrs}>
                <div class="q-art" data-cover-tilt="14">
                  ${coverInner}
                  <div class="q-art-overlay" aria-hidden="true">${ICONS.play}</div>
                </div>
              </div>
              <span class="q-done-icon" aria-hidden="true">${ICONS.check}</span>
              <span class="q-badge done">Concluído</span>
              ${instBadge}
              ${fmtBadge}
              <div class="q-title-wrap">
                <span class="q-title" ${titleAttrs}>${this.esc(it.artist)} — ${this.esc(it.title)}</span>
                ${it.rel_path ? `<span class="q-subpath">${this.esc(it.rel_path)}</span>` : ""}
              </div>
              <span class="q-status">${this.esc(it.status_text)}</span>
              <div class="q-row-actions">${actionBtns.join("")}</div>
            </div>
            <div class="q-bar"><div class="q-bar-fill done" style="width:100%"></div></div>
          </div>`;
        })
        .join("");
      this.animateQueueRowsEntrance(container);
      return;
    }

    container.innerHTML = filtered
      .map((it) => {
        const refId = this.registerItemRef({ item_id: it.item_id }, "queue");
        const isError = it.state === "error";
        const isActive = it.state === "active";
        const isRowPaused = !isError && (it.state === "paused" || !!it.paused || (!!this.state.is_paused && isActive));
        const isVideo = it.media_type === "video" || it.category === "Vídeo Único" || it.category === "Vídeos";
        const mediaLabel = isVideo ? "VÍDEO" : "ÁUDIO";
        const formatTag = it.format || (isVideo ? "MP4 1080p" : "MP3 320");
        const badgeCls = isError ? "q-badge error" : isRowPaused ? "q-badge paused" : it.in_history ? "q-badge done" : "q-badge";
        const badgeTxt = isError ? "Erro" : isRowPaused ? "Pausado" : it.in_history ? "Na Biblioteca" : (it.stage_label || it.category);
        const pct = Math.round((it.progress || 0) * 100);
        const rowCls = isError ? "queue-row is-error" : isRowPaused ? "queue-row is-paused" : isActive ? "queue-row is-active" : "queue-row";
        const fillCls = isError ? "q-bar-fill error" : isRowPaused ? "q-bar-fill is-paused" : "q-bar-fill";
        const barW = isError ? 100 : pct;
        const coverSrc = it.cover_url || colFallbackCover || "";
        const coverInner = coverSrc
          ? `<img src="${this.esc(coverSrc)}" alt="Capa de ${this.esc(it.title)}" width="48" height="48" loading="lazy" decoding="async" />`
          : `<span class="q-art-fallback" aria-hidden="true">${ICONS.music}</span>`;

        const totalMb = this.formatSizeMb(it.total_bytes || (isVideo ? 46 * 1024 * 1024 : 9.4 * 1024 * 1024));
        const doneMb = this.formatSizeMb(it.downloaded_bytes || 0);
        const speedTxt = isRowPaused
          ? "0 B/s"
          : isActive && it.speed_bps > 0
            ? this.formatSpeedBps(it.speed_bps)
            : "";
        const etaTxt = isActive && !isRowPaused && it.eta_seconds > 0
          ? ` · ETA ${this.formatEtaClock(it.eta_seconds)}`
          : "";
        const sublineTxt = isActive || isRowPaused || pct > 0
          ? `${formatTag} · ${doneMb} / ${totalMb} MB (${pct}%)${etaTxt}`
          : `${formatTag} · ~${totalMb} MB`;
        const statusTxt = isError
          ? "Falhou"
          : isRowPaused
            ? `Pausado · ${pct}%`
            : isActive && speedTxt
              ? `${speedTxt} · ${pct}%`
              : (it.status_text || "Pronto");

        const canToggleMedia = !isActive && !this.state.is_processing && !isError;
        const showPauseBtn = !isError && (isActive || isRowPaused || this.state.is_processing);
        const pauseBtnHtml = showPauseBtn
          ? `<button type="button" class="btn btn-xs btn-soft q-pause-btn" data-action="toggle-item-pause" data-ref="${refId}" title="${isRowPaused ? "Retomar este item" : "Pausar este item"}" aria-label="${isRowPaused ? "Retomar" : "Pausar"} ${this.esc(it.title)}">${isRowPaused ? "Retomar" : "Pausar"}</button>`
          : "";

        const errorFooter = isError
          ? `<div class="q-error-footer">
               <span class="q-error-msg" title="${this.esc(it.error_raw || it.error_detail || "")}">${this.esc(it.error_detail || "Não foi possível baixar esta faixa.")}</span>
               <button type="button" class="btn btn-xs btn-danger-soft q-retry-btn" ${this.state.is_processing ? "disabled" : ""} data-action="retry-item" data-ref="${refId}">${ICONS.retry}<span>Tentar novamente</span></button>
             </div>`
          : "";

        return `
        <div class="${rowCls}" data-item-id="${this.esc(it.item_id)}">
          <div class="queue-row-top">
            <label class="q-check-wrap" title="Selecionar ${this.esc(it.title)}">
              <input type="checkbox" class="q-select-chk" ${it.selected ? "checked" : ""} ${isActive ? "disabled" : ""} data-queue-check="${refId}" aria-label="Selecionar ${this.esc(it.title)}" />
            </label>
            <div class="q-cover-stage" role="button" tabindex="0" data-action="edit-queue-item" data-ref="${refId}" aria-label="Capa de ${this.esc(it.title)}">
              <div class="q-art" data-cover-tilt="14">
                ${coverInner}
                <div class="q-art-overlay" aria-hidden="true">${ICONS.edit}</div>
              </div>
            </div>
            <button type="button" class="q-badge q-media-toggle ${isVideo ? "is-video" : "is-audio"}" ${canToggleMedia ? "" : "disabled"} data-action="toggle-item-media-type" data-ref="${refId}" title="${canToggleMedia ? "Clique para alternar entre Áudio e Vídeo" : "Formato da mídia"}">${mediaLabel}</button>
            <span class="${badgeCls}">${this.esc(badgeTxt)}</span>
            <div class="q-title-wrap">
              <span class="q-title" role="button" tabindex="0" data-action="edit-queue-item" data-ref="${refId}" title="${this.esc(it.uploader)} — ${this.esc(it.title)}">${String(it.index).padStart(2, "0")}. ${this.esc(it.uploader)} — ${this.esc(it.title)}</span>
              <span class="q-subpath">${this.esc(sublineTxt)}</span>
            </div>
            <span class="q-status${isActive && !isRowPaused ? " is-live-speed" : isRowPaused ? " is-paused" : ""}">${this.esc(statusTxt)}</span>
            <div class="q-row-actions">
              ${pauseBtnHtml}
              <button type="button" class="btn btn-xs btn-subtle" data-action="edit-queue-item" data-ref="${refId}" title="Editar Metadados desta faixa" aria-label="Editar metadados de ${this.esc(it.title)}">${ICONS.edit}</button>
            </div>
          </div>
          ${errorFooter}
          <div class="q-bar"><div class="${fillCls}" style="width:${barW}%"></div></div>
        </div>`;
      })
      .join("");
    this.animateQueueRowsEntrance(container);
  },

  animateQueueRowsEntrance(container) {
    if (!container) return;
    const rows = container.querySelectorAll(".queue-row");
    rows.forEach((row) => row.classList.add("is-visible"));
  },

  async retryQueueItem(itemId) {
    const res = await this.api("retry_queue_item", itemId);
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    }
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    } else {
      this.setQueueStage("pending");
    }
  },

  async retryFailedItems() {
    const res = await this.api("retry_failed_items");
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    }
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    } else {
      this.setQueueStage("pending");
    }
  },

  async clearSessionCompleted() {
    await this.api("clear_session_completed");
    if (this.state) {
      this.state.session_completed = [];
      this.renderHomeWorkspace(this.state);
    }
  },

  async openFolderPath(folderPath) {
    const res = await this.api("open_folder_path", folderPath);
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    }
  },

  editQueueItem(itemId) {
    if (!this.state || !this.state.collection) return;
    const found = this.state.collection.items.find((i) => i.item_id === itemId);
    if (!found) return;
    this.setDrawerMode("queue");
    document.getElementById("ed-title").value = found.title;
    document.getElementById("ed-artist").value = found.uploader;
    this.syncEditor();
    this.toggleDrawer(true, "queue");
  },

  async syncEditor() {
    if (this.drawerMode === "library") {
      this.editorDirty = true;
      return;
    }
    this.editorDirty = true;
    const payload = {
      title: document.getElementById("ed-title").value,
      artist: document.getElementById("ed-artist").value,
      album_artist: document.getElementById("ed-album-artist").value,
      album: document.getElementById("ed-album").value,
      composer: document.getElementById("ed-composer").value,
      year: document.getElementById("ed-year").value,
      orig_year: document.getElementById("ed-orig-year").value,
      origin: document.getElementById("ed-origin").value,
      genre: document.getElementById("ed-genre").value,
      isrc: document.getElementById("ed-isrc").value,
      bpm: document.getElementById("ed-bpm").value,
      key: document.getElementById("ed-key").value,
      clip_start: document.getElementById("ed-clip-start").value,
      clip_end: document.getElementById("ed-clip-end").value,
      synced_lyrics: document.getElementById("ed-lyrics").value,
      is_instrumental: document.getElementById("ed-instrumental").checked,
      compilation: document.getElementById("ed-compilation").checked,
      explicit: document.getElementById("ed-explicit").checked,
    };
    const res = await this.api("update_editor_meta", payload);
    if (res && res.sample_path) {
      document.getElementById("preview-sample-path").textContent = `Destino: ${res.sample_path}`;
    }
    setTimeout(() => { this.editorDirty = false; }, 900);
  },

  bindViewportScroll() {
    const vp = document.getElementById("main-content");
    const topBtn = document.getElementById("btn-scroll-top");
    if (!vp) return;
    vp.addEventListener(
      "scroll",
      () => {
        if (window.StudioMotion && window.StudioMotion._initialized) return;
        const y = vp.scrollTop || 0;
        vp.classList.toggle("is-scrolled", y > 12);
        if (topBtn) topBtn.classList.toggle("hidden", y <= 260);
      },
      { passive: true }
    );
  },

  scrollViewportToTop() {
    if (window.StudioMotion) {
      window.StudioMotion.scrollTo(0, { duration: 1.5 });
      return;
    }
    const vp = document.getElementById("main-content");
    if (vp) vp.scrollTo({ top: 0, behavior: "smooth" });
  },

  pushNavHistory(viewKey, subKey = "") {
    if (this._navRestoring) return;
    const entry = { view: viewKey, sub: subKey || "" };
    const curr = this.navHistory[this.navHistoryIdx];
    if (curr && curr.view === entry.view && curr.sub === entry.sub) return;
    this.navHistory = this.navHistory.slice(0, this.navHistoryIdx + 1);
    this.navHistory.push(entry);
    if (this.navHistory.length > 30) {
      this.navHistory.shift();
    }
    this.navHistoryIdx = this.navHistory.length - 1;
    this.updateHistoryButtons();
  },

  navigateHistory(delta) {
    const nextIdx = this.navHistoryIdx + delta;
    if (nextIdx < 0 || nextIdx >= this.navHistory.length) return;
    this.navHistoryIdx = nextIdx;
    const target = this.navHistory[nextIdx];
    this._navRestoring = true;
    try {
      this.switchView(target.view, { fromHistory: true });
      if (target.view === "manager" && target.sub) {
        this.switchManagerTab(target.sub, { fromHistory: true });
      }
    } finally {
      this._navRestoring = false;
    }
    this.updateHistoryButtons();
  },

  updateHistoryButtons() {
    const backBtn = document.getElementById("btn-nav-back");
    const fwdBtn = document.getElementById("btn-nav-forward");
    if (backBtn) backBtn.disabled = this.navHistoryIdx <= 0;
    if (fwdBtn) fwdBtn.disabled = this.navHistoryIdx >= this.navHistory.length - 1;
  },

  updateBreadcrumb() {
    const titles = {
      home: "Início & Fila",
      library: "Biblioteca",
      playlists: "Playlists & iPhone",
      manager: "Curadoria",
      settings: "Ajustes & DSP",
    };
    const titleBtn = document.getElementById("topbar-title");
    const subSep = document.getElementById("topbar-sub-sep");
    const subEl = document.getElementById("topbar-subcrumb");
    if (titleBtn) {
      titleBtn.textContent = titles[this.activeView] || "Central Studio";
    }

    let subLabel = "";
    if (this.activeView === "home" && this.queueStage === "completed") {
      subLabel = "Concluídos";
    } else if (this.activeView === "library") {
      if (this.libShowArtistsView) subLabel = this.selectedArtistGalleryName || "Artistas";
      else if (this.libArtistFilter) subLabel = this.libArtistFilter;
      else if (this.libGenreFilter) subLabel = this.libGenreFilter;
      else if (this.libFilter && this.libFilter !== "all") {
        const filterNames = {
          nacional: "Nacional",
          internacional: "Internacional",
          external: "Novas & Externas",
          duplicates: "Duplicatas & Versões",
          no_lyrics: "Sem Letra",
          bad_cover: "Capa Pendente",
          incomplete: "Pendências",
        };
        subLabel = filterNames[this.libFilter] || "";
      }
    } else if (this.activeView === "manager") {
      const mgrNames = {
        inbox: "Novos & Soltos",
        duplicates: "Duplicatas & Versões",
        health: "Saúde & Curadoria",
        builder: "Montar Álbum",
      };
      subLabel = mgrNames[this.activeManagerSub || "inbox"] || "";
    }

    const hasSub = Boolean(subLabel);
    if (subSep) subSep.classList.toggle("hidden", !hasSub);
    if (subEl) {
      const changed = subEl.textContent !== subLabel;
      subEl.textContent = subLabel;
      subEl.classList.toggle("hidden", !hasSub);
      if (hasSub && changed && window.StudioMotion && typeof window.StudioMotion.animateBreadcrumbSub === "function") {
        window.StudioMotion.animateBreadcrumbSub(subEl);
      }
    }
  },

  onBreadcrumbParentClick() {
    if (this.activeView === "home") {
      if (this.queueStage !== "pending") this.setQueueStage("pending");
    } else if (this.activeView === "library") {
      this.libGenreFilter = "";
      this.libArtistFilter = "";
      const genSel = document.getElementById("lib-filter-genre");
      const artSel = document.getElementById("lib-filter-artist");
      const searchEl = document.getElementById("library-search-input");
      if (genSel) genSel.value = "";
      if (artSel) artSel.value = "";
      if (searchEl) searchEl.value = "";
      this.setLibraryFilter("all");
    } else if (this.activeView === "manager") {
      this.switchManagerTab("inbox");
    }
    this.scrollViewportToTop();
  },

  switchView(viewKey, opts = {}) {
    const vp = document.getElementById("main-content");
    const prevView = this.activeView;
    const motion = window.StudioMotion;
    if (vp && prevView) {
      this.viewScrollTop[prevView] = motion && motion.lenis ? motion.lenis.scroll : (vp.scrollTop || 0);
    }

    const viewOrder = ["home", "library", "playlists", "manager", "settings"];
    const prevIdx = viewOrder.indexOf(prevView);
    const nextIdx = viewOrder.indexOf(viewKey);
    const viewDirection =
      !prevView || prevView === viewKey
        ? "none"
        : nextIdx >= 0 && prevIdx >= 0 && nextIdx < prevIdx
          ? "backward"
          : "forward";
    const dirCls = viewDirection === "backward" ? "dir-backward" : "dir-forward";

    const performSwap = () => {
      this.activeView = viewKey;
      const isChanging = prevView !== viewKey;
      document.querySelectorAll(".view").forEach((v) => {
        const isTarget = v.id === `view-${viewKey}`;
        v.classList.remove("dir-forward", "dir-backward");
        if (isTarget) {
          if (isChanging && !opts.immediate) {
            v.classList.remove("active");
            void v.offsetWidth;
          }
          v.classList.add("active");
          if (isChanging && !opts.immediate) {
            v.classList.add(dirCls);
          }
        } else {
          v.classList.remove("active");
        }
      });
      document.querySelectorAll(".nav-btn, .mobile-nav-item").forEach((b) => {
        const isAct = b.dataset.view === viewKey;
        b.classList.toggle("active", isAct);
        if (isAct) b.setAttribute("aria-current", "page");
        else b.removeAttribute("aria-current");
      });

      if (!opts.fromHistory) {
        const sub = viewKey === "manager" ? (this.activeManagerSub || "inbox") : "";
        this.pushNavHistory(viewKey, sub);
      }
      this.updateBreadcrumb();

      if (vp) {
        const savedY = opts.resetScroll ? 0 : (this.viewScrollTop[viewKey] || 0);
        if (motion) {
          motion.scrollTo(savedY, { immediate: true, force: true });
        } else {
          vp.scrollTop = savedY;
        }
        vp.classList.toggle("is-scrolled", savedY > 12);
        const topBtn = document.getElementById("btn-scroll-top");
        if (topBtn) {
          if (motion && typeof motion.setFloatingButtonVisible === "function") {
            motion.setFloatingButtonVisible(topBtn, savedY > 260);
          } else {
            topBtn.classList.toggle("hidden", savedY <= 260);
          }
        }
      }

      if (viewKey === "library") this.loadLibrary(true);
      if (viewKey === "playlists" && typeof this.initPlaylistsView === "function") this.initPlaylistsView();
      if (viewKey === "manager") this.initManagerView();
    };

    if (motion && typeof motion.transitionView === "function") {
      motion.transitionView(performSwap, {
        immediate: Boolean(opts.immediate || prevView === viewKey),
        direction: viewDirection,
      });
    } else {
      performSwap();
    }
  },

  async cycleTheme() {
    await this.changeTheme("alabaster");
  },

  async toggleClipboardWatch() {
    const sw = document.getElementById("sw-clipboard");
    const next = sw ? !sw.checked : false;
    if (sw) sw.checked = next;
    await this.toggleSetting("clipboard_watch", next);
    this.showToast(next ? "Monitoramento Ctrl+C ativado." : "Monitoramento Ctrl+C pausado.", "info");
  },

  async jumpToPlayingTrack() {
    const targetPath = this.currentPlayingPath;
    if (!targetPath) {
      this.switchView("library");
      return;
    }
    if (this.activeView !== "library") {
      this.switchView("library", { resetScroll: true });
    }
    if (!this.libraryCache.length) {
      await this.loadLibrary(true);
    }
    const findCard = () =>
      Array.from(document.querySelectorAll("#library-container .lib-card")).find(
        (el) => el.dataset.trackPath === targetPath
      );
    let card = findCard();
    if (!card) {
      this.libGenreFilter = "";
      this.libArtistFilter = "";
      const genSel = document.getElementById("lib-filter-genre");
      const artSel = document.getElementById("lib-filter-artist");
      const searchEl = document.getElementById("library-search-input");
      if (genSel) genSel.value = "";
      if (artSel) artSel.value = "";
      if (searchEl) searchEl.value = "";
      this.libRenderLimit = Math.max(this.libRenderLimit || 120, this.libraryCache.length);
      this.setLibraryFilter("all");
      card = findCard();
    }
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "center" });
      card.classList.remove("is-highlighted");
      void card.offsetWidth;
      card.classList.add("is-highlighted");
      setTimeout(() => card.classList.remove("is-highlighted"), 1800);
    } else {
      this.showToast("Faixa em reprodução não localizada na lista atual.", "info");
    }
  },

  toggleDrawer(open, mode = null) {
    const drawerEl = document.getElementById("metadata-drawer");
    const backdropEl = document.getElementById("drawer-backdrop");
    const wasOpen = drawerEl && drawerEl.classList.contains("open");
    if (open && mode === "queue") {
      this.setDrawerMode("queue");
    } else if (open && !mode && this.drawerMode !== "library") {
      this.setDrawerMode("queue");
    }
    if (!open) {
      this.editorDirty = false;
      this.setDrawerMode("queue");
    }
    if (window.StudioMotion && typeof window.StudioMotion.openDrawer === "function") {
      if (open) {
        window.StudioMotion.openDrawer(drawerEl, backdropEl);
      } else {
        window.StudioMotion.closeDrawer(drawerEl, backdropEl);
      }
    } else {
      if (drawerEl) drawerEl.classList.toggle("open", open);
      if (backdropEl) backdropEl.classList.toggle("hidden", !open);
    }
    if (window.StudioA11y) {
      if (open && !wasOpen) {
        window.StudioA11y.trapFocus(drawerEl);
      } else if (!open && wasOpen) {
        window.StudioA11y.releaseFocus();
      }
    }
  },

  setDrawerMode(mode) {
    this.drawerMode = mode === "library" ? "library" : "queue";
    const isLib = this.drawerMode === "library";
    const titleEl = document.getElementById("drawer-title");
    const subEl = document.getElementById("drawer-file-subtitle");
    const toolsEl = document.getElementById("drawer-track-tools");
    const footerEl = document.getElementById("drawer-track-footer");
    const clipRow = document.getElementById("drawer-clip-row");
    if (titleEl) titleEl.textContent = isLib ? "Editar Ficha da Música" : "Editor de Metadados & Corte";
    if (subEl) subEl.classList.toggle("hidden", !isLib);
    if (toolsEl) toolsEl.classList.toggle("hidden", !isLib);
    if (footerEl) footerEl.classList.toggle("hidden", !isLib);
    if (clipRow) clipRow.classList.toggle("hidden", isLib);
    if (!isLib) {
      this.editingTrackPath = null;
    }
  },

  async setDownloadMode(mode) {
    const opts = QUALITY_OPTIONS[mode];
    this.renderQualityDropdown(mode, opts[0]);
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.getElementById("sidebar-mode-seg"),
        ".seg-btn",
        false
      );
    }
    await this.api("update_settings", { download_mode: mode, quality: opts[0] });
  },

  async onQualityChange(val) {
    await this.api("update_settings", { quality: val });
  },

  async toggleSetting(key, checked) {
    const partial = {};
    partial[key] = checked;
    await this.api("update_settings", partial);
    const twin = document.getElementById(`chk-${key}`);
    if (twin) twin.checked = checked;
    if (key === "clipboard_watch") {
      document.getElementById("sw-clipboard").checked = checked;
      const clipPill = document.getElementById("topbar-clip-pill");
      if (clipPill) clipPill.classList.toggle("hidden", !checked);
    }
    if (key === "auto_watch_external_files") document.getElementById("sw-autotag-cd").checked = checked;
  },

  async saveSetting(key, val) {
    const partial = {};
    partial[key] = val;
    await this.api("update_settings", partial);
  },

  async changeTheme() {
    document.documentElement.setAttribute("data-theme", "alabaster");
    const sel = document.getElementById("cfg-theme");
    if (sel) sel.value = "alabaster";
    const metaTheme = document.getElementById("meta-theme-color");
    if (metaTheme) metaTheme.setAttribute("content", "#F4F7F5");
    await this.api("update_settings", { theme_palette: "alabaster" });
  },

  onOmniboxFocus() {
    if (this.extraUrlSlots.some((s) => s.trim().length > 0) && !this.multiUrlExpanded) {
      this.toggleMultiUrlDrawer(true);
    }
  },

  toggleMultiUrlDrawer(forceState = null) {
    this.multiUrlExpanded = forceState !== null ? forceState : !this.multiUrlExpanded;
    const drawer = document.getElementById("multi-url-drawer");
    const lbl = document.getElementById("multi-url-btn-label");
    const btnSvg = document.querySelector("#btn-toggle-multi-url svg");
    if (lbl) lbl.textContent = this.multiUrlExpanded ? "Ocultar Multi-Links" : "Múltiplos Links";
    if (this.multiUrlExpanded) {
      this.renderExtraUrlSlots();
    }
    if (window.StudioMotion && drawer) {
      window.StudioMotion.animateAccordion(drawer, this.multiUrlExpanded, btnSvg);
    } else if (drawer) {
      drawer.classList.toggle("hidden", !this.multiUrlExpanded);
    }
  },

  renderExtraUrlSlots() {
    const box = document.getElementById("multi-url-slots");
    if (!box) return;
    box.innerHTML = this.extraUrlSlots
      .map(
        (val, idx) => `
        <div class="extra-url-row">
          <span class="extra-url-badge">URL #${idx + 2}</span>
          <input
            type="url"
            inputmode="url"
            enterkeyhint="go"
            autocomplete="off"
            class="compact-input flex-1 extra-url-input"
            value="${this.esc(val)}"
            data-extra-url-idx="${idx}"
            aria-label="URL adicional ${idx + 2}"
            placeholder="Cole outra URL de vídeo ou playlist do YouTube para analisar junto..."
          />
          <button type="button" class="btn btn-xs btn-danger-ghost" data-action="remove-extra-url" data-idx="${idx}" title="Remover este campo" aria-label="Remover URL ${idx + 2}">${ICONS.close}</button>
        </div>`
      )
      .join("");
  },

  addExtraUrlSlot() {
    if (this.extraUrlSlots.length >= 8) {
      this.showToast("Limite de campos simultâneos atingido.", "info");
      return;
    }
    this.extraUrlSlots.push("");
    this.renderExtraUrlSlots();
  },

  removeExtraUrlSlot(idx) {
    this.extraUrlSlots.splice(idx, 1);
    if (this.extraUrlSlots.length === 0) this.extraUrlSlots.push("");
    this.renderExtraUrlSlots();
  },

  clearExtraUrlSlots() {
    this.extraUrlSlots = ["", ""];
    this.renderExtraUrlSlots();
  },

  async submitOmnibox() {
    const primaryVal = document.getElementById("omnibox-input").value.trim();
    const extraVals = this.multiUrlExpanded
      ? this.extraUrlSlots.map((u) => (u || "").trim()).filter((u) => u.length > 0)
      : [];

    const allUrls = [primaryVal, ...extraVals].filter((u) => u.length > 0);
    if (!allUrls.length) {
      this.showToast("Cole um link do YouTube ou digite o nome de uma música.", "warning");
      return;
    }
    this.setQueueStage("pending");
    this.switchView("home");
    if (allUrls.length > 1) {
      await this.api("analyze_multi_urls", allUrls);
    } else {
      await this.api("analyze_input", allUrls[0]);
    }
    await this.pollSnapshot(false);
  },

  async pasteToOmnibox() {
    try {
      const txt = await navigator.clipboard.readText();
      if (txt && txt.trim()) {
        const lines = txt.trim().split(/\r?\n/).filter((l) => l.trim());
        if (lines.length > 1) {
          this.switchView("home");
          await this.api("import_batch_lines", txt);
          return;
        }
        document.getElementById("omnibox-input").value = txt.trim();
        await this.submitOmnibox();
      }
    } catch (_) {
      document.getElementById("omnibox-input").focus();
    }
  },

  setQueueCategory(cat) {
    this.queueCategory = cat;
    document.querySelectorAll("#queue-cat-tabs .pill-tab").forEach((b) => {
      const isAct = b.dataset.cat === cat;
      b.classList.toggle("active", isAct);
      b.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.getElementById("queue-cat-tabs"),
        ".pill-tab",
        false
      );
    }
    this.renderQueue(true);
  },

  async queueSelect(mode, itemId = "", checked = true) {
    const snap = await this.api("toggle_queue_selection", mode, itemId, checked);
    if (snap) {
      this.state = snap;
      this.renderHomeWorkspace(snap);
    }
  },

  async fetchOfficialTags() {
    this.showToast("Consultando Deezer, iTunes Search & MusicBrainz...", "info");
    await this.api("fetch_official_tags");
  },

  async fetchLyrics() {
    this.showToast("Buscando letra sincronizada no LRCLIB...", "info");
    await this.api("fetch_lyrics");
  },

  async pickCustomCover() {
    await this.api("pick_custom_cover");
  },

  async cycleCoverAnchor() {
    const order = ["center", "top_left", "bottom_right"];
    const curr = (this.state && this.state.settings.cover_crop_anchor) || "center";
    const nxt = order[(order.indexOf(curr) + 1) % order.length];
    await this.api("update_settings", { cover_crop_anchor: nxt });
    this.showToast(`Recorte 1:1 alterado para: ${nxt}`, "info");
  },

  async startQueue() {
    if (!this.state || !this.state.collection || !this.state.collection.items || !this.state.collection.items.length) {
      const omniboxVal = (document.getElementById("omnibox-input").value || "").trim();
      if (omniboxVal) {
        this.showToast("Analisando link/busca primeiro. Clique em Baixar em seguida.", "info");
        await this.submitOmnibox();
        return;
      }
      this.showToast("Cole um link ou pesquise uma música primeiro para adicionar à fila.", "warning");
      return;
    }
    const res = await this.api("start_queue");
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    }
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    } else {
      this.setQueueStage("pending");
    }
  },

  async pauseResumeQueue() {
    const res = await this.api("pause_resume_queue");
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    } else {
      await this.pollSnapshot(false);
    }
  },

  async cancelQueue() {
    const res = await this.api("cancel_queue");
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    } else {
      await this.pollSnapshot(false);
    }
  },

  async toggleItemPause(itemId) {
    const res = await this.api("toggle_item_pause", itemId);
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    } else {
      await this.pollSnapshot(false);
    }
  },

  async toggleItemMediaType(itemId) {
    const res = await this.api("toggle_item_media_type", itemId);
    if (res && res.snapshot) {
      this.applyServerSnapshot(res.snapshot);
    } else {
      await this.pollSnapshot(false);
    }
  },
  async pickDownloadFolder() {
    const r = await this.api("pick_download_folder");
    if (r && r.ok) document.getElementById("cfg-folder").value = r.folder;
  },
  async openLibraryFolder() { await this.api("open_library_folder"); },
  async pickCdFolder() { await this.api("pick_and_organize_cd_folder"); },
  async pickCookiesFile() {
    const r = await this.api("pick_cookies_file");
    if (r && r.ok) document.getElementById("cfg-cookies").value = r.path;
  },

  // --- BIBLIOTECA, INSPEÇÃO & ESPECTROGRAMA ---
  onLibrarySearchInput() {
    clearTimeout(this._librarySearchTimer);
    this._librarySearchTimer = setTimeout(() => {
      this.libRenderLimit = 120;
      this.loadLibrary(false);
    }, 220);
  },

  async syncLibraryNow() {
    const res = await this.api("sync_library");
    if (res && res.ok) {
      const navLibCount = document.getElementById("nav-lib-count");
      if (navLibCount) navLibCount.textContent = res.library_count || 0;
    }
    await this.loadLibrary(false);
  },

  async deleteLibraryTrack(filePath) {
    const audio = document.getElementById("html5-audio");
    if (this.currentPlayingPath && this.currentPlayingPath === filePath && audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      this.setPlayIcon(false);
      this.stopSpectrumLoop();
      this.currentPlayingPath = null;
    }
    const res = await this.api("delete_track", filePath);
    if (res && res.ok) {
      this.selectedLibraryPaths.delete(filePath);
      this.updateLibraryBatchBar();
      const navLibCount = document.getElementById("nav-lib-count");
      if (navLibCount) navLibCount.textContent = res.library_count || 0;
      await this.loadLibrary(false);
      if (this.activeView === "manager") {
        await this.loadDuplicatesAndVersions(true);
      }
    } else if (res && res.error) {
      this.showToast(res.error, "error");
    }
  },

  async revealTrackInFolder(filePath) {
    const res = await this.api("reveal_track", filePath);
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
      await this.loadLibrary(true);
    }
  },

  async loadLibrary(syncDisk = true) {
    const box = document.getElementById("library-container");
    if (syncDisk && !this.libraryCache.length) {
      box.innerHTML = `<p class="loading-state" style="grid-column:1/-1;">Carregando biblioteca musical...</p>`;
    }
    const tracks = (await this.api("get_library", "", syncDisk)) || [];
    this.libraryCache = tracks;
    const validSet = new Set(tracks.map((t) => t.file_path));
    for (const selP of Array.from(this.selectedLibraryPaths)) {
      if (!validSet.has(selP)) this.selectedLibraryPaths.delete(selP);
    }

    this.populateLibraryDropdownFilters(tracks);
    this.updateLibraryKpis(tracks);
    this.updateLibraryBatchBar();
    this.renderLibraryList();
  },

  populateLibraryDropdownFilters(tracks) {
    const genSel = document.getElementById("lib-filter-genre");
    const artSel = document.getElementById("lib-filter-artist");
    if (genSel) {
      const genres = Array.from(new Set(tracks.map((t) => t.genre).filter(Boolean))).sort();
      const prevG = this.libGenreFilter || "";
      genSel.innerHTML = `<option value="">Todos os Gêneros</option>` + genres.map((g) => `<option value="${this.esc(g)}">${this.esc(g)}</option>`).join("");
      genSel.value = genres.includes(prevG) ? prevG : "";
    }
    if (artSel) {
      const artists = Array.from(new Set(tracks.map((t) => t.artist).filter(Boolean))).sort();
      const prevA = this.libArtistFilter || "";
      artSel.innerHTML = `<option value="">Todos os Artistas</option>` + artists.map((a) => `<option value="${this.esc(a)}">${this.esc(a)}</option>`).join("");
      artSel.value = artists.includes(prevA) ? prevA : "";
    }
  },

  updateLibraryKpis(tracks) {
    const artistsSet = new Set(tracks.map((t) => (t.artist || "").toLowerCase()).filter(Boolean));
    const extCnt = tracks.filter((t) => t.source_origin === "external" || t.needs_review).length;
    const dupCnt = tracks.filter((t) => !!t.duplicate_flag).length;
    const incCnt = tracks.filter((t) => !t.has_lrc || t.cover_quality !== "ok").length;
    const setText = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.textContent = String(v);
    };
    setText("lib-kpi-total", tracks.length);
    setText("lib-kpi-artists", artistsSet.size);
    setText("lib-kpi-external", extCnt);
    setText("lib-kpi-dups", dupCnt);
    setText("lib-kpi-incomplete", incCnt);
  },

  setLibraryFilter(filterKey) {
    if (filterKey === "artists") {
      this.libShowArtistsView = true;
      this.selectedArtistGalleryName = "";
      this.libFilter = "all";
    } else {
      this.libShowArtistsView = false;
      this.selectedArtistGalleryName = "";
      this.libFilter = filterKey || "all";
    }
    this.libRenderLimit = 120;
    document.querySelectorAll("#lib-filter-pills .pill-tab").forEach((b) => {
      b.classList.toggle("active", !this.libShowArtistsView && b.dataset.filter === this.libFilter);
    });
    document.querySelectorAll("#lib-kpi-strip .lib-kpi-chip").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === filterKey);
    });
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.getElementById("lib-filter-pills"),
        ".pill-tab",
        false
      );
    }
    this.renderLibraryList();
    this.updateBreadcrumb();
  },

  openArtistDetail(artistName) {
    if (!artistName) return;
    this.libShowArtistsView = true;
    this.selectedArtistGalleryName = artistName;
    this.renderLibraryList();
    this.updateBreadcrumb();
    this.scrollViewportToTop();
  },

  async hydrateArtistPhotos(artistNames) {
    const missing = artistNames.filter(
      (n) => n && !this.artistPhotosCache[n] && !this._artistPhotosRequested.has(n)
    );
    if (!missing.length) return;
    missing.forEach((n) => this._artistPhotosRequested.add(n));
    const fetched = await this.api("get_artist_photos", missing);
    if (!fetched || typeof fetched !== "object") return;
    let changed = false;
    Object.entries(fetched).forEach(([k, url]) => {
      if (url && !this.artistPhotosCache[k]) {
        this.artistPhotosCache[k] = url;
        changed = true;
      }
    });
    if (changed && this.activeView === "library" && this.libShowArtistsView) {
      this.renderLibraryList();
    }
  },

  renderArtistGallery(box) {
    const q = (document.getElementById("library-search-input")?.value || "").trim().toLowerCase();
    const groups = new Map();
    (this.libraryCache || []).forEach((t) => {
      const name = String(t.album_artist || t.artist || "Artista").trim();
      if (!groups.has(name)) {
        groups.set(name, {
          name,
          origin: t.origin || "Internacional",
          tracks: [],
          albums: new Set(),
          fallbackCover: t.cover_url || "",
          hasLrc: false,
        });
      }
      const g = groups.get(name);
      g.tracks.push(t);
      if (t.album) g.albums.add(t.album);
      if (!g.fallbackCover && t.cover_url) g.fallbackCover = t.cover_url;
      if (t.has_lrc) g.hasLrc = true;
    });

    const list = Array.from(groups.values())
      .filter((g) => !q || g.name.toLowerCase().includes(q))
      .sort((a, b) => a.name.localeCompare(b.name, "pt-BR"));

    if (!list.length) {
      box.innerHTML = `<p style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:48px 0;">Nenhum artista encontrado na biblioteca.</p>`;
      return;
    }

    this.clearScopeRefs("library");
    box.classList.remove("list-mode");
    box.innerHTML = `
      <div class="artist-gallery-grid" style="grid-column:1/-1;">
        ${list
          .map((g, idx) => {
            const refId = this.registerItemRef({ artist: g.name }, "library");
            const photoUrl = this.artistPhotosCache[g.name] || g.fallbackCover;
            const initials = g.name
              .split(/\s+/)
              .slice(0, 2)
              .map((w) => w[0] || "")
              .join("")
              .toUpperCase();
            const artHtml = photoUrl
              ? `<img src="${this.esc(photoUrl)}" alt="Foto de ${this.esc(g.name)}" loading="lazy" decoding="async" />`
              : `<span class="artist-initials">${this.esc(initials || "♪")}</span>`;
            const albCnt = g.albums.size;
            return `
            <article class="artist-card" role="button" tabindex="0" data-action="open-artist-detail" data-ref="${refId}" aria-label="Abrir discografia de ${this.esc(g.name)}">
              <div class="artist-photo-frame" data-cover-tilt="10">
                ${artHtml}
                <span class="artist-origin-badge">${this.esc(g.origin)}</span>
              </div>
              <div class="artist-card-body">
                <span class="artist-idx">${String(idx + 1).padStart(2, "0")}</span>
                <strong class="artist-card-name" title="${this.esc(g.name)}">${this.esc(g.name)}</strong>
                <span class="artist-card-meta">${g.tracks.length} faixa${g.tracks.length === 1 ? "" : "s"}${albCnt ? ` · ${albCnt} álbu${albCnt === 1 ? "m" : "ns"}` : ""}</span>
              </div>
            </article>`;
          })
          .join("")}
      </div>`;

    this.hydrateArtistPhotos(list.map((g) => g.name));
    if (window.StudioMotion && typeof window.StudioMotion.animateCardsStagger === "function") {
      window.StudioMotion.animateCardsStagger(box, ".artist-card");
      window.StudioMotion.refreshScene();
    }
  },

  renderArtistDetail(box, artistName) {
    const tracks = (this.libraryCache || []).filter(
      (t) => String(t.album_artist || t.artist || "").trim().toLowerCase() === artistName.toLowerCase()
    );
    if (!tracks.length) {
      this.selectedArtistGalleryName = "";
      this.renderArtistGallery(box);
      return;
    }

    const albumsMap = new Map();
    tracks.forEach((t) => {
      const alb = String(t.album || "Singles").trim();
      if (!albumsMap.has(alb)) albumsMap.set(alb, []);
      albumsMap.get(alb).push(t);
    });

    const first = tracks[0];
    const heroPhoto = this.artistPhotosCache[artistName] || first.cover_url || "";
    this.clearScopeRefs("library");
    const artistRef = this.registerItemRef({
      artist: artistName,
      first_path: first.file_path,
      first_title: first.title,
    }, "library");

    const albumSectionsHtml = Array.from(albumsMap.entries())
      .sort((a, b) => a[0].localeCompare(b[0], "pt-BR"))
      .map(([albName, albTracks]) => {
        const albCover = albTracks.find((x) => x.cover_url)?.cover_url || "";
        const albYear = albTracks.find((x) => x.year)?.year || "";
        const rowsHtml = albTracks
          .map((t, i) => {
            const refId = this.registerItemRef({ file_path: t.file_path, title: t.title, artist: t.artist }, "library");
            const dur = t.duration_sec > 0 ? this.fmtSec(t.duration_sec) : "--:--";
            const fmt = /flac/i.test(t.format || "") ? "FLAC" : "MP3";
            return `
            <div class="artist-track-row">
              <span class="artist-tr-num">${String(i + 1).padStart(2, "0")}</span>
              <button type="button" class="artist-tr-play" data-action="play-track" data-ref="${refId}" aria-label="Tocar ${this.esc(t.title)}">${ICONS.play}</button>
              <div class="artist-tr-info">
                <strong>${this.esc(t.title)}</strong>
                <span class="muted-sm">${this.esc(t.genre || "Pop & Rock")} · ${fmt}${t.has_lrc ? " · .LRC" : ""}</span>
              </div>
              <span class="artist-tr-dur">${this.esc(dur)}</span>
              <div class="artist-tr-actions">
                <button type="button" class="btn btn-xs btn-soft" data-action="edit-lib-track" data-ref="${refId}">Editar</button>
                <button type="button" class="btn btn-xs btn-subtle" data-action="inspect-track" data-ref="${refId}">Tags</button>
                <button type="button" class="btn btn-xs btn-subtle lib-icon-action" data-action="reveal-track" data-ref="${refId}" title="Abrir na pasta">${ICONS.folder}</button>
              </div>
            </div>`;
          })
          .join("");

        return `
        <section class="artist-album-group">
          <div class="artist-album-head">
            <div class="artist-album-art" data-cover-tilt="14">${albCover ? `<img src="${this.esc(albCover)}" alt="" />` : ICONS.music}</div>
            <div>
              <h3>${this.esc(albName)}${albYear ? ` <span class="muted-sm">(${this.esc(albYear)})</span>` : ""}</h3>
              <span class="muted-sm">${albTracks.length} faixa${albTracks.length === 1 ? "" : "s"}</span>
            </div>
          </div>
          <div class="artist-album-rows">${rowsHtml}</div>
        </section>`;
      })
      .join("");

    box.innerHTML = `
      <div class="artist-detail-wrap" style="grid-column:1/-1;">
        <button type="button" class="btn btn-xs btn-subtle artist-back-btn" data-action="back-to-artists">← Todos os Artistas</button>
        <div class="artist-hero-banner">
          <div class="artist-hero-photo" data-cover-tilt="10">${heroPhoto ? `<img src="${this.esc(heroPhoto)}" alt="${this.esc(artistName)}" />` : ICONS.music}</div>
          <div class="artist-hero-meta">
            <span class="artist-hero-kicker">${this.esc(first.origin || "ACERVO")} · ARTISTA</span>
            <h2>${this.esc(artistName)}</h2>
            <p class="muted-sm">${tracks.length} faixa${tracks.length === 1 ? "" : "s"} · ${albumsMap.size} álbu${albumsMap.size === 1 ? "m" : "ns"} catalogados na sua biblioteca</p>
            <div class="hero-actions">
              <button type="button" class="btn btn-sm btn-primary" data-magnetic="0.24" data-action="play-artist-tracks" data-ref="${artistRef}">${ICONS.play}<span>Ouvir</span></button>
              <button type="button" class="btn btn-sm btn-soft" data-action="send-artist-to-playlists" data-ref="${artistRef}">Enviar para Playlists &amp; iPhone</button>
            </div>
          </div>
        </div>
        ${albumSectionsHtml}
      </div>`;

    if (window.StudioMotion) {
      window.StudioMotion.animateSubPanelEnter(box.querySelector(".artist-hero-banner"));
      if (typeof window.StudioMotion.animateCardsStagger === "function") {
        window.StudioMotion.animateCardsStagger(box, ".artist-album-group");
      }
      window.StudioMotion.refreshScene({ skipReveal: true });
    }
  },

  setLibraryViewMode(mode) {
    this.libViewMode = mode === "list" ? "list" : "grid";
    document.getElementById("btn-lib-view-grid").classList.toggle("active", this.libViewMode === "grid");
    document.getElementById("btn-lib-view-list").classList.toggle("active", this.libViewMode === "list");
    const box = document.getElementById("library-container");
    box.classList.toggle("list-mode", this.libViewMode === "list");
    if (window.StudioMotion) {
      window.StudioMotion.syncContainerGlider(
        document.querySelector(".lib-view-switch"),
        ".pill-tab",
        false
      );
      window.StudioMotion.animateCardsStagger(box, ".lib-card");
    }
  },

  renderLibraryList() {
    const box = document.getElementById("library-container");
    if (this.libShowArtistsView) {
      if (this.selectedArtistGalleryName) {
        this.renderArtistDetail(box, this.selectedArtistGalleryName);
      } else {
        this.renderArtistGallery(box);
      }
      return;
    }
    const filteredState =
      typeof this.getFilteredLibraryState === "function"
        ? this.getFilteredLibraryState()
        : { tracks: this.libraryCache || [] };
    const sorted = filteredState.tracks;

    if (typeof this.updatePlaylistExportButtons === "function") {
      this.updatePlaylistExportButtons(sorted.length);
    }

    this.clearScopeRefs("library");
    if (!sorted.length) {
      const hasAnyTracks = this.libraryCache.some((x) => x.exists);
      box.innerHTML = hasAnyTracks
        ? `<p style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:50px 0;">Nenhuma faixa encontrada para os filtros selecionados.</p>`
        : `<div style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:44px 16px;display:flex;flex-direction:column;align-items:center;gap:12px;"><p>Sua biblioteca ainda está vazia. Baixe uma música na tela Início ou escaneie arquivos soltos em <code>Músicas\\CentralDeMusica</code>.</p><button type="button" class="btn btn-soft btn-sm" data-action="switch-view" data-view="manager">Ir para Gestão &amp; Escanear Pasta</button></div>`;
      return;
    }

    const limit = this.libRenderLimit || 120;
    const visibleTracks = sorted.slice(0, limit);
    const cardsHtml = visibleTracks
      .map((t, idx) => {
        const refId = this.registerItemRef({
          file_path: t.file_path,
          title: t.title,
          artist: t.artist,
        }, "library");
        const artHtml = t.cover_url
          ? `<img src="${this.esc(t.cover_url)}" alt="Capa de ${this.esc(t.album)}" width="72" height="72" loading="lazy" decoding="async" /><div class="lib-art-play-ov">${ICONS.play}</div>`
          : `${ICONS.music}<div class="lib-art-play-ov">${ICONS.play}</div>`;
        const isSel = this.selectedLibraryPaths.has(t.file_path);
        const origLabel = t.origin === "Nacional" ? "NACIONAL" : "INTERNACIONAL";
        const idxLabel = String(idx + 1).padStart(2, "0");
        const durTxt = t.duration_sec > 0 ? this.fmtSec(t.duration_sec) : "";
        const cleanAlbum = (t.album || "Single").replace(new RegExp(`\\s*\\(${t.year}\\)\\s*$`), "");
        const yearSuffix = t.year ? ` · ${t.year}` : "";
        const formatShort = /flac/i.test(t.format || "")
          ? `FLAC · ${t.bitrate_kbps || 1000}k`
          : `MP3 · ${t.bitrate_kbps || 320}k`;

        const extBadge = (t.source_origin === "external" || t.needs_review)
          ? `<span class="mini-tag warn" title="Inserida Depois / Revisão Pendente">Externa</span>`
          : "";
        let covBadge = "";
        if (t.cover_quality === "missing") covBadge = `<span class="mini-tag danger">Sem Capa</span>`;
        else if (t.cover_quality === "non_square") covBadge = `<span class="mini-tag warn">Capa ≠ 1:1</span>`;

        let dupBadge = "";
        if (t.duplicate_flag) {
          const cls = t.duplicate_flag.classification;
          const bCls = cls === "exact_duplicate" ? "danger" : cls === "possible_duplicate" ? "warn" : "lrc";
          const bLbl = cls === "exact_duplicate" ? "Duplicata Exata" : cls === "possible_duplicate" ? "Possível Duplicata" : "Outra Versão";
          dupBadge = `<button type="button" class="mini-tag ${bCls} dup-btn" data-action="open-deduplicator" title="${this.esc((t.duplicate_flag.nuances || []).join(' • '))}">${bLbl}</button>`;
        }

        return `
        <article class="lib-card${isSel ? " is-selected" : ""}" data-track-path="${this.esc(t.file_path)}">
          <div class="lib-card-top">
            <div class="lib-art-stage" role="button" tabindex="0" data-action="play-track" data-ref="${refId}" aria-label="Reproduzir ${this.esc(t.title)}">
              <div class="lib-mini-vinyl" aria-hidden="true"></div>
              <div class="lib-art" data-cover-tilt="14">${artHtml}</div>
            </div>
            <div class="lib-info">
              <div class="lib-eyebrow-row">
                <span class="lib-track-eyebrow">${idxLabel} · ${origLabel}${this.esc(yearSuffix)}</span>
                <label class="lib-check-wrap" title="Selecionar para ações em lote ou montar álbum">
                  <input type="checkbox" class="lib-select-chk" ${isSel ? "checked" : ""} data-lib-check="${refId}" aria-label="Selecionar ${this.esc(t.title)}" />
                </label>
              </div>
              <strong class="lib-track-title" title="${this.esc(t.title)}">${this.esc(t.title)}</strong>
              <span class="lib-track-sub" title="${this.esc(t.artist)} — ${this.esc(cleanAlbum)}">${this.esc(t.artist)} <em class="lib-sub-sep">—</em> ${this.esc(cleanAlbum)}</span>
            </div>
          </div>

          <div class="lib-pills">
            <span class="mini-tag genre-tag">${this.esc(t.genre || "Pop & Rock")}</span>
            <span class="mini-tag spec-tag">${this.esc(formatShort)}</span>
            ${durTxt ? `<span class="mini-tag dur-tag">${this.esc(durTxt)}</span>` : ""}
            ${t.has_lrc ? '<span class="mini-tag lrc">.LRC</span>' : ""}
            ${extBadge}
            ${covBadge}
            ${dupBadge}
          </div>

          <div class="lib-btns">
            <button type="button" class="btn btn-xs btn-primary lib-play-cta" data-magnetic="0.22" data-action="play-track" data-ref="${refId}">${ICONS.play}<span>Ouvir</span></button>
            <div class="lib-action-cluster">
              <button type="button" class="btn btn-xs btn-soft" data-action="edit-lib-track" data-ref="${refId}" title="Editar Ficha, Auto-Completar e Capa 1:1">Editar</button>
              <button type="button" class="btn btn-xs btn-subtle" data-action="inspect-track" data-ref="${refId}" title="Inspecionar Tags ID3v2.4">Tags</button>
              <button type="button" class="btn btn-xs btn-subtle" data-action="open-spectrogram" data-ref="${refId}" title="Espectrograma Acústico 20kHz">20kHz</button>
              <button type="button" class="btn btn-xs btn-subtle lib-icon-action" data-action="reveal-track" data-ref="${refId}" title="Mostrar arquivo na pasta" aria-label="Mostrar ${this.esc(t.title)} na pasta">${ICONS.folder}</button>
              <button type="button" class="btn btn-xs btn-danger-ghost lib-icon-action" data-action="delete-track" data-ref="${refId}" title="Apagar arquivo da biblioteca" aria-label="Excluir ${this.esc(t.title)}">${ICONS.trash}</button>
            </div>
          </div>
        </article>`;
      })
      .join("");
    const loadMoreHtml = sorted.length > visibleTracks.length
      ? `<div style="grid-column:1/-1;display:flex;justify-content:center;padding:10px 0;"><button type="button" class="btn btn-soft btn-sm" data-action="load-more-library">Mostrar mais faixas (${sorted.length - visibleTracks.length} restantes)</button></div>`
      : "";
    box.innerHTML = cardsHtml + loadMoreHtml;
    if (window.StudioMotion) {
      if (typeof window.StudioMotion.animateCardsStagger === "function") {
        window.StudioMotion.animateCardsStagger(box, ".lib-card");
      }
      window.StudioMotion.refreshScene();
    }
  },

  updateLibraryBatchBar() {
    const bar = document.getElementById("lib-batch-bar");
    const cntEl = document.getElementById("lib-batch-count");
    const cnt = this.selectedLibraryPaths.size;
    if (bar) bar.classList.toggle("hidden", cnt === 0);
    if (cntEl) cntEl.textContent = `${cnt} faixa(s) selecionada(s)`;
  },

  toggleLibraryCardSelect(filePath, checked) {
    if (checked) this.selectedLibraryPaths.add(filePath);
    else this.selectedLibraryPaths.delete(filePath);
    this.updateLibraryBatchBar();
    document.querySelectorAll(".lib-card").forEach((card) => {
      if (card.getAttribute("data-track-path") === filePath) {
        card.classList.toggle("is-selected", !!checked);
      }
    });
  },

  clearLibrarySelection() {
    this.selectedLibraryPaths.clear();
    this.updateLibraryBatchBar();
    this.renderLibraryList();
  },

  async batchEnrichSelectedTracks(organizeFiles = false) {
    const paths = Array.from(this.selectedLibraryPaths);
    if (!paths.length) return;
    this.showToast(`Processando ${paths.length} faixa(s) (Ficha Oficial + Capa 1:1 + Letra)...`, "info");
    await this.api("batch_enrich_tracks", paths, true, true, organizeFiles);
    setTimeout(() => this.loadLibrary(false), 1800);
  },

  async openLibraryTrackEditor(filePath) {
    const res = await this.api("get_track_details", filePath);
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Não foi possível abrir os dados da faixa.", "error");
      return;
    }
    this.editingTrackPath = res.file_path;
    this.setDrawerMode("library");
    document.getElementById("drawer-file-subtitle").textContent = `${res.file_name} • ${res.format}${res.bitrate_kbps ? ` (${res.bitrate_kbps} kbps)` : ""}`;
    document.getElementById("ed-title").value = res.title || "";
    document.getElementById("ed-artist").value = res.artist || "";
    document.getElementById("ed-album-artist").value = res.album_artist || "";
    document.getElementById("ed-album").value = res.album || "";
    document.getElementById("ed-composer").value = res.composer || "";
    document.getElementById("ed-year").value = res.year || "";
    document.getElementById("ed-orig-year").value = res.orig_year || "";
    document.getElementById("ed-origin").value = res.origin || "";
    document.getElementById("ed-genre").value = res.genre || "";
    document.getElementById("ed-isrc").value = res.isrc || "";
    document.getElementById("ed-bpm").value = res.bpm || "";
    document.getElementById("ed-key").value = res.key || "";
    document.getElementById("ed-lyrics").value = res.synced_lyrics || "";

    const covImg = document.getElementById("drawer-cover-img");
    const covPh = document.getElementById("drawer-cover-ph");
    const covInfo = document.getElementById("drawer-cover-info");
    if (res.cover_b64) {
      covImg.src = res.cover_b64;
      covImg.classList.remove("hidden");
      covPh.classList.add("hidden");
    } else {
      covImg.classList.add("hidden");
      covPh.classList.remove("hidden");
    }
    covInfo.textContent = `Capa atual: ${res.cover_dims || "Ausente"} (${res.cover_quality === "ok" ? "1:1 OK" : res.cover_quality === "non_square" ? "Não 1:1 — será ajustada" : "Pendente"})`;
    this.toggleDrawer(true, "library");
  },

  async pickEditingTrackCover() {
    if (!this.editingTrackPath) return;
    const r = await this.api("pick_track_cover", this.editingTrackPath);
    if (r && r.ok && r.cover_b64) {
      const covImg = document.getElementById("drawer-cover-img");
      const covPh = document.getElementById("drawer-cover-ph");
      covImg.src = r.cover_b64;
      covImg.classList.remove("hidden");
      covPh.classList.add("hidden");
      document.getElementById("drawer-cover-info").textContent = `Nova capa: ${r.cover_dims || "800×800"} (1:1 OK)`;
    }
  },

  async autocompleteEditingTrack() {
    if (!this.editingTrackPath) return;
    this.showToast("Consultando Deezer, iTunes BR & MusicBrainz...", "info");
    const r = await this.api(
      "autocomplete_track_metadata",
      this.editingTrackPath,
      document.getElementById("ed-artist").value.trim(),
      document.getElementById("ed-title").value.trim()
    );
    if (!r || !r.ok) {
      this.showToast((r && r.error) || "Nenhuma ficha encontrada.", "warning");
      return;
    }
    if (r.title) document.getElementById("ed-title").value = r.title;
    if (r.artist) document.getElementById("ed-artist").value = r.artist;
    if (r.album_artist) document.getElementById("ed-album-artist").value = r.album_artist;
    if (r.album) document.getElementById("ed-album").value = r.album;
    if (r.composer) document.getElementById("ed-composer").value = r.composer;
    if (r.year) document.getElementById("ed-year").value = r.year;
    if (r.orig_year) document.getElementById("ed-orig-year").value = r.orig_year;
    if (r.origin) document.getElementById("ed-origin").value = r.origin;
    if (r.genre) document.getElementById("ed-genre").value = r.genre;
    if (r.isrc) document.getElementById("ed-isrc").value = r.isrc;
    if (r.bpm) document.getElementById("ed-bpm").value = r.bpm;
    if (r.cover_b64) {
      const covImg = document.getElementById("drawer-cover-img");
      const covPh = document.getElementById("drawer-cover-ph");
      covImg.src = r.cover_b64;
      covImg.classList.remove("hidden");
      covPh.classList.add("hidden");
      document.getElementById("drawer-cover-info").textContent = `Capa oficial: ${r.cover_dims || "800×800"} (1:1 OK)`;
    }
    this.showToast(`Ficha carregada via ${r.source}. Clique em Salvar para gravar no arquivo!`, "success");
  },

  async fetchEditingTrackLyrics() {
    if (!this.editingTrackPath) return;
    this.showToast("Buscando letra sincronizada no LRCLIB...", "info");
    const r = await this.api(
      "fetch_track_lyrics",
      this.editingTrackPath,
      document.getElementById("ed-artist").value.trim(),
      document.getElementById("ed-title").value.trim(),
      document.getElementById("ed-origin").value
    );
    if (!r || !r.ok) {
      this.showToast((r && r.error) || "Letra não encontrada.", "warning");
      return;
    }
    if (r.is_instrumental && !r.lyrics) {
      document.getElementById("ed-instrumental").checked = true;
      this.showToast("Faixa identificada como instrumental.", "info");
      return;
    }
    document.getElementById("ed-lyrics").value = r.lyrics || "";
    this.showToast("Letra carregada! Clique em Salvar para embutir no arquivo.", "success");
  },

  playEditingTrack() {
    if (!this.editingTrackPath) return;
    this.playTrack(
      this.editingTrackPath,
      document.getElementById("ed-title").value.trim(),
      document.getElementById("ed-artist").value.trim()
    );
  },

  async saveEditingTrackMetadata() {
    if (!this.editingTrackPath) return;
    const payload = {
      title: document.getElementById("ed-title").value.trim(),
      artist: document.getElementById("ed-artist").value.trim(),
      album_artist: document.getElementById("ed-album-artist").value.trim(),
      album: document.getElementById("ed-album").value.trim(),
      composer: document.getElementById("ed-composer").value.trim(),
      year: document.getElementById("ed-year").value.trim(),
      orig_year: document.getElementById("ed-orig-year").value.trim(),
      origin: document.getElementById("ed-origin").value,
      genre: document.getElementById("ed-genre").value.trim(),
      isrc: document.getElementById("ed-isrc").value.trim(),
      bpm: document.getElementById("ed-bpm").value.trim(),
      key: document.getElementById("ed-key").value.trim(),
      synced_lyrics: document.getElementById("ed-lyrics").value,
      is_instrumental: document.getElementById("ed-instrumental").checked,
      compilation: document.getElementById("ed-compilation").checked,
      explicit: document.getElementById("ed-explicit").checked,
    };
    const reorganize = document.getElementById("ed-reorganize-on-save").checked;
    const res = await this.api("save_track_metadata", this.editingTrackPath, payload, reorganize);
    if (res && res.ok) {
      this.toggleDrawer(false);
      if (this.activeView === "library") await this.loadLibrary(false);
      if (this.activeView === "manager") {
        await this.scanStagingInbox(false);
      }
    } else if (res && res.error) {
      this.showToast(res.error, "error");
    }
  },

  openAlbumBuilderWithSelected() {
    const selectedObjs = this.libraryCache.filter((t) => this.selectedLibraryPaths.has(t.file_path));
    this.switchView("manager");
    this.switchManagerTab("builder");
    selectedObjs.forEach((t) => this.addTrackToBuilderObj(t));
    this.renderBuilderSelectedTracks();
  },

  async inspectTrack(filePath) {
    const res = await this.api("inspect_tags", filePath);
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Erro ao inspecionar tags.", "error");
      return;
    }
    const rep = res.report;
    const rows = Object.entries(rep.tags || {})
      .map(([k, v]) => `<tr><td>${this.esc(k)}</td><td>${this.esc(String(v))}</td></tr>`)
      .join("");
    this.openInspectorModal(
      `Auditoria de Tags (${rep.standard || rep.format}) — ${rep.file_name}`,
      `<table class="tag-table">${rows}</table>`
    );
  },

  async openSpectrogram(filePath) {
    this.showToast("Renderizando espectrograma de alta resolução via FFmpeg...", "info");
    const res = await this.api("generate_spectrogram", filePath);
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Falha ao gerar espectrograma.", "error");
      return;
    }
    this.openInspectorModal(
      `Espectrograma Acústico (0 – 22 kHz) — ${res.file_name}`,
      `<img src="${this.esc(res.image_url)}" style="width:100%;border-radius:10px;border:1px solid var(--border-subtle);" alt="Spectrogram" />`
    );
  },

  async openSystemDiagnostics() {
    this.showToast("Verificando FFmpeg, yt-dlp, SQLite e conectividade...", "info");
    const res = await this.api("get_dashboard", true);
    if (!res || !res.diagnostics) {
      this.showToast("Não foi possível carregar o diagnóstico do sistema.", "error");
      return;
    }
    const checks = res.diagnostics.checks || [];
    const logs = (res.diagnostics.recent_logs || []).slice(-12);
    const checksHtml = checks
      .map(
        (c) => `
      <div class="diag-item">
        <div>
          <strong>${this.esc(c.name)}</strong><br/>
          <small class="muted-sm">${this.esc(c.detail)}</small>
        </div>
        <span class="diag-status ${this.esc(c.status)}">${this.esc(c.status)}</span>
      </div>`
      )
      .join("");
    const logsHtml = logs.length
      ? `<pre class="code-textarea" style="height:140px;overflow:auto;margin-top:12px;">${this.esc(logs.join("\n"))}</pre>`
      : "";
    const actionsHtml = `<div style="margin-top:12px;display:flex;justify-content:flex-end;"><button type="button" class="btn btn-soft btn-sm" data-action="export-diagnostics-bundle">Exportar Diagnóstico (.zip)</button></div>`;
    this.openInspectorModal("Saúde & Diagnóstico do Sistema", `${checksHtml}${logsHtml}${actionsHtml}`);
  },

  async exportDiagnosticsBundle() {
    this.showToast("Gerando pacote de diagnóstico (.zip)...", "info");
    const res = await this.api("export_diagnostics_bundle");
    if (!res || !res.ok) {
      this.showToast((res && res.error) || "Falha ao exportar pacote de diagnóstico.", "error");
    }
  },

  openDeduplicatorModal() {
    this.switchView("manager");
    this.switchManagerTab("duplicates");
  },

  async exportCatalog() { await this.api("export_catalog"); },
  async verifyIntegrity() { await this.api("verify_integrity"); },

  async checkForUpdates() {
    this.showToast("Consultando último release no GitHub...", "info");
    const res = await this.api("check_for_updates");
    if (!res) return;
    if (res.ok && res.update_available) {
      const notes = res.release_notes ? `<pre class="code-textarea" style="height:120px;overflow:auto;margin-top:8px;">${this.esc(res.release_notes)}</pre>` : "";
      this.openInspectorModal(
        `Atualização Disponível — v${res.latest_version}`,
        `<p>Versão instalada: <strong>v${this.esc(res.current_version)}</strong> → Nova versão: <strong>v${this.esc(res.latest_version)}</strong></p>${notes}<p class="muted-sm" style="margin-top:10px;">Acesse: <code>${this.esc(res.release_url)}</code></p>`
      );
    }
  },

  bindShortcuts() {
    window.addEventListener("keydown", (e) => {
      if (e.key === "Alt") {
        document.body.classList.add("is-alt-held");
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        this.openCommandPalette();
      } else if (e.key === "Escape") {
        document.body.classList.remove("is-alt-held");
        this.closeModals();
        this.toggleDrawer(false);
        this.toggleDockLyrics(false);
        this.toggleDockEq(false);
      } else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        this.startQueue();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        if (this.activeView === "library") document.getElementById("library-search-input").focus();
        else document.getElementById("queue-filter-input").focus();
      } else if (e.altKey && e.key === "ArrowLeft") {
        e.preventDefault();
        this.navigateHistory(-1);
      } else if (e.altKey && e.key === "ArrowRight") {
        e.preventDefault();
        this.navigateHistory(1);
      } else if (e.altKey && ["1", "2", "3", "4"].includes(e.key)) {
        e.preventDefault();
        const views = ["home", "library", "manager", "settings"];
        this.switchView(views[parseInt(e.key, 10) - 1]);
      }
    });
    window.addEventListener("keyup", (e) => {
      if (e.key === "Alt" || !e.altKey) {
        document.body.classList.remove("is-alt-held");
      }
    });
    window.addEventListener("blur", () => {
      document.body.classList.remove("is-alt-held");
    });
  },
};

Object.assign(
  App,
  window.StudioAudioMixin || {},
  window.StudioPlaylistExportMixin || {},
  window.StudioPlaylistsMixin || {},
  window.StudioModalsMixin || {},
  window.StudioManagerMixin || {}
);
window.App = App;

// Cursor-centered expanding Deep Petrol -> White spherical hover tracker
const GRADIENT_HOVER_SEL = [
  ".btn",
  ".stage-tab",
  ".cmd-trigger",
  ".ghost-icon-btn",
  ".nav-btn",
  ".seg-btn",
  ".pill-tab",
  ".eq-preset-pill",
  ".scroll-top-btn",
  ".play-circle-btn",
  ".dock-step-btn",
  ".topbar-crumb-btn",
  ".topbar-clip-pill",
].join(", ");

const applySphereOrigin = (el, clientX, clientY) => {
  if (!el || el.disabled || el.getAttribute("aria-disabled") === "true") return;
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return;
  const x = Math.max(0, Math.min(r.width, clientX - r.left));
  const y = Math.max(0, Math.min(r.height, clientY - r.top));
  const dx = Math.max(x, r.width - x);
  const dy = Math.max(y, r.height - y);
  const diameter = Math.max(56, Math.ceil(Math.hypot(dx, dy) * 2.36));
  el.style.setProperty("--hx", `${x.toFixed(1)}px`);
  el.style.setProperty("--hy", `${y.toFixed(1)}px`);
  el.style.setProperty("--hd", `${diameter}px`);
};

let _hoverMoveRaf = 0;
let _hoverPendingEl = null;
let _hoverPendingX = 0;
let _hoverPendingY = 0;

document.addEventListener(
  "pointerenter",
  (e) => {
    const el = e.target && e.target.closest ? e.target.closest(GRADIENT_HOVER_SEL) : null;
    if (!el) return;
    // Apply synchronously on entry so the sphere expands from the exact entry pixel on frame 1
    applySphereOrigin(el, e.clientX, e.clientY);
  },
  true
);

document.addEventListener(
  "pointermove",
  (e) => {
    const el = e.target && e.target.closest ? e.target.closest(GRADIENT_HOVER_SEL) : null;
    if (!el) return;
    _hoverPendingEl = el;
    _hoverPendingX = e.clientX;
    _hoverPendingY = e.clientY;
    if (_hoverMoveRaf) return;
    _hoverMoveRaf = window.requestAnimationFrame(() => {
      _hoverMoveRaf = 0;
      if (_hoverPendingEl) {
        applySphereOrigin(_hoverPendingEl, _hoverPendingX, _hoverPendingY);
      }
    });
  },
  { passive: true }
);

document.addEventListener("DOMContentLoaded", () => App.init());

