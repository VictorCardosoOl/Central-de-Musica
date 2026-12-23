/* Central Studio — Modais, Toasts & Paleta de Comandos Rápida (Ctrl+K) */

window.StudioModalsMixin = {
  _cmdFilteredList: [],
  _cmdActiveIdx: 0,

  esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  },

  showToast(message, kind = "info") {
    if (!message) return;
    const stack = document.getElementById("toast-stack");
    if (!stack) return;
    while (stack.children.length >= 4) {
      stack.firstElementChild.remove();
    }
    const toast = document.createElement("div");
    toast.className = `toast ${kind === "error" || kind === "warning" ? "error" : ""}`;
    const labelSpan = document.createElement("span");
    labelSpan.className = "toast-msg";
    labelSpan.textContent = message;
    const progressBar = document.createElement("span");
    progressBar.className = "toast-progress";
    progressBar.setAttribute("aria-hidden", "true");
    toast.appendChild(labelSpan);
    toast.appendChild(progressBar);
    stack.appendChild(toast);
    setTimeout(() => {
      toast.classList.add("is-leaving");
      setTimeout(() => toast.remove(), 260);
    }, 3600);
  },

  openInspectorModal(title, htmlBody) {
    const modal = document.getElementById("inspector-modal");
    const titleEl = document.getElementById("inspector-modal-title");
    const bodyEl = document.getElementById("inspector-modal-body");
    if (!modal || !titleEl || !bodyEl) return;
    titleEl.textContent = title || "Inspeção";
    bodyEl.innerHTML = htmlBody || "";
    if (window.StudioMotion) {
      window.StudioMotion.openModal(modal, modal.querySelector(".inspector-box"), bodyEl, () => this.closeModals());
    } else {
      modal.classList.remove("hidden");
    }
    if (window.StudioA11y) {
      window.StudioA11y.trapFocus(modal);
    }
  },

  openConfirmModal(title, message, acceptLabel, onAccept) {
    const modal = document.getElementById("confirm-modal");
    const titleEl = document.getElementById("confirm-modal-title");
    const msgEl = document.getElementById("confirm-modal-message");
    const btnEl = document.getElementById("confirm-modal-accept");
    if (!modal || !titleEl || !msgEl || !btnEl) return;
    titleEl.textContent = title || "Confirmar ação";
    msgEl.textContent = message || "";
    btnEl.textContent = acceptLabel || "Confirmar";
    this._confirmCallback = onAccept;
    if (window.StudioMotion) {
      window.StudioMotion.openModal(modal, modal.querySelector(".confirm-box"), null, () => this.closeModals());
    } else {
      modal.classList.remove("hidden");
    }
    if (window.StudioA11y) {
      window.StudioA11y.trapFocus(modal);
    }
  },

  closeModals() {
    let wasAnyOpen = false;
    const modalDefs = [
      ["cmd-modal", ".cmd-palette-box"],
      ["inspector-modal", ".inspector-box"],
      ["confirm-modal", ".confirm-box"],
    ];
    modalDefs.forEach(([id, sheetSel]) => {
      const el = document.getElementById(id);
      if (!el || el.classList.contains("hidden")) return;
      wasAnyOpen = true;
      if (window.StudioMotion) {
        window.StudioMotion.closeModal(el, el.querySelector(sheetSel));
      } else {
        el.classList.add("hidden");
      }
    });
    this._confirmCallback = null;
    if (wasAnyOpen && window.StudioA11y) {
      window.StudioA11y.releaseFocus();
    }
  },

  getBaseCommands() {
    return [
      {
        title: "Ir para Início & Fila de Downloads",
        sub: "Navegação • Analisar links e acompanhar downloads",
        kbd: "Alt+1",
        run: () => this.switchView("home"),
      },
      {
        title: "Ir para Minha Biblioteca Musical",
        sub: "Navegação • Ver acervo, capas 1:1 e ouvir faixas",
        kbd: "Alt+2",
        run: () => this.switchView("library"),
      },
      {
        title: "Ir para Curadoria & Montador de Álbuns",
        sub: "Navegação • Novos arquivos, duplicatas e saúde do acervo",
        kbd: "Alt+3",
        run: () => this.switchView("manager"),
      },
      {
        title: "Ir para Ajustes & Engenharia DSP",
        sub: "Navegação • Pastas, tema visual e masterização LUFS",
        kbd: "Alt+4",
        run: () => this.switchView("settings"),
      },
      {
        title: "Alternar Tema Visual (Esmeralda / Obsidiana / Editorial)",
        sub: "Aparência • Muda a paleta do estúdio instantaneamente",
        kbd: "Tema",
        run: () => this.cycleTheme(),
      },
      {
        title: "Abrir Equalizador Paramétrico de 3 Bandas (Low / Mid / Air)",
        sub: "Áudio DSP • Filtros Biquad em tempo real no player",
        kbd: "EQ",
        run: () => this.toggleDockEq(true),
      },
      {
        title: "Abrir Palco de Letras Sincronizadas (.LRC)",
        sub: "Player • Acompanhar letra com karaokê seek",
        kbd: "LRC",
        run: () => this.toggleDockLyrics(true),
      },
      {
        title: "Sincronizar Biblioteca com o Disco",
        sub: "Biblioteca • Indexar novos arquivos e limpar ausentes",
        kbd: "Sync",
        run: () => {
          this.switchView("library");
          this.syncLibraryNow();
        },
      },
      {
        title: "Verificar Saúde & Diagnóstico do Sistema",
        sub: "Sistema • Checar FFmpeg, yt-dlp, SQLite e rede",
        kbd: "Diag",
        run: () => this.openSystemDiagnostics(),
      },
    ];
  },

  openCommandPalette() {
    const modal = document.getElementById("cmd-modal");
    const inp = document.getElementById("cmd-search-input");
    const listEl = document.getElementById("cmd-list");
    if (!modal || !inp) return;
    inp.value = "";
    this.filterCommands("");
    if (window.StudioMotion) {
      window.StudioMotion.openModal(modal, modal.querySelector(".cmd-palette-box"), listEl, () => this.closeModals());
      if (typeof window.StudioMotion.animateCommandRows === "function") {
        window.StudioMotion.animateCommandRows(listEl);
      }
    } else {
      modal.classList.remove("hidden");
    }
    if (window.StudioA11y) {
      window.StudioA11y.trapFocus(modal);
    }
    setTimeout(() => inp.focus(), 40);
  },

  filterCommands(query) {
    const q = (query || "").trim().toLowerCase();
    const base = this.getBaseCommands();
    const trackCmds = (this.libraryCache || []).slice(0, 40).map((t) => ({
      title: `Ouvir: ${t.artist} — ${t.title}`,
      sub: `Biblioteca • ${t.album || "Single"} (${t.format || "MP3"})`,
      kbd: "Play",
      run: () => this.playTrack(t.file_path, t.title, t.artist),
    }));
    const all = [...base, ...trackCmds];
    this._cmdFilteredList = q
      ? all.filter((c) => c.title.toLowerCase().includes(q) || c.sub.toLowerCase().includes(q))
      : base;
    this._cmdActiveIdx = 0;
    this.renderCommandList();
  },

  renderCommandList() {
    const box = document.getElementById("cmd-list");
    if (!box) return;
    if (!this._cmdFilteredList.length) {
      box.innerHTML = `<div class="cmd-empty">Nenhum comando ou faixa encontrada.</div>`;
      return;
    }
    box.innerHTML = this._cmdFilteredList
      .map(
        (cmd, idx) => `
        <button type="button" class="cmd-item ${idx === this._cmdActiveIdx ? "is-selected" : ""}" data-action="exec-command" data-cmd-idx="${idx}">
          <div class="cmd-item-copy">
            <span>${this.esc(cmd.title)}</span>
            <span class="cmd-item-sub">${this.esc(cmd.sub)}</span>
          </div>
          <kbd>${this.esc(cmd.kbd)}</kbd>
        </button>`
      )
      .join("");
  },

  moveCommandSelection(delta) {
    if (!this._cmdFilteredList.length) return;
    this._cmdActiveIdx =
      (this._cmdActiveIdx + delta + this._cmdFilteredList.length) % this._cmdFilteredList.length;
    this.renderCommandList();
  },

  execActiveCommand() {
    this.execCommand(this._cmdActiveIdx);
  },

  execCommand(idx) {
    const item = this._cmdFilteredList[idx];
    this.closeModals();
    if (item && typeof item.run === "function") {
      item.run();
    }
  },
};
