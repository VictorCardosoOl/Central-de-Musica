/* Central Studio — Exportador Direto de Playlists Filtradas (.M3U / .PLS) */

window.StudioPlaylistExportMixin = {
  _stripPlaylistBreaks(value) {
    return String(value || "")
      .replace(/[\r\n]+/g, " ")
      .trim();
  },

  _buildPlaylistFilename(format, filterSummary) {
    const ext = format === "pls" ? "pls" : "m3u";
    const slug = String(filterSummary || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 40);
    return `central-studio-${slug || "biblioteca"}.${ext}`;
  },

  getFilteredLibraryState() {
    const searchEl = document.getElementById("library-search-input");
    const q = ((searchEl && searchEl.value) || "").trim().toLowerCase();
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
    if (this.libSort === "artist") {
      sorted.sort((a, b) => (a.artist || "").localeCompare(b.artist || "") || (a.title || "").localeCompare(b.title || ""));
    } else if (this.libSort === "title") {
      sorted.sort((a, b) => (a.title || "").localeCompare(b.title || ""));
    } else if (this.libSort === "genre") {
      sorted.sort((a, b) => (a.genre || "").localeCompare(b.genre || "") || (a.artist || "").localeCompare(b.artist || ""));
    } else if (this.libSort === "year") {
      sorted.sort((a, b) => String(b.year || "").localeCompare(String(a.year || "")));
    }

    const filterParts = [];
    if (this.libFilter && this.libFilter !== "all") {
      const names = {
        nacional: "Nacional",
        internacional: "Internacional",
        external: "Externas",
        duplicates: "Duplicatas",
        no_lyrics: "Sem Letra",
        bad_cover: "Capa Pendente",
        incomplete: "Pendencias",
      };
      filterParts.push(names[this.libFilter] || this.libFilter);
    }
    if (this.libGenreFilter) filterParts.push(this.libGenreFilter);
    if (this.libArtistFilter) filterParts.push(this.libArtistFilter);
    if (q) filterParts.push(q);

    return {
      tracks: sorted,
      filterLabel: filterParts.length ? filterParts.join(" · ") : "Biblioteca Completa",
      filterSlug: filterParts.join("-"),
    };
  },

  generateM3uContent(tracks, playlistName) {
    const lines = ["#EXTM3U"];
    const safeName = this._stripPlaylistBreaks(playlistName);
    if (safeName) lines.push(`#PLAYLIST:${safeName}`);
    for (const track of tracks) {
      const location = this._stripPlaylistBreaks(track.file_path || track.file_name || "");
      if (!location) continue;
      const rawDur = Number(track.duration_sec);
      const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.round(rawDur) : -1;
      const artist = this._stripPlaylistBreaks(track.artist || "Artista Desconhecido");
      const title = this._stripPlaylistBreaks(track.title || track.file_name || "Faixa");
      lines.push(`#EXTINF:${dur},${artist} - ${title}`);
      lines.push(location);
    }
    return `${lines.join("\n")}\n`;
  },

  generatePlsContent(tracks) {
    const valid = tracks.filter((t) => Boolean(this._stripPlaylistBreaks(t.file_path || t.file_name || "")));
    const lines = ["[playlist]"];
    valid.forEach((track, idx) => {
      const n = idx + 1;
      const location = this._stripPlaylistBreaks(track.file_path || track.file_name || "");
      const rawDur = Number(track.duration_sec);
      const dur = Number.isFinite(rawDur) && rawDur > 0 ? Math.round(rawDur) : -1;
      const artist = this._stripPlaylistBreaks(track.artist || "Artista Desconhecido");
      const title = this._stripPlaylistBreaks(track.title || track.file_name || "Faixa");
      lines.push(`File${n}=${location}`);
      lines.push(`Title${n}=${artist} - ${title}`);
      lines.push(`Length${n}=${dur}`);
    });
    lines.push(`NumberOfEntries=${valid.length}`);
    lines.push("Version=2");
    return `${lines.join("\n")}\n`;
  },

  updatePlaylistExportButtons(filteredCount) {
    const m3uBtn = document.getElementById("btn-export-m3u");
    const plsBtn = document.getElementById("btn-export-pls");
    const empty = filteredCount <= 0;
    if (m3uBtn) {
      m3uBtn.disabled = empty;
      m3uBtn.title = empty
        ? "Nenhuma faixa corresponde aos filtros atuais"
        : `Exportar ${filteredCount} faixa(s) filtrada(s) em formato Extended M3U (.m3u)`;
    }
    if (plsBtn) {
      plsBtn.disabled = empty;
      plsBtn.title = empty
        ? "Nenhuma faixa corresponde aos filtros atuais"
        : `Exportar ${filteredCount} faixa(s) filtrada(s) em formato PLS v2 (.pls)`;
    }
  },

  exportFilteredPlaylist(format = "m3u") {
    const fmt = format === "pls" ? "pls" : "m3u";
    const { tracks, filterLabel, filterSlug } = this.getFilteredLibraryState();

    if (!tracks.length) {
      this.showToast("Nenhuma faixa na visão filtrada atual para exportar.", "warning");
      return null;
    }

    const playlistTitle = `Central Studio — ${filterLabel}`;
    const content = fmt === "pls"
      ? this.generatePlsContent(tracks)
      : this.generateM3uContent(tracks, playlistTitle);
    const filename = this._buildPlaylistFilename(fmt, filterSlug);
    const mime = fmt === "pls" ? "audio/x-scpls;charset=utf-8" : "audio/x-mpegurl;charset=utf-8";

    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);

    this._lastPlaylistExport = {
      format: fmt,
      filename,
      count: tracks.length,
      filterLabel,
      content,
    };

    this.showToast(
      `Playlist ${fmt.toUpperCase()} exportada (${tracks.length} faixa${tracks.length === 1 ? "" : "s"}) — ${filename}`,
      "success"
    );
    return this._lastPlaylistExport;
  },
};
