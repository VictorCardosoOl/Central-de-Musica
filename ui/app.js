/* Central Studio — Frontend Controller & WebAudio DSP Engine (CSP-Safe) */

const ICONS = {
  retry: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>`,
  play: `<svg viewBox="0 0 24 24" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4" fill="currentColor" stroke="none"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  edit: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`,
  check: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
  alert: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`,
  close: `<svg viewBox="0 0 24 24" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
  music: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`,
  tag: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/></svg>`,
};

const QUALITY_OPTIONS = {
  musica: [
    "MP3 320 kbps (Alta Fidelidade)",
    "MP3 192 kbps (Equilibrado)",
    "FLAC Lossless (Qualidade Estúdio)",
    "M4A / AAC 256 kbps (Padrão Apple)",
    "OPUS 160 kbps (Alta Eficiência)",
  ],
  video: [
    "MP4 Melhor Resolução (4K / 1080p)",
    "MP4 Full HD (1080p)",
    "MP4 HD (720p)",
    "MP4 Compacto (480p)",
  ],
};

const DSP_SWITCH_DEFS = [
  ["auto_watch_external_files", "Detectar e aplicar tags em CDs e arquivos colados na biblioteca", false],
  ["auto_clean_title", "Limpar títulos poluídos ('Official Video', '4K', feat.)", false],
  ["auto_lyrics_lrclib", "Baixar letras sincronizadas (.LRC) automaticamente via LRCLIB", false],
  ["auto_catalog_tags", "Completar ficha e capa 1000x1000 oficial (Deezer / iTunes / MusicBrainz)", false],
  ["measure_lufs", "Medir volume real EBU R128 (ReplayGain / LUFS) via FFmpeg", true],
  ["detect_bpm_key", "Estimar ritmo (BPM) e Tom Harmônico (Camelot Wheel)", true],
  ["trim_silence", "Cortar silêncio inicial/final + entrada suave (Fade-In)", true],
  ["active_loudnorm", "Aplicar normalização física -14 LUFS direto no áudio", true],
  ["write_plex_assets", "Gerar cover.jpg, folder.jpg e album.nfo (Plex / Jellyfin / Kodi)", true],
  ["split_chapters", "Dividir álbuns ou shows longos com capítulos em faixas separadas", true],
  ["generate_cue", "Gerar arquivo .CUE (Gapless) quando não dividir capítulos", true],
  ["sponsorblock", "Pular intros e conversas não-musicais (SponsorBlock)", true],
  ["skip_history_duplicates", "Desmarcar faixas que já existem no histórico SQLite", false],
  ["export_m3u8", "Exportar playlist .M3U8 ao concluir listas ou álbuns", false],
  ["download_subtitles", "Baixar legendas .SRT no modo Vídeo (MP4)", false],
];

const COMMANDS = [
  { label: "Ir para Início & Fila", shortcut: "Alt+1", run: () => App.switchView("home") },
  { label: "Abrir Minha Biblioteca Musical", shortcut: "Alt+2", run: () => App.switchView("library") },
  { label: "Abrir Gestão da Biblioteca (Novos, Versões & Álbuns)", shortcut: "Alt+3", run: () => App.switchView("manager") },
  { label: "Montar Álbum Personalizado / Unificar Músicas do Artista", shortcut: "Álbum", run: () => { App.switchView("manager"); App.switchManagerTab("builder"); } },
  { label: "Escanear Novos & Soltos na Pasta CentralDeMusica", shortcut: "Scan", run: () => { App.switchView("manager"); App.switchManagerTab("inbox"); App.scanStagingInbox(true); } },
  { label: "Colar Link da Área de Transferência e Analisar", shortcut: "Ctrl+V", run: () => App.pasteToOmnibox() },
  { label: "Importar e Organizar Pasta de CD do PC", shortcut: "CD", run: () => App.pickCdFolder() },
  { label: "Analisar Duplicatas, Regravações & Parcerias", shortcut: "Versões", run: () => App.openDeduplicatorModal() },
  { label: "Verificar Saúde do Sistema (FFmpeg / Banco / Rede)", shortcut: "Diag", run: () => App.openSystemDiagnostics() },
  { label: "Verificar Integridade Criptográfica SHA-256", shortcut: "SHA256", run: () => App.verifyIntegrity() },
];

if (typeof window !== "undefined" && !window.pywebview) {
  window.pywebview = {
    api: new Proxy(
      {},
      {
        get(_target, prop) {
          if (typeof prop !== "string" || prop === "then") return undefined;
          return async (...args) => {
            const response = await fetch("/api/rpc", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ method: prop, args }),
            });
            if (!response.ok) {
              throw new Error(`HTTP ${response.status}`);
            }
            return await response.json();
          };
        },
      }
    ),
  };
}

