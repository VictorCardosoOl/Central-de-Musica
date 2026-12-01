/* Central Studio — Paleta de Comandos, Modais, Toasts e Utilitários de Formatação */

(function () {
  "use strict";

  window.StudioModalsMixin = {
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
