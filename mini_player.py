"""
Motor de Áudio Nativo (Windows MCI) + Sincronizador de Letras .LRC em Tempo Real (Karaokê):
- Reproduz arquivos `.mp3`, `.m4a`, `.mp4` e `.wav` diretamente via `winmm.dll` (`mciSendStringW`),
  sem abrir janelas externas e sem exigir bibliotecas pesadas de terceiros.
- Para formatos `.flac` e `.opus`, gera de forma transparente e silenciosa (`CREATE_NO_WINDOW`)
  um cache temporário `.wav` via FFmpeg em `~/.central_de_musica/player_cache` para reprodução imediata.
- Lê arquivos `.lrc` laterais ou letras embutidas (`SYLT` / `USLT` / `©lyr` / `LYRICS`) e retorna o verso
  exato cantado no milissegundo atual da reprodução.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus


@dataclass
class LrcLine:
    time_ms: int
    text: str


@dataclass
class LyricTriplet:
    previous_line: str = ""
    current_line: str = ""
    next_line: str = ""
    is_synced: bool = False


def parse_lrc_content(raw_lrc: str) -> list[LrcLine]:
    """Converte conteúdo .LRC em lista ordenada de LrcLine(time_ms, text)."""
    if not raw_lrc:
        return []
    pattern = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\](.*)")
    entries: list[LrcLine] = []
    for raw_line in raw_lrc.splitlines():
        m = pattern.match(raw_line.strip())
        if m:
            mins = int(m.group(1))
            secs = int(m.group(2))
            frac = m.group(3) or "0"
            ms = int(frac.ljust(3, "0")[:3])
            total_ms = (mins * 60 + secs) * 1000 + ms
            text = m.group(4).strip()
            if text:
                entries.append(LrcLine(time_ms=total_ms, text=text))
    entries.sort(key=lambda x: x.time_ms)
    return entries


def load_lyrics_for_media(media_path: str | Path) -> tuple[list[LrcLine], list[str]]:
    """
    Procura letras sincronizadas (.lrc lateral ou frame SYLT) ou letras estáticas (USLT/©lyr/LYRICS).
    Retorna `(synced_lines, plain_lines)`.
    """
    path = Path(media_path)
    if not path.exists():
        return [], []

    # 1. Verifica arquivo .lrc lateral de mesmo nome
    lrc_sidecar = path.with_suffix(".lrc")
    if lrc_sidecar.exists():
        try:
            content = lrc_sidecar.read_text(encoding="utf-8", errors="replace")
            parsed = parse_lrc_content(content)
            if parsed:
                return parsed, []
        except Exception:
            pass

    ext = path.suffix.lower()
    try:
        if ext == ".mp3":
            tags = ID3(str(path))
            sylts = tags.getall("SYLT")
            if sylts and sylts[0].text:
                synced = [
                    LrcLine(time_ms=int(ts), text=str(txt).strip())
                    for txt, ts in sylts[0].text
                    if str(txt).strip()
                ]
                synced.sort(key=lambda x: x.time_ms)
                if synced:
                    return synced, []
            uslts = tags.getall("USLT")
            if uslts and uslts[0].text:
                plain_text = str(uslts[0].text)
                maybe_lrc = parse_lrc_content(plain_text)
                if maybe_lrc:
                    return maybe_lrc, []
                return [], [ln.strip() for ln in plain_text.splitlines() if ln.strip()]

        elif ext in (".m4a", ".mp4"):
            mp4 = MP4(str(path))
            if mp4.tags and "\xa9lyr" in mp4.tags:
                raw_lyr = str(mp4.tags["\xa9lyr"][0])
                maybe_lrc = parse_lrc_content(raw_lyr)
                if maybe_lrc:
                    return maybe_lrc, []
                return [], [ln.strip() for ln in raw_lyr.splitlines() if ln.strip()]

        elif ext in (".flac", ".opus"):
            obj = FLAC(str(path)) if ext == ".flac" else OggOpus(str(path))
            if "LYRICS" in obj:
                raw_lyr = "\n".join(obj["LYRICS"])
                maybe_lrc = parse_lrc_content(raw_lyr)
                if maybe_lrc:
                    return maybe_lrc, []
                return [], [ln.strip() for ln in raw_lyr.splitlines() if ln.strip()]
    except Exception:
        pass

    return [], []


def get_lyric_at_timestamp(
    synced_lines: list[LrcLine],
    plain_lines: list[str],
    position_ms: int,
    duration_ms: int = 1,
) -> LyricTriplet:
    """Retorna o verso anterior, atual e próximo para o tempo `position_ms`."""
    if synced_lines:
        active_idx = -1
        for i, line in enumerate(synced_lines):
            if position_ms >= line.time_ms:
                active_idx = i
            else:
                break

        if active_idx == -1:
            nxt = synced_lines[0].text if synced_lines else ""
            return LyricTriplet(previous_line="", current_line="♪ Aguardando entrada vocal...", next_line=nxt, is_synced=True)

        prev_txt = synced_lines[active_idx - 1].text if active_idx > 0 else ""
        curr_txt = synced_lines[active_idx].text
        next_txt = synced_lines[active_idx + 1].text if active_idx + 1 < len(synced_lines) else ""
        return LyricTriplet(previous_line=prev_txt, current_line=f"♪ {curr_txt}", next_line=next_txt, is_synced=True)

    if plain_lines:
        # Progresso proporcional estimado quando só há letra estática
        ratio = min(max(position_ms / max(1, duration_ms), 0.0), 0.999)
        idx = int(ratio * len(plain_lines))
        prev_txt = plain_lines[idx - 1] if idx > 0 else ""
        curr_txt = plain_lines[idx]
        next_txt = plain_lines[idx + 1] if idx + 1 < len(plain_lines) else ""
        return LyricTriplet(previous_line=prev_txt, current_line=curr_txt, next_line=next_txt, is_synced=False)

    return LyricTriplet(current_line="Sem letra sincronizada (.lrc) para esta faixa.", is_synced=False)
