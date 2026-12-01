/* Central Studio — Paleta de Comandos, Modais, Toasts e Utilitários de Formatação */

(function () {
  "use strict";

  window.StudioModalsMixin = {
    _cmdEntries: [],
    _cmdActiveIdx: 0,

    openCommandPalette() {
      const modal = document.getElementById("cmd-modal");
      modal.classList.remove("hidden");
      const inp = document.getElementById("cmd-search-input");
      inp.value = "";
      this._cmdActiveIdx = 0;
      this.filterCommands("");
      if (window.StudioA11y) window.StudioA11y.trapFocus(modal);
      inp.focus();
    },

    filterCommands(q) {
      const term = (q || "").trim().toLowerCase();
      const cmdMatches = COMMANDS.filter((c) => {
        if (!term) return true;
        return (
          c.label.toLowerCase().includes(term) ||
          (c.group || "").toLowerCase().includes(term) ||
          (c.shortcut || "").toLowerCase().includes(term)
        );
      });

      const trackMatches = [];
      if (term.length >= 1 && Array.isArray(this.libraryCache) && this.libraryCache.length > 0) {
        for (const t of this.libraryCache) {
          const hay = `${t.title || ""} ${t.artist || ""} ${t.album || ""}`.toLowerCase();
          if (hay.includes(term)) {
            trackMatches.push(t);
            if (trackMatches.length >= 6) break;
          }
        }
      }

      this._cmdEntries = [];
      const sections = new Map();
      cmdMatches.forEach((c) => {
        const g = c.group || "Comandos";
        if (!sections.has(g)) sections.set(g, []);
        sections.get(g).push({
          type: "cmd",
          label: c.label,
          sub: "",
          shortcut: c.shortcut,
          run: c.run,
        });
      });

      if (trackMatches.length > 0) {
        sections.set(
          "Minha Biblioteca",
          trackMatches.map((t) => ({
            type: "track",
            label: t.title || "Sem título",
            sub: [t.artist, t.album].filter(Boolean).join(" • "),
            shortcut: "Tocar",
            track: t,
          }))
        );
      }

      const listEl = document.getElementById("cmd-list");
      if (!sections.size) {
        this._cmdActiveIdx = -1;
        listEl.innerHTML = `<p class="cmd-empty">Nenhum comando ou faixa encontrado para "${this.esc(q)}".</p>`;
        return;
      }

      let html = "";
      let flatIdx = 0;
      sections.forEach((items, groupName) => {
        html += `<div class="cmd-group-label">${this.esc(groupName)}</div>`;
        items.forEach((entry) => {
          const idx = flatIdx++;
          this._cmdEntries.push(entry);
          const subHtml = entry.sub ? `<span class="cmd-item-sub">${this.esc(entry.sub)}</span>` : "";
          html += `
          <div class="cmd-item${idx === 0 ? " is-selected" : ""}" role="button" tabindex="0" data-action="exec-command" data-cmd-idx="${idx}">
            <div class="cmd-item-copy">
              <span>${this.esc(entry.label)}</span>
              ${subHtml}
            </div>
            <kbd>${this.esc(entry.shortcut)}</kbd>
          </div>`;
        });
      });

      this._cmdActiveIdx = 0;
      listEl.innerHTML = html;
    },

    moveCommandSelection(delta) {
      if (!this._cmdEntries || !this._cmdEntries.length) return;
      const total = this._cmdEntries.length;
      const next = ((this._cmdActiveIdx >= 0 ? this._cmdActiveIdx : 0) + delta + total) % total;
      this._cmdActiveIdx = next;
      const items = document.querySelectorAll("#cmd-list .cmd-item");
      items.forEach((el, idx) => {
        const isSel = idx === next;
        el.classList.toggle("is-selected", isSel);
        if (isSel) el.scrollIntoView({ block: "nearest" });
      });
    },

    execActiveCommand() {
      if (!this._cmdEntries || !this._cmdEntries.length) return;
      const idx = this._cmdActiveIdx >= 0 ? this._cmdActiveIdx : 0;
      this.execCommand(idx);
    },

    execCommand(idx) {
      const entry = this._cmdEntries && this._cmdEntries[idx];
      this.closeModals();
      if (!entry) return;
      if (entry.type === "track" && entry.track) {
        this.playTrack(entry.track.file_path, entry.track.title, entry.track.artist);
        return;
      }
      if (typeof entry.run === "function") entry.run();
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
})();