const App = {
  state: null,
  activeView: "home",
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
  _librarySearchTimer: null,
  _confirmCallback: null,
  _actionItems: new Map(),
  _actionScopes: new Map(),
  _actionSeq: 0,
  _pollInFlight: false,
  _pollTimer: null,
  _lastApiErrorToastTs: 0,
  _lastComplexity: "",
  _managerInitialized: false,
  _tiltRafId: null,

  async api(method, ...args) {
    if (window.pywebview && window.pywebview.api && window.pywebview.api[method]) {
      try {
        return await window.pywebview.api[method](...args);
      } catch (err) {
        console.error(`[StudioAPI:${method}]`, err);
        const now = Date.now();
        if (method !== "get_snapshot" && now - this._lastApiErrorToastTs > 6000) {
          this._lastApiErrorToastTs = now;
          this.showToast(`Falha na comunicação (${method}). Tente novamente.`, "error");
        }
        return null;
      }
    }
    return null;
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

    const scheduleNextPoll = () => {
      if (this._pollTimer) clearTimeout(this._pollTimer);
      const isBusy = !!(this.state && (this.state.is_processing || this.state.is_analyzing));
      const delayMs = isBusy ? 650 : 2200;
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
      if (!document.hidden && window.pywebview && !this._pollInFlight) {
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
      // Pre-warm library cache in background for instant 120Hz view transitions
      setTimeout(() => {
        if (!this.libraryCache.length) {
          this.api("get_library", "", false).then((tracks) => {
            if (Array.isArray(tracks) && tracks.length && !this.libraryCache.length) {
              this.libraryCache = tracks;
            }
          });
        }
      }, 120);
    };

    if (window.pywebview) {
      startPolling();
    } else {
      window.addEventListener("pywebviewready", startPolling);
    }
  },

  bindCoverTilt3D() {
    let activeBox = null;
    let pendingX = 0;
    let pendingY = 0;

    const updateTiltFrame = () => {
      this._tiltRafId = null;
      if (!activeBox) return;
      const rect = activeBox.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const normX = Math.max(-0.5, Math.min(0.5, (pendingX - rect.left) / rect.width - 0.5));
      const normY = Math.max(-0.5, Math.min(0.5, (pendingY - rect.top) / rect.height - 0.5));
      const rotX = (-normY * 22).toFixed(2);
      const rotY = (normX * 22).toFixed(2);
      const glareX = ((normX + 0.5) * 100).toFixed(1);
      const glareY = ((normY + 0.5) * 100).toFixed(1);

      activeBox.classList.add("is-tilting");
      activeBox.style.setProperty("--tilt-rx", `${rotX}deg`);
      activeBox.style.setProperty("--tilt-ry", `${rotY}deg`);
      activeBox.style.setProperty("--glare-x", `${glareX}%`);
      activeBox.style.setProperty("--glare-y", `${glareY}%`);
      activeBox.style.transform = `perspective(1000px) rotateX(${rotX}deg) rotateY(${rotY}deg) scale3d(1.05, 1.05, 1) rotateZ(1deg)`;
    };

    const resetBoxTilt = (box) => {
      if (!box) return;
      box.classList.remove("is-tilting");
      box.style.setProperty("--tilt-rx", "0deg");
      box.style.setProperty("--tilt-ry", "0deg");
      box.style.removeProperty("transform");
    };

    document.addEventListener(
      "pointermove",
      (e) => {
        if (e.pointerType === "touch") return;
        const box = e.target.closest(".cover-box");
        if (!box) {
          if (activeBox) {
            resetBoxTilt(activeBox);
            activeBox = null;
          }
          return;
        }
        if (activeBox && activeBox !== box) {
          resetBoxTilt(activeBox);
        }
        activeBox = box;
        pendingX = e.clientX;
        pendingY = e.clientY;
        if (this._tiltRafId === null) {
          this._tiltRafId = requestAnimationFrame(updateTiltFrame);
        }
      },
      { passive: true }
    );

    document.querySelectorAll(".cover-box").forEach((box) => {
      box.addEventListener(
        "mouseleave",
        () => {
          resetBoxTilt(box);
          if (activeBox === box) activeBox = null;
        },
        { passive: true }
      );
    });
  },

  loadFontsDeferred() {
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      return;
    }
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400..700;1,9..40,400..700&family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap";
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
    });
    document.getElementById("lib-filter-artist").addEventListener("change", (e) => {
      this.libArtistFilter = e.target.value;
      this.renderLibraryList();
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
    document.getElementById("cfg-theme").addEventListener("change", (e) => {
      this.changeTheme(e.target.value);
    });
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
    document.getElementById("cmd-search-input").addEventListener("input", (e) => this.filterCommands(e.target.value));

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
      }
    });

    document.addEventListener("input", (e) => {
      const el = e.target;
      if (el.dataset && el.dataset.extraUrlIdx !== undefined) {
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
      case "switch-view": this.switchView(target.dataset.view); break;
      case "toggle-mobile-nav": this.toggleMobileNav(); break;
      case "close-mobile-nav": this.toggleMobileNav(false); break;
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
      case "set-lib-view-mode": this.setLibraryViewMode(target.dataset.mode); break;
      case "lib-batch-enrich": this.batchEnrichSelectedTracks(false); break;
      case "lib-batch-organize": this.batchEnrichSelectedTracks(true); break;
      case "lib-clear-selection": this.clearLibrarySelection(); break;
      case "edit-lib-track":
        if (item) this.openLibraryTrackEditor(item.file_path);
        break;
      case "sync-library": this.syncLibraryNow(); break;
      case "open-deduplicator": this.openDeduplicatorModal(); break;
      case "export-catalog": this.exportCatalog(); break;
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
      case "toggle-audio-play": this.toggleAudioPlay(); break;
      case "toggle-dock-lyrics": this.toggleDockLyrics(); break;
      case "toggle-dock-eq": this.toggleDockEq(); break;
      case "apply-eq-preset": this.applyEqPreset(target.dataset.preset); break;
      case "seek-lyric-line": this.seekLyricLine(parseFloat(target.dataset.timeMs || "0")); break;
      case "pause-resume-queue": this.pauseResumeQueue(); break;
      case "cancel-queue": this.cancelQueue(); break;
      case "start-queue": this.startQueue(); break;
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
    this.state = snap;

    (snap.toasts || []).forEach((t) => this.showToast(t.message, t.kind));

    const activeTheme = snap.settings.theme_palette || "alabaster";
    document.documentElement.setAttribute("data-theme", activeTheme);
    const metaTheme = document.getElementById("meta-theme-color");
    if (metaTheme) {
      const themeColors = { alabaster: "#F4F3EF", crystal: "#0B0C0E", editorial: "#F2F4F2" };
      metaTheme.setAttribute("content", themeColors[activeTheme] || "#F4F3EF");
    }
    const libCnt = snap.library_count || 0;
    document.getElementById("nav-lib-count").textContent = libCnt;
    const mobLibCount = document.getElementById("mob-lib-count");
    if (mobLibCount) mobLibCount.textContent = libCnt;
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
    badgeEl.textContent = snap.status.badge || "PRONTO";
    badgeEl.className = "status-pill";
    if (snap.status.kind === "success") badgeEl.classList.add("is-success");
    else if (snap.status.kind === "warning") badgeEl.classList.add("is-warning");
    else if (snap.status.kind === "error") badgeEl.classList.add("is-error");

    document.getElementById("dock-status-text").textContent = snap.status.text || "";
    const pct = Math.round((snap.status.progress || 0) * 100);
    document.getElementById("dock-status-pct").textContent = `${pct}%`;
    const fillEl = document.getElementById("dock-progress-fill");
    fillEl.style.width = `${pct}%`;
    fillEl.classList.toggle("is-done", !snap.is_processing && snap.status.kind === "success" && pct >= 100);
    fillEl.classList.toggle("is-error", !snap.is_processing && snap.status.kind === "error");

    const dotEl = document.getElementById("stage-dot-pending");
    if (dotEl) dotEl.classList.toggle("is-pulsing", !!snap.is_processing);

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
      btnStart.textContent = "Processando...";
    } else {
      btnPause.classList.add("hidden");
      btnCancel.classList.add("hidden");
      btnStart.disabled = false;
      const ext = this.getSelectedExt(snap.settings);
      const pendingSelected = snap.collection
        ? snap.collection.items.filter((i) => i.selected && i.state !== "done").length
        : 0;
      btnStart.textContent = pendingSelected > 0 ? `Baixar ${ext} (${pendingSelected})` : `Baixar ${ext}`;
    }

    if (initial) {
      this.populateSettingsControls(snap);
    }

    if (!this.editorDirty && this.drawerMode === "queue") {
      this.populateEditorFields(snap.editor, snap.settings);
    }
    const nextComp = snap.settings.ui_complexity || "Simples";
    if (initial || nextComp !== this._lastComplexity) {
      this._lastComplexity = nextComp;
      this.applyComplexityLabels(nextComp);
    }

    const justFinished = this.wasProcessing && !snap.is_processing;
    this.wasProcessing = !!snap.is_processing;
    if (justFinished && snap.collection) {
      const pendingNow = (snap.collection.items || []).filter((it) => it.state !== "done");
      const doneNow = (snap.collection.items || []).filter((it) => it.state === "done");
      if (pendingNow.length === 0 && doneNow.length > 0) {
        this.setQueueStage("completed");
      }
    }

    this.renderCompletionBanner(snap.last_batch_summary);
    this.renderHomeWorkspace(snap);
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
    document.getElementById("cfg-theme").value = s.theme_palette || "alabaster";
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
    document.querySelectorAll("#sidebar-mode-seg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    const opts = QUALITY_OPTIONS[mode] || QUALITY_OPTIONS.musica;
    const sel = document.getElementById("sidebar-quality-select");
    sel.innerHTML = opts.map((o) => `<option value="${this.esc(o)}">${this.esc(o)}</option>`).join("");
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
    const seenPaths = new Set();
    const seenIds = new Set();
    const merged = [];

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
          is_instrumental: !!it.is_instrumental,
          composer: it.composer || "",
          format: it.format || "",
          status_text: it.status_text || "Concluído",
          from_collection: true,
        });
      });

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
        is_instrumental: !!sc.is_instrumental,
        composer: sc.composer || "",
        format: sc.format || "",
        status_text: sc.completed_at ? `Salvo às ${sc.completed_at}` : "Concluído",
        from_collection: false,
      });
    });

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
    const badgeFailed = document.getElementById("badge-failed-count");
    const badgeCompleted = document.getElementById("badge-completed-count");
    if (badgePending) badgePending.textContent = String(pendingItems.length);
    if (badgeCompleted) badgeCompleted.textContent = String(completedPool.length);
    if (badgeFailed) {
      badgeFailed.textContent = `${failedCount} erro${failedCount === 1 ? "" : "s"}`;
      badgeFailed.classList.toggle("hidden", failedCount === 0);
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
      rows: filtered.map((x) => [
        x.item_id,
        x.selected,
        x.state,
        Math.round((x.progress || 0) * 100),
        x.status_text,
        x.in_history,
        x.rel_path,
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
      container.innerHTML = `<p class="muted-sm" style="grid-column:1/-1;text-align:center;padding:34px 12px;">${emptyMsg}</p>`;
      return;
    }

    if (this.queueStage === "completed") {
      container.innerHTML = filtered
        .map((it, idx) => {
          const refId = this.registerItemRef({
            item_id: it.item_id,
            file_path: it.file_path || "",
            folder_path: it.folder_path || "",
            title: it.title || "",
            artist: it.artist || "",
          }, "queue");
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
          const delayMs = Math.min(idx, 12) * 45;
          return `
          <div class="queue-row is-done" style="--stagger-idx:${idx};transition-delay:${delayMs}ms;">
            <div class="queue-row-top">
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
      .map((it, idx) => {
        const refId = this.registerItemRef({ item_id: it.item_id }, "queue");
        const isError = it.state === "error";
        const isActive = it.state === "active";
        const badgeCls = isError ? "q-badge error" : it.in_history ? "q-badge done" : "q-badge";
        const badgeTxt = isError ? "Erro" : it.in_history ? "Na Biblioteca" : it.category;
        const pct = Math.round((it.progress || 0) * 100);
        const rowCls = isError ? "queue-row is-error" : "queue-row";
        const fillCls = isError ? "q-bar-fill error" : "q-bar-fill";
        const barW = isError ? 100 : pct;
        const delayMs = Math.min(idx, 12) * 45;

        const retryBtn = isError
          ? `<button type="button" class="btn btn-xs btn-danger-soft" ${this.state.is_processing ? "disabled" : ""} data-action="retry-item" data-ref="${refId}">${ICONS.retry}<span>Tentar novamente</span></button>`
          : "";

        return `
        <div class="${rowCls}" style="--stagger-idx:${idx};transition-delay:${delayMs}ms;">
          <div class="queue-row-top">
            <input type="checkbox" ${it.selected ? "checked" : ""} ${isActive ? "disabled" : ""} data-queue-check="${refId}" aria-label="Selecionar ${this.esc(it.title)}" />
            <span class="${badgeCls}">${this.esc(badgeTxt)}</span>
            <div class="q-title-wrap">
              <span class="q-title" role="button" tabindex="0" data-action="edit-queue-item" data-ref="${refId}">${String(it.index).padStart(2, "0")}. ${this.esc(it.uploader)} — ${this.esc(it.title)}</span>
              ${isError && it.error_detail ? `<span class="q-error-msg">${this.esc(it.error_detail)}</span>` : ""}
            </div>
            <span class="q-status">${this.esc(it.status_text)}</span>
            <div class="q-row-actions">
              ${retryBtn}
              <button type="button" class="btn btn-xs btn-subtle" data-action="edit-queue-item" data-ref="${refId}" title="Editar Metadados desta faixa" aria-label="Editar metadados de ${this.esc(it.title)}">${ICONS.edit}</button>
            </div>
          </div>
          <div class="q-bar"><div class="${fillCls}" style="width:${barW}%"></div></div>
        </div>`;
      })
      .join("");
    this.animateQueueRowsEntrance(container);
  },

  animateQueueRowsEntrance(container) {
    if (!container) return;
    const rows = container.querySelectorAll(".queue-row");
    if (!rows.length) return;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        rows.forEach((row) => row.classList.add("is-visible"));
      });
    });
  },

  async retryQueueItem(itemId) {
    const res = await this.api("retry_queue_item", itemId);
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    } else {
      this.setQueueStage("pending");
    }
  },

  async retryFailedItems() {
    const res = await this.api("retry_failed_items");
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

  toggleMobileNav(forceOpen = null) {
    const sidebar = document.getElementById("app-sidebar");
    const shell = document.querySelector(".app-shell");
    const backdrop = document.getElementById("sidebar-backdrop");
    const btn = document.getElementById("btn-mobile-menu");
    if (!sidebar) return;

    const isMobileViewport = window.innerWidth <= 820;
    if (!isMobileViewport) {
      if (forceOpen === false) return;
      if (shell) {
        const collapsed = shell.classList.toggle("sidebar-collapsed");
        if (btn) btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      }
      if (backdrop) backdrop.classList.add("hidden");
      return;
    }

    const wasOpen = sidebar.classList.contains("open");
    const nextOpen = forceOpen === null ? !wasOpen : Boolean(forceOpen);
    sidebar.classList.toggle("open", nextOpen);
    if (backdrop) backdrop.classList.toggle("hidden", !nextOpen);
    if (btn) btn.setAttribute("aria-expanded", nextOpen ? "true" : "false");
    if (window.StudioA11y) {
      if (nextOpen && !wasOpen) {
        window.StudioA11y.trapFocus(sidebar, btn);
      } else if (!nextOpen && wasOpen) {
        window.StudioA11y.releaseFocus();
      }
    }
  },

  switchView(viewKey) {
    if (!viewKey) return;
    this.activeView = viewKey;
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewKey}`));
    document.querySelectorAll(".nav-btn, .mobile-nav-item").forEach((b) => {
      const isAct = b.dataset.view === viewKey;
      b.classList.toggle("active", isAct);
      if (isAct) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    if (window.innerWidth <= 820) {
      this.toggleMobileNav(false);
    }

    const titles = {
      home: "Baixar & Organizar Mídia",
      library: "Minha Biblioteca Musical",
      manager: "Gestão da Biblioteca & Curadoria",
      settings: "Ajustes, Aparência & Engenharia DSP",
    };
    const titleEl = document.getElementById("topbar-title");
    if (titleEl) titleEl.textContent = titles[viewKey] || "Central Studio";

    if (viewKey === "library") {
      if (this.libraryCache.length > 0) {
        this.populateLibraryDropdownFilters(this.libraryCache);
        this.updateLibraryKpis(this.libraryCache);
        this.updateLibraryBatchBar();
        this.renderLibraryList();
        this.loadLibrary(false, true);
      } else {
        this.loadLibrary(false, false);
      }
    } else if (viewKey === "manager") {
      this.initManagerView();
    }
  },

  toggleDrawer(open, mode = null) {
    const drawerEl = document.getElementById("metadata-drawer");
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
    drawerEl.classList.toggle("open", open);
    document.getElementById("drawer-backdrop").classList.toggle("hidden", !open);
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
    if (key === "clipboard_watch") document.getElementById("sw-clipboard").checked = checked;
    if (key === "auto_watch_external_files") document.getElementById("sw-autotag-cd").checked = checked;
  },

  async saveSetting(key, val) {
    const partial = {};
    partial[key] = val;
    await this.api("update_settings", partial);
  },

  async changeTheme(themeKey) {
    document.documentElement.setAttribute("data-theme", themeKey);
    document.getElementById("cfg-theme").value = themeKey;
    await this.api("update_settings", { theme_palette: themeKey });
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
    if (drawer) drawer.classList.toggle("hidden", !this.multiUrlExpanded);
    if (lbl) lbl.textContent = this.multiUrlExpanded ? "Ocultar Multi-Links" : "Múltiplos Links";
    if (this.multiUrlExpanded) {
      this.renderExtraUrlSlots();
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
            type="text"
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
          await this.pollSnapshot(false);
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
    await this.pollSnapshot(false);
  },

  async fetchLyrics() {
    this.showToast("Buscando letra sincronizada no LRCLIB...", "info");
    await this.api("fetch_lyrics");
    await this.pollSnapshot(false);
  },

  async pickCustomCover() {
    await this.api("pick_custom_cover");
    await this.pollSnapshot(false);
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
    if (res && !res.ok && res.error) {
      this.showToast(res.error, "warning");
    } else {
      await this.pollSnapshot(false);
      const col = this.state && this.state.collection;
      const allDone = col && col.items && col.items.length > 0 && col.items.every((it) => it.state === "done");
      this.setQueueStage(allDone ? "completed" : "pending");
    }
  },

  async pauseResumeQueue() { await this.api("pause_resume_queue"); },
  async cancelQueue() { await this.api("cancel_queue"); },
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
      this.loadLibrary(false);
    }, 220);
  },

  async syncLibraryNow() {
    const res = await this.api("sync_library");
    if (res && res.ok) {
      document.getElementById("nav-lib-count").textContent = res.library_count || 0;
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
      document.getElementById("nav-lib-count").textContent = res.library_count || 0;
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

  async loadLibrary(syncDisk = false, silentBackground = false) {
    const box = document.getElementById("library-container");
    if (!silentBackground && !this.libraryCache.length && box) {
      box.innerHTML = `<p class="loading-state" style="grid-column:1/-1;">Carregando biblioteca musical...</p>`;
    }
    const tracks = (await this.api("get_library", "", syncDisk)) || [];
    const prevSig = this.libraryCache.map((x) => `${x.file_path}:${x.title}:${x.artist}:${x.has_lrc}:${x.cover_quality}`).join("|");
    const nextSig = tracks.map((x) => `${x.file_path}:${x.title}:${x.artist}:${x.has_lrc}:${x.cover_quality}`).join("|");
    this.libraryCache = tracks;
    const validSet = new Set(tracks.map((t) => t.file_path));
    for (const selP of Array.from(this.selectedLibraryPaths)) {
      if (!validSet.has(selP)) this.selectedLibraryPaths.delete(selP);
    }

    if (silentBackground && prevSig === nextSig && box && box.children.length > 0) {
      return;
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
      this.libFilter = "all";
      this.libSort = "artist";
      const sortEl = document.getElementById("lib-sort-select");
      if (sortEl) sortEl.value = "artist";
    } else {
      this.libFilter = filterKey || "all";
    }
    document.querySelectorAll("#lib-filter-pills .pill-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === this.libFilter);
    });
    document.querySelectorAll("#lib-kpi-strip .lib-kpi-chip").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === filterKey);
    });
    this.renderLibraryList();
  },

  setLibraryViewMode(mode) {
    this.libViewMode = mode === "list" ? "list" : "grid";
    document.getElementById("btn-lib-view-grid").classList.toggle("active", this.libViewMode === "grid");
    document.getElementById("btn-lib-view-list").classList.toggle("active", this.libViewMode === "list");
    document.getElementById("library-container").classList.toggle("list-mode", this.libViewMode === "list");
  },

  renderLibraryList() {
    const box = document.getElementById("library-container");
    const q = (document.getElementById("library-search-input").value || "").trim().toLowerCase();
    const tracks = (this.libraryCache || []).filter((t) => {
      if (q) {
        const hit =
          (t.title || "").toLowerCase().includes(q) ||
          (t.artist || "").toLowerCase().includes(q) ||
          (t.album || "").toLowerCase().includes(q) ||
          (t.genre || "").toLowerCase().includes(q) ||
          (t.origin || "").toLowerCase().includes(q) ||
          (t.isrc || "").toLowerCase().includes(q);
        if (!hit) return false;
      }
      if (this.libGenreFilter && t.genre !== this.libGenreFilter) return false;
      if (this.libArtistFilter && t.artist !== this.libArtistFilter) return false;
      if (this.libFilter === "nacional" && t.origin !== "Nacional") return false;
      if (this.libFilter === "internacional" && t.origin !== "Internacional") return false;
      if (this.libFilter === "external" && !(t.source_origin === "external" || t.needs_review)) return false;
      if (this.libFilter === "duplicates" && !t.duplicate_flag) return false;
      if (this.libFilter === "no_lyrics" && t.has_lrc) return false;
      if (this.libFilter === "bad_cover" && t.cover_quality === "ok") return false;
      if (this.libFilter === "incomplete" && t.has_lrc && t.cover_quality === "ok") return false;
      return true;
    });

    const sorted = [...tracks];
    if (this.libSort === "artist") sorted.sort((a, b) => (a.artist || "").localeCompare(b.artist || "") || (a.title || "").localeCompare(b.title || ""));
    else if (this.libSort === "title") sorted.sort((a, b) => (a.title || "").localeCompare(b.title || ""));
    else if (this.libSort === "genre") sorted.sort((a, b) => (a.genre || "").localeCompare(b.genre || "") || (a.artist || "").localeCompare(b.artist || ""));
    else if (this.libSort === "year") sorted.sort((a, b) => String(b.year || "").localeCompare(String(a.year || "")));

    this.clearScopeRefs("library");
    if (!sorted.length) {
      const hasAnyTracks = this.libraryCache.some((x) => x.exists);
      box.innerHTML = hasAnyTracks
        ? `<p style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:50px 0;">Nenhuma faixa encontrada para os filtros selecionados.</p>`
        : `<div style="grid-column:1/-1;text-align:center;color:var(--text-muted);padding:44px 16px;display:flex;flex-direction:column;align-items:center;gap:12px;"><p>Sua biblioteca ainda está vazia. Baixe uma música na tela Início ou escaneie arquivos soltos em <code>Músicas\\CentralDeMusica</code>.</p><button type="button" class="btn btn-soft btn-sm" data-action="switch-view" data-view="manager">Ir para Gestão &amp; Escanear Pasta</button></div>`;
      return;
    }

    box.innerHTML = sorted
      .map((t, idx) => {
        const refId = this.registerItemRef({
          file_path: t.file_path,
          title: t.title,
          artist: t.artist,
        }, "library");
        const artHtml = t.cover_url
          ? `<img src="${this.esc(t.cover_url)}" alt="Capa de ${this.esc(t.album)}" width="64" height="64" loading="lazy" decoding="async" /><div class="lib-art-play-ov">${ICONS.play}</div>`
          : `${ICONS.music}<div class="lib-art-play-ov">${ICONS.play}</div>`;
        const isSel = this.selectedLibraryPaths.has(t.file_path);
        const origBadge = t.origin === "Nacional" ? "NAC" : "INTL";
        const durTxt = t.duration_sec > 0 ? this.fmtSec(t.duration_sec) : "";
        const techParts = [
          origBadge,
          t.genre || "Rock",
          t.format || "MP3",
          t.bitrate_kbps > 0 ? `${t.bitrate_kbps} kbps` : "",
          durTxt,
          t.has_lrc ? "LRC" : "",
        ].filter(Boolean);
        const extBadge = (t.source_origin === "external" || t.needs_review)
          ? `<span class="mini-tag warn">Revisão</span>`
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
        const statusAlerts = [extBadge, covBadge, dupBadge].filter(Boolean).join("");
        const trackNum = String(idx + 1).padStart(2, "0");

        return `
        <div class="lib-card">
          <div class="lib-select-col">
            <span class="lib-track-idx">${trackNum}</span>
            <input type="checkbox" ${isSel ? "checked" : ""} data-lib-check="${refId}" title="Selecionar para ações em lote ou montar álbum" aria-label="Selecionar ${this.esc(t.title)}" />
          </div>
          <div class="lib-art-stage" role="button" tabindex="0" data-action="play-track" data-ref="${refId}" aria-label="Reproduzir ${this.esc(t.title)}">
            <div class="lib-mini-vinyl" aria-hidden="true"></div>
            <div class="lib-art">${artHtml}</div>
          </div>
          <div class="lib-info">
            <strong>${this.esc(t.title)}</strong>
            <span>${this.esc(t.artist)} · ${this.esc(t.album)}${t.year ? ` (${this.esc(t.year)})` : ""}</span>
            <div class="lib-pills">
              <span class="lib-spec-line">${this.esc(techParts.join(" · "))}</span>
              ${statusAlerts}
            </div>
          </div>
          <div class="lib-btns">
            <button type="button" class="btn btn-xs btn-primary" data-action="play-track" data-ref="${refId}">${ICONS.play}<span>Ouvir</span></button>
            <div style="display:flex;gap:5px;">
              <button type="button" class="btn btn-xs btn-soft" data-action="edit-lib-track" data-ref="${refId}" title="Editar Ficha, Auto-Completar e Capa 1:1">Editar</button>
              <button type="button" class="btn btn-xs btn-subtle" data-action="inspect-track" data-ref="${refId}" title="Inspecionar Tags">Tags</button>
              <button type="button" class="btn btn-xs btn-subtle" data-action="open-spectrogram" data-ref="${refId}" title="Espectrograma 20kHz">20kHz</button>
            </div>
            <div style="display:flex;gap:4px;">
              <button type="button" class="btn btn-xs btn-subtle" data-action="reveal-track" data-ref="${refId}" title="Mostrar arquivo na pasta" aria-label="Mostrar ${this.esc(t.title)} na pasta">${ICONS.folder}</button>
              <button type="button" class="btn btn-xs btn-danger-ghost" data-action="delete-track" data-ref="${refId}" title="Apagar arquivo da biblioteca" aria-label="Excluir ${this.esc(t.title)}">${ICONS.trash}</button>
            </div>
          </div>
        </div>`;
      })
      .join("");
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

  // --- GESTÃO DA BIBLIOTECA, STAGING INBOX, DUPLICATAS/VERSÕES, CURADORIA E MONTADOR ---
  async initManagerView() {
    if (this.libraryCache.length > 0) {
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    }
    if (this._managerInitialized) {
      return;
    }
    this._managerInitialized = true;
    if (!this.libraryCache.length) {
      this.libraryCache = (await this.api("get_library", "", false)) || [];
      this.renderBuilderSourceTracks();
      this.renderBuilderSelectedTracks();
    }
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

  switchManagerTab(subKey) {
    document.querySelectorAll(".manager-subtabs .pill-tab").forEach((b) => {
      const isAct = b.dataset.sub === subKey;
      b.classList.toggle("active", isAct);
      b.setAttribute("aria-selected", isAct ? "true" : "false");
    });
    ["inbox", "duplicates", "builder", "health"].forEach((k) => {
      const el = document.getElementById(`mgr-sub-${k}`);
      if (el) el.classList.toggle("hidden", k !== subKey);
    });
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

  // --- MONTADOR DE ÁLBUM PERSONALIZADO ---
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

  // --- SAÚDE DE CURADORIA & REORGANIZADOR EM MASSA ---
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
      .map((it, idx) => {
        const refId = this.registerItemRef({ file_path: it.file_path, title: it.title, artist: it.artist }, "curation");
        const badges = (it.issues || []).map((k) => {
          let lbl = issueNames[k] || k;
          if (k === "missing_cover" && it.cover_dims) lbl = `Capa ${it.cover_dims}`;
          return `<span class="mini-tag">${this.esc(lbl)}</span>`;
        }).join(" ");
        const delayMs = Math.min(idx, 12) * 45;
        return `
        <div class="queue-row" style="--stagger-idx:${idx};transition-delay:${delayMs}ms;">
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
      `<img src="${this.esc(res.image_url)}" style="width:100%;border-radius:10px;border:1px solid var(--border);" alt="Spectrogram" />`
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
    this.openInspectorModal("Saúde & Diagnóstico do Sistema", `${checksHtml}${logsHtml}`);
  },

  openDeduplicatorModal() {
    this.switchView("manager");
    this.switchManagerTab("duplicates");
  },

  async exportCatalog() { await this.api("export_catalog"); },
  async verifyIntegrity() { await this.api("verify_integrity"); },

  // --- MOTOR WEBAUDIO (REAL-TIME FFT STUDIO RTA SPECTRUM ANALYZER) ---
  _fftPeaks: new Float32Array(16),

  setupAudioEngine() {
    const audio = document.getElementById("html5-audio");
    audio.volume = 0.88;
    this.renderIdleMiniSpectrum();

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

      // Subtle resting peak cap
      ctx.fillStyle = "rgba(167, 243, 208, 0.42)";
      ctx.fillRect(x, Math.max(1, y - 2), barW, 1.2);
    }
  },

  eqLowNode: null,
  eqMidNode: null,
  eqAirNode: null,
  eqGains: { low: 0, mid: 0, air: 0 },
  _activeLyricIdx: -1,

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
      flat:  { low: 0.0, mid: 0.0,  air: 0.0 },
      vinyl: { low: 3.5, mid: 1.0,  air: -1.5 },
      vocal: { low: -1.0, mid: 4.0, air: 2.0 },
      air:   { low: 2.5, mid: -1.0, air: 4.5 },
    };
    const cfg = presets[presetKey] || presets.flat;
    this.setEqBand("low", cfg.low, true);
    this.setEqBand("mid", cfg.mid, true);
    this.setEqBand("air", cfg.air, true);

    document.querySelectorAll(".eq-preset-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.preset === presetKey);
    });
  },

  extractAmbientColorFromCover(coverDataUrl) {
    if (!coverDataUrl) {
      this.applyDockAmbientColor("52, 211, 153");
      return;
    }
    const img = new Image();
    img.crossOrigin = "Anonymous";
    img.onload = () => {
      try {
        const cvs = document.createElement("canvas");
        cvs.width = 16;
        cvs.height = 16;
        const ctx = cvs.getContext("2d");
        ctx.drawImage(img, 0, 0, 16, 16);
        const pixels = ctx.getImageData(0, 0, 16, 16).data;
        let rSum = 0, gSum = 0, bSum = 0, weightSum = 0;

        for (let i = 0; i < pixels.length; i += 4) {
          const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2], a = pixels[i + 3];
          if (a < 128) continue;
          const max = Math.max(r, g, b);
          const min = Math.min(r, g, b);
          const sat = max === 0 ? 0 : (max - min) / max;
          const lum = (r + g + b) / 3;
          // Prefer vibrant mid-to-bright tones over near-black or pure white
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
          // Ensure ambient glow remains luminous on dark smoked-glass dock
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
    };
    img.onerror = () => this.applyDockAmbientColor("52, 211, 153");
    img.src = coverDataUrl;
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
    // Logarithmic FFT bin ranges across 128 bins (32Hz Sub-Bass up to 16kHz Air)
    const bandRanges = [
      [0, 1], [1, 2], [2, 3], [3, 5],
      [5, 7], [7, 10], [10, 13], [13, 17],
      [17, 22], [22, 28], [28, 35], [35, 44],
      [44, 55], [55, 68], [68, 84], [84, 108]
    ];

    const draw = () => {
      const audio = document.getElementById("html5-audio");
      if (!audio || audio.paused || audio.ended) {
        this.spectrumRafId = null;
        this.renderIdleMiniSpectrum();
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
          // Slight high-frequency tilt compensation (+3dB/oct feel) for studio RTA visual balance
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

          // Peak-Hold floating LED cap
          const peakH = Math.max(2.5, this._fftPeaks[i] * (h - 4));
          const peakY = Math.max(1, h - peakH - 2.4);
          ctx.fillStyle = "#ECFDF5";
          ctx.fillRect(x, peakY, barW, 1.3);
        }

        // Subtle luminous RTA upper envelope trace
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
    this.extractAmbientColorFromCover(libTrack ? libTrack.cover_data_url : "");

    this.syncedLyrics = res.synced_lyrics || [];
    this.plainLyrics = res.plain_lyrics || [];
    this._activeLyricIdx = -1;
    this.renderLyricsStage();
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

  // --- PALETA DE COMANDOS (CTRL+K) & MODAIS ---
  openCommandPalette() {
    const modal = document.getElementById("cmd-modal");
    modal.classList.remove("hidden");
    const inp = document.getElementById("cmd-search-input");
    inp.value = "";
    this.filterCommands("");
    if (window.StudioA11y) window.StudioA11y.trapFocus(modal);
    inp.focus();
  },

  filterCommands(q) {
    const term = (q || "").toLowerCase();
    const matches = COMMANDS.filter((c) => c.label.toLowerCase().includes(term));
    document.getElementById("cmd-list").innerHTML = matches
      .map(
        (c) => `
      <div class="cmd-item" role="button" tabindex="0" data-action="exec-command" data-cmd-idx="${COMMANDS.indexOf(c)}">
        <span>${this.esc(c.label)}</span>
        <kbd>${this.esc(c.shortcut)}</kbd>
      </div>`
      )
      .join("");
  },

  execCommand(idx) {
    this.closeModals();
    if (COMMANDS[idx]) COMMANDS[idx].run();
  },

  openInspectorModal(title, bodyHtml) {
    const modal = document.getElementById("inspector-modal");
    document.getElementById("inspector-modal-title").textContent = title;
    document.getElementById("inspector-modal-body").innerHTML = bodyHtml;
    modal.classList.remove("hidden");
    if (window.StudioA11y) window.StudioA11y.trapFocus(modal);
  },

  openConfirmModal(title, message, confirmLabel, onConfirm) {
    const modal = document.getElementById("confirm-modal");
    this._confirmCallback = onConfirm;
    document.getElementById("confirm-modal-title").textContent = title;
    document.getElementById("confirm-modal-message").textContent = message;
    document.getElementById("confirm-modal-accept").textContent = confirmLabel || "Confirmar";
    modal.classList.remove("hidden");
    if (window.StudioA11y) window.StudioA11y.trapFocus(modal);
    document.getElementById("confirm-modal-accept").focus();
  },

  closeModals() {
    this._confirmCallback = null;
    const anyOpen = ["cmd-modal", "inspector-modal", "confirm-modal"].some(
      (id) => !document.getElementById(id).classList.contains("hidden")
    );
    document.getElementById("cmd-modal").classList.add("hidden");
    document.getElementById("inspector-modal").classList.add("hidden");
    document.getElementById("confirm-modal").classList.add("hidden");
    if (anyOpen && window.StudioA11y) window.StudioA11y.releaseFocus();
  },

  bindShortcuts() {
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        this.openCommandPalette();
      } else if (e.key === "Escape") {
        this.closeModals();
        this.toggleDrawer(false);
        this.toggleMobileNav(false);
      } else if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        this.startQueue();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        if (this.activeView === "library") document.getElementById("library-search-input").focus();
        else document.getElementById("queue-filter-input").focus();
      } else if (e.altKey && ["1", "2", "3", "4"].includes(e.key)) {
        const views = ["home", "library", "manager", "settings"];
        this.switchView(views[parseInt(e.key, 10) - 1]);
      }
    });
  },

  showToast(msg, kind = "info") {
    const stack = document.getElementById("toast-stack");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 220);
    }, 3600);
  },

  fmtSec(s) {
    const sec = Math.max(0, Math.floor(s));
    const m = Math.floor(sec / 60);
    const r = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  },

  esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  },
};

document.addEventListener("DOMContentLoaded", () => App.init());
