/* ==========================================================================
   CENTRAL STUDIO — ACESSIBILIDADE UNIVERSAL (WCAG 2.1/2.2)
   Focus Trap, Restauração de Foco e Navegação por Teclado em Tablists
   Zero handlers inline (Compatível com CSP `script-src 'self'`)
   ========================================================================== */

(function () {
  "use strict";

  const FOCUSABLE_SELECTOR = [
    'a[href]',
    'button:not([disabled]):not([tabindex="-1"])',
    'input:not([disabled]):not([type="hidden"]):not([tabindex="-1"])',
    'select:not([disabled]):not([tabindex="-1"])',
    'textarea:not([disabled]):not([tabindex="-1"])',
    '[tabindex]:not([tabindex="-1"])',
  ].join(",");

  let activeContainer = null;
  let openerElement = null;

  function isVisible(el) {
    return !!(el && (el.offsetWidth > 0 || el.offsetHeight > 0 || el.getClientRects().length > 0));
  }

  function getFocusable(container) {
    if (!container) return [];
    return Array.from(container.querySelectorAll(FOCUSABLE_SELECTOR)).filter(isVisible);
  }

  function onTrapKeydown(e) {
    if (!activeContainer || e.key !== "Tab") return;
    const focusables = getFocusable(activeContainer);
    if (!focusables.length) {
      e.preventDefault();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey) {
      if (document.activeElement === first || !activeContainer.contains(document.activeElement)) {
        e.preventDefault();
        last.focus();
      }
    } else if (document.activeElement === last || !activeContainer.contains(document.activeElement)) {
      e.preventDefault();
      first.focus();
    }
  }

  const StudioA11y = {
    trapFocus(containerEl, explicitOpener = null) {
      if (!containerEl) return;
      if (activeContainer !== containerEl) {
        openerElement = explicitOpener || document.activeElement;
      }
      if (!activeContainer) {
        document.addEventListener("keydown", onTrapKeydown, true);
      }
      activeContainer = containerEl;
      const focusables = getFocusable(containerEl);
      if (focusables.length && !containerEl.contains(document.activeElement)) {
        requestAnimationFrame(() => focusables[0].focus());
      }
    },

    releaseFocus() {
      document.removeEventListener("keydown", onTrapKeydown, true);
      const prev = openerElement;
      activeContainer = null;
      openerElement = null;
      if (prev && typeof prev.focus === "function" && document.contains(prev)) {
        requestAnimationFrame(() => prev.focus());
      }
    },

    bindTablistKeyboard(rootEl = document) {
      rootEl.addEventListener("keydown", (e) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
        const tab = e.target && e.target.closest ? e.target.closest('[role="tab"]') : null;
        if (!tab) return;
        const list = tab.closest('[role="tablist"]');
        if (!list) return;
        const tabs = Array.from(list.querySelectorAll('[role="tab"]')).filter(isVisible);
        const idx = tabs.indexOf(tab);
        if (idx === -1 || !tabs.length) return;
        e.preventDefault();
        let nextIdx = idx;
        if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
        else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") nextIdx = 0;
        else if (e.key === "End") nextIdx = tabs.length - 1;
        tabs[nextIdx].focus();
        tabs[nextIdx].click();
      });
    },
  };

  window.StudioA11y = StudioA11y;
})();
