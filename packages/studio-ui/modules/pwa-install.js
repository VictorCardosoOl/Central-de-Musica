/* Central Studio — Shared PWA Install Controller & Offline Connectivity Banner */
(function () {
  "use strict";

  const RELEASE_META = {
    version: "7.0.0",
    windowsInstallerName: "CentralStudioPro_Setup_7.0.0.exe",
    releasesUrl: "https://github.com/VictorCardosoOl/Central-de-Musica/releases/latest",
    repoUrl: "https://github.com/VictorCardosoOl/Central-de-Musica",
    downloadEndpoint: "/download/windows",
  };

  function detectStandalone() {
    if (typeof window === "undefined") return false;
    return (
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
      window.navigator.standalone === true
    );
  }

  function detectIOS() {
    if (typeof window === "undefined") return false;
    const ua = (window.navigator.userAgent || "").toLowerCase();
    return /iphone|ipad|ipod/.test(ua) || (ua.includes("macintosh") && "ontouchend" in document);
  }

  function detectOSLabel() {
    if (typeof window === "undefined") return "Desktop";
    const ua = (window.navigator.userAgent || "").toLowerCase();
    if (detectIOS()) return "iOS";
    if (ua.includes("android")) return "Android";
    if (ua.includes("windows")) return "Windows";
    if (ua.includes("mac")) return "macOS";
    if (ua.includes("linux")) return "Linux";
    return "Desktop";
  }

  const CentralPWA = {
    RELEASE_META,
    deferredPrompt: null,
    isInstalled: detectStandalone(),
    isIOS: detectIOS(),
    osLabel: detectOSLabel(),
    isOnline: typeof navigator !== "undefined" ? navigator.onLine : true,
    _guideModal: null,
    _offlineEl: null,
    _listeners: [],

    init() {
      if (typeof window !== "undefined" && window.pywebview) {
        return;
      }
      if (
        typeof window !== "undefined" &&
        window.location &&
        window.location.hostname === "127.0.0.1" &&
        window.location.port !== "3000"
      ) {
        return;
      }
      this.registerServiceWorker();
      this.bindLifecycleEvents();
      this.ensureOfflineBanner();
      this.syncInstallButtons();
    },

    registerServiceWorker() {
      if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
          /* Ignore SW registration errors in restricted iframe sandboxes */
        });
      });
    },

    bindLifecycleEvents() {
      window.addEventListener("beforeinstallprompt", (e) => {
        e.preventDefault();
        this.deferredPrompt = e;
        this.syncInstallButtons();
        this.emit();
      });

      window.addEventListener("appinstalled", () => {
        this.isInstalled = true;
        this.deferredPrompt = null;
        this.closeGuideModal();
        this.syncInstallButtons();
        this.emit();
      });

      window.addEventListener("online", () => {
        this.isOnline = true;
        this.updateOfflineBanner();
        this.emit();
      });

      window.addEventListener("offline", () => {
        this.isOnline = false;
        this.updateOfflineBanner();
        this.emit();
      });

      document.addEventListener("click", (e) => {
        const trigger = e.target.closest("[data-pwa-install]");
        if (!trigger) return;
        e.preventDefault();
        this.triggerInstall();
      });
    },

    onChange(fn) {
      if (typeof fn === "function") this._listeners.push(fn);
    },

    emit() {
      const snapshot = {
        isInstallable: Boolean(this.deferredPrompt),
        isInstalled: this.isInstalled,
        isIOS: this.isIOS,
        isOnline: this.isOnline,
        osLabel: this.osLabel,
      };
      this._listeners.forEach((fn) => {
        try {
          fn(snapshot);
        } catch (_e) {
          /* ignore listener error */
        }
      });
    },

    syncInstallButtons() {
      document.querySelectorAll("[data-pwa-install]").forEach((btn) => {
        if (this.isInstalled) {
          if (btn.dataset.pwaHideWhenInstalled === "true") {
            btn.classList.add("hidden");
            btn.setAttribute("aria-hidden", "true");
          } else {
            const labelEl = btn.querySelector("[data-pwa-label]") || btn;
            labelEl.textContent = "Aplicativo Instalado";
            btn.disabled = true;
          }
          return;
        }

        btn.classList.remove("hidden");
        btn.removeAttribute("aria-hidden");
        const labelEl = btn.querySelector("[data-pwa-label]");
        if (labelEl) {
          if (this.deferredPrompt) {
            labelEl.textContent = btn.dataset.pwaPromptLabel || "Instalar Aplicativo";
          } else if (this.isIOS) {
            labelEl.textContent = btn.dataset.pwaIosLabel || "Instalar no iPhone / iPad";
          } else {
            labelEl.textContent = btn.dataset.pwaDefaultLabel || "Instalar Web App (PWA)";
          }
        }
      });

      const statusEl = document.getElementById("pwa-install-status-note");
      if (statusEl) {
        if (this.isInstalled) {
          statusEl.textContent = "Central Studio já está instalado neste dispositivo em modo independente.";
        } else if (this.deferredPrompt) {
          statusEl.textContent = "Pronto para instalação imediata em 1 clique pelo navegador.";
        } else if (this.isIOS) {
          statusEl.textContent = "Compatível com iPhone e iPad via Safari (Adicionar à Tela de Início).";
        } else {
          statusEl.textContent = "Instale direto pelo Chrome, Edge ou Safari — janela dedicada e ícone na área de trabalho.";
        }
      }
    },

    async triggerInstall() {
      if (this.isInstalled) return true;

      if (this.deferredPrompt) {
        const promptEvent = this.deferredPrompt;
        try {
          await promptEvent.prompt();
          const { outcome } = await promptEvent.userChoice;
          if (outcome === "accepted") {
            this.isInstalled = true;
            this.deferredPrompt = null;
            this.syncInstallButtons();
            this.emit();
            return true;
          }
        } catch (_err) {
          /* fall through to guided modal */
        }
        return false;
      }

      this.openGuideModal();
      return false;
    },

    openGuideModal() {
      let modal = document.getElementById("central-pwa-guide-modal");
      if (!modal) {
        modal = document.createElement("div");
        modal.id = "central-pwa-guide-modal";
        modal.className = "pwa-guide-overlay";
        modal.setAttribute("role", "dialog");
        modal.setAttribute("aria-modal", "true");
        modal.setAttribute("aria-labelledby", "pwa-guide-title");
        modal.innerHTML = `
          <div class="pwa-guide-sheet">
            <div class="pwa-guide-head">
              <div>
                <p class="pwa-guide-kicker">INSTALAÇÃO COMO APLICATIVO (PWA)</p>
                <h3 id="pwa-guide-title">Instalar o Central Studio</h3>
              </div>
              <button type="button" class="pwa-guide-close" data-pwa-close aria-label="Fechar instruções de instalação">
                <svg viewBox="0 0 24 24" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            </div>
            <div class="pwa-guide-body" id="pwa-guide-body"></div>
            <div class="pwa-guide-actions">
              <a href="/app/?autostart=1" class="pwa-guide-btn pwa-guide-btn-primary">Abrir Central Studio Web</a>
              <button type="button" class="pwa-guide-btn pwa-guide-btn-ghost" data-pwa-close>Fechar</button>
            </div>
          </div>
        `;
        document.body.appendChild(modal);

        modal.addEventListener("click", (e) => {
          if (e.target === modal || e.target.closest("[data-pwa-close]")) {
            this.closeGuideModal();
          }
        });
        document.addEventListener("keydown", (e) => {
          if (e.key === "Escape" && modal.classList.contains("is-open")) {
            this.closeGuideModal();
          }
        });
      }

      const body = modal.querySelector("#pwa-guide-body");
      if (body) {
        if (this.isIOS) {
          body.innerHTML = `
            <p class="pwa-guide-lead">No iPhone ou iPad (Safari), o Central Studio funciona em tela cheia como aplicativo nativo:</p>
            <ol class="pwa-guide-steps">
              <li>Toque no ícone <strong>Compartilhar</strong> na barra inferior do Safari.</li>
              <li>Role as opções e selecione <strong>Adicionar à Tela de Início</strong>.</li>
              <li>Confirme em <strong>Adicionar</strong> para abrir o Central Studio sem barra do navegador.</li>
            </ol>
          `;
        } else {
          body.innerHTML = `
            <p class="pwa-guide-lead">Instale o Central Studio diretamente no seu computador ou celular sem ocupar espaço em disco:</p>
            <ol class="pwa-guide-steps">
              <li>No <strong>Chrome</strong> ou <strong>Microsoft Edge</strong>, clique no ícone <strong>Instalar Central Studio</strong> na extremidade direita da barra de endereços.</li>
              <li>Ou abra o menu do navegador e escolha <strong>Salvar e compartilhar → Instalar página como aplicativo</strong>.</li>
              <li>O aplicativo cria atalho na Área de Trabalho e Menu Iniciar e abre em janela dedicada.</li>
            </ol>
            <p class="pwa-guide-footnote">Prefere o motor completo com FFmpeg e yt-dlp nativos no Windows? <a href="${RELEASE_META.downloadEndpoint}">Baixar instalador Windows (.exe)</a>.</p>
          `;
        }
      }

      modal.classList.add("is-open");
      this._guideModal = modal;
    },

    closeGuideModal() {
      const modal = document.getElementById("central-pwa-guide-modal");
      if (modal) modal.classList.remove("is-open");
    },

    ensureOfflineBanner() {
      if (document.getElementById("central-offline-banner")) return;
      const el = document.createElement("div");
      el.id = "central-offline-banner";
      el.className = "pwa-offline-banner";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      el.innerHTML = `<span>Modo offline ativo — interface em cache local pronta para uso.</span>`;
      document.body.appendChild(el);
      this._offlineEl = el;
      this.updateOfflineBanner();
    },

    updateOfflineBanner() {
      const el = this._offlineEl || document.getElementById("central-offline-banner");
      if (!el) return;
      el.hidden = this.isOnline;
      el.setAttribute("aria-hidden", this.isOnline ? "true" : "false");
      el.classList.toggle("is-visible", !this.isOnline);
    },
  };

  window.CentralPWA = CentralPWA;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => CentralPWA.init());
  } else {
    CentralPWA.init();
  }
})();
