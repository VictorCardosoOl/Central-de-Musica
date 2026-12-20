"""
Módulo de Engenharia de Áudio e Vídeo via FFmpeg & DSP (Sem Shell=True):
1. Cálculo Real de Normalização de Volume (EBU R128 / LUFS & True Peak).
2. Remoção Automática de Silêncio no Início/Fim (`silenceremove`), Fade-In/Out Suave
   e Normalização Física Ativa (`loudnorm=I=-14:TP=-1.0:LRA=11`) para aparelhos sem suporte a ReplayGain.
3. Detecção Automática de BPM (Batidas por Minuto) e Tom Musical (Musical Key — Perfil Krumhansl-Schmuckler)
   decodificando um trecho de 45s para PCM mono via FFmpeg e analisando com NumPy FFT.
4. Gerador de Espectrograma de Frequências (`showspectrumpic`) para auditoria visual de qualidade (20 kHz).
5. Divisão Automática de Vídeos Longos / Álbuns por Capítulos (Chapter Splitter).
6. Organizador e Re-Tagger em Lote de Arquivos Locais já existentes no PC.
7. Recorte de Capa 1:1 com Alinhamento Configurável (Centro, Esquerda/Topo, Direita/Base).
"""

from __future__ import annotations

from collections import Counter
import hashlib
import math
import os
import re
import shutil
import subprocess
import unicodedata
from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Literal

import numpy as np
from PIL import Image

from enrichment import (
    fetch_lyrics_lrclib,
    fetch_official_catalog_metadata,
    smart_clean_title,
)
from library_db import write_media_server_assets
from metadata_engine import ChapterMarker, MediaMetadata, read_metadata_inspector, write_metadata
from security import MAX_IMAGE_BYTES, SecurityError, build_safe_media_path

CropAnchor = Literal["center", "top_left", "bottom_right"]


def get_no_window_creationflags() -> int:
    """
    Retorna a flag `subprocess.CREATE_NO_WINDOW` (0x08000000) no Windows para garantir
    que nenhuma janela preta de terminal (cmd/ffmpeg) pisque na tela do usuário final.
    """
    if os.name == "nt":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0

# Perfis tonais de Krumhansl-Schmuckler (Maior e Menor) para detecção de Tom Musical
_MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Mapa Harmônico da Roda de Camelot (Camelot Wheel) para DJs e Mixagem Harmônica (Plexamp / Rekordbox / Serato)
CAMELOT_MAP: dict[str, str] = {
    "Abm": "1A", "G#m": "1A", "B": "1B",
    "Ebm": "2A", "D#m": "2A", "F#": "2B", "Gb": "2B",
    "Bbm": "3A", "A#m": "3A", "Db": "3B", "C#": "3B",
    "Fm": "4A", "Ab": "4B", "G#": "4B",
    "Cm": "5A", "Eb": "5B", "D#": "5B",
    "Gm": "6A", "Bb": "6B", "A#": "6B",
    "Dm": "7A", "F": "7B",
    "Am": "8A", "C": "8B",
    "Em": "9A", "G": "9B",
    "Bm": "10A", "D": "10B",
    "F#m": "11A", "Gbm": "11A", "A": "11B",
    "C#m": "12A", "Dbm": "12A", "E": "12B",
}


def camelot_from_musical_key(key: str) -> str:
    """Converte um Tom Musical (ex: 'Am', 'F#m', 'C') para a notação harmônica Camelot (ex: '8A', '11A', '8B')."""
    if not key:
        return ""
    clean = key.strip().split()[0]
    return CAMELOT_MAP.get(clean, "")


def parse_timecode_to_seconds(tc: str) -> float | None:
    """Converte 'mm:ss' ou 'hh:mm:ss' para segundos float seguros."""
    if not tc or not tc.strip():
        return None
    s = tc.strip()
    if not re.match(r"^\d{1,2}(:\d{1,2}){1,2}(\.\d{1,3})?$", s):
        return None
    parts = s.split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60.0 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])
    except ValueError:
        return None
    return None


DSP_MASTERING_PRESETS: dict[str, str] = {
    "Original (Transparente)": "",
    "Bass Boost (+4dB Sub-Grave)": "equalizer=f=62:width_type=o:width=1.2:g=4.2",
    "Clareza Vocal & Acústico": "highpass=f=45,equalizer=f=3200:width_type=o:width=1.5:g=2.5",
    "Slowed + Reverb (Ambient)": "asetrate=44100*0.88,aresample=44100,aecho=0.8:0.88:60:0.25",
    "Afinação 432 Hz (Relaxamento)": "asetrate=44100*0.981818,aresample=44100,atempo=1.018518",
}


@dataclass
class LoudnessAnalysis:
    integrated_lufs: float
    true_peak_dbfs: float
    replaygain_db: float
    peak_linear: float
    formatted_gain: str
    formatted_peak: str


@dataclass
class BpmAndKeyResult:
    bpm: int
    musical_key: str


def analyze_ebur128_loudness(
    file_path: str | Path,
    ffmpeg_path: str | None,
    target_lufs: float = -14.0,
    timeout_sec: int = 45,
) -> LoudnessAnalysis | None:
    """Mede a sonoridade real EBU R128 (LUFS) e o True Peak do arquivo usando o FFmpeg."""
    path = Path(file_path).resolve()
    if not path.exists() or not ffmpeg_path or not Path(ffmpeg_path).exists():
        return None

    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-filter_complex",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            shell=False,
            creationflags=get_no_window_creationflags(),
        )
        stderr = proc.stderr or ""

        i_matches = re.findall(r"I:\s*([-\d.]+)\s*LUFS", stderr)
        tp_matches = re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", stderr)

        if not i_matches:
            return None

        integrated_lufs = float(i_matches[-1])
        true_peak_dbfs = float(tp_matches[-1]) if tp_matches else -0.1

        gain_db = target_lufs - integrated_lufs
        peak_linear = min(2.0, max(0.0, 10 ** (true_peak_dbfs / 20.0)))

        sign = "+" if gain_db >= 0 else ""
        formatted_gain = f"{sign}{gain_db:.2f} dB ({integrated_lufs:.1f} LUFS)"
        formatted_peak = f"{peak_linear:.6f}"

        return LoudnessAnalysis(
            integrated_lufs=integrated_lufs,
            true_peak_dbfs=true_peak_dbfs,
            replaygain_db=gain_db,
            peak_linear=peak_linear,
            formatted_gain=formatted_gain,
            formatted_peak=formatted_peak,
        )
    except Exception:
        return None


def estimate_bpm_and_key_from_pcm(pcm_samples: np.ndarray, sample_rate: int = 11025) -> BpmAndKeyResult:
    """
    Estima o BPM (Batidas por Minuto, entre 65 e 185 BPM) por autocorrelação do envelope
    de energia (onset strength) e o Tom Musical (ex: 'C', 'Am', 'F#m') por correlação
    cromática com os perfis de Krumhansl-Schmuckler usando NumPy FFT.
    """
    if pcm_samples.size < sample_rate * 2:
        return BpmAndKeyResult(bpm=120, musical_key="C")

    samples = pcm_samples.astype(np.float32)
    max_abs = float(np.max(np.abs(samples)))
    if max_abs > 0:
        samples /= max_abs

    # 1. Estimativa de BPM via envelope de energia de janelas curtas
    hop = 256
    frame_len = 512
    n_frames = max(1, (len(samples) - frame_len) // hop)
    if n_frames > 32:
        frames = np.lib.stride_tricks.sliding_window_view(samples, frame_len)[::hop]
        energy = np.sum(frames * frames, axis=1)
        onset = np.maximum(0.0, np.diff(energy, prepend=energy[0]))
        onset -= float(np.mean(onset))

        # Autocorrelação via FFT
        fft_len = 1 << (2 * len(onset) - 1).bit_length()
        spec = np.fft.rfft(onset, n=fft_len)
        acorr = np.fft.irfft(spec * np.conj(spec), n=fft_len)[: len(onset)]

        env_rate = sample_rate / hop
        min_lag = max(1, int(env_rate * 60.0 / 185.0))
        max_lag = min(len(acorr) - 1, int(env_rate * 60.0 / 65.0))

        if max_lag > min_lag:
            best_lag = min_lag + int(np.argmax(acorr[min_lag:max_lag]))
            bpm_val = int(round(60.0 * env_rate / best_lag))
        else:
            bpm_val = 120
    else:
        bpm_val = 120

    # 2. Estimativa de Tom Musical (Chroma / Krumhansl-Schmuckler)
    n_fft = min(len(samples), 65536)
    windowed = samples[:n_fft] * np.hanning(n_fft)
    mag = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate)

    chroma = np.zeros(12, dtype=np.float64)
    valid = (freqs >= 65.0) & (freqs <= 2000.0)
    valid_freqs = freqs[valid]
    valid_mag = mag[valid]

    if valid_freqs.size > 0:
        midi_notes = np.round(12.0 * np.log2(valid_freqs / 440.0) + 69.0).astype(int)
        pitch_classes = midi_notes % 12
        for pc in range(12):
            chroma[pc] = float(np.sum(valid_mag[pitch_classes == pc]))

    if np.sum(chroma) > 0:
        chroma /= np.linalg.norm(chroma)
        best_corr = -999.0
        best_key = "C"
        for shift in range(12):
            maj_rot = np.roll(_MAJOR_PROFILE, shift)
            min_rot = np.roll(_MINOR_PROFILE, shift)
            c_maj = float(np.dot(chroma, maj_rot / np.linalg.norm(maj_rot)))
            c_min = float(np.dot(chroma, min_rot / np.linalg.norm(min_rot)))
            if c_maj > best_corr:
                best_corr = c_maj
                best_key = _PITCH_NAMES[shift]
            if c_min > best_corr:
                best_corr = c_min
                best_key = f"{_PITCH_NAMES[shift]}m"
    else:
        best_key = "C"

    return BpmAndKeyResult(bpm=max(60, min(200, bpm_val)), musical_key=best_key)


def detect_audio_bpm_and_key(
    file_path: str | Path,
    ffmpeg_path: str | None,
    timeout_sec: int = 25,
) -> BpmAndKeyResult | None:
    """
    Extrai até 40 segundos centrais de áudio em PCM 16-bit mono (11025 Hz) via FFmpeg
    e calcula o BPM e o Tom Musical da faixa.
    """
    path = Path(file_path).resolve()
    if not path.exists() or not ffmpeg_path or not Path(ffmpeg_path).exists():
        return None

    sr = 11025
    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        "10",
        "-t",
        "35",
        "-i",
        str(path),
        "-ac",
        "1",
        "-ar",
        str(sr),
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_sec,
            shell=False,
            creationflags=get_no_window_creationflags(),
        )
        raw_pcm = proc.stdout
        if not raw_pcm or len(raw_pcm) < sr * 4:
            # Tenta desde o segundo 0 para faixas muito curtas
            cmd[4] = "0"
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout_sec,
                shell=False,
                creationflags=get_no_window_creationflags(),
            )
            raw_pcm = proc.stdout
        if not raw_pcm or len(raw_pcm) < 4096:
            return None

        pcm_arr = np.frombuffer(raw_pcm, dtype=np.int16)
        return estimate_bpm_and_key_from_pcm(pcm_arr, sample_rate=sr)
    except Exception:
        return None


def apply_audio_dsp_filters(
    file_path: str | Path,
    ffmpeg_path: str | None,
    trim_silence: bool = False,
    apply_active_loudnorm: bool = False,
    dsp_preset_name: str = "Original (Transparente)",
    clip_start_sec: float | None = None,
    clip_end_sec: float | None = None,
    timeout_sec: int = 120,
) -> bool:
    """
    Aplica filtros de processamento de sinal de áudio e corte de trecho (Clip Trimmer) via FFmpeg:
    - `clip_start_sec` / `clip_end_sec`: Recorta trecho específico (ex: 00:30 até 02:15).
    - `trim_silence`: Corta silêncio digital inicial e final abaixo de -50dB (`silenceremove`) + micro fade-in.
    - `dsp_preset_name`: Preset de masterização/efeito DSP opcional.
    - `apply_active_loudnorm`: Normaliza fisicamente o áudio para -14.0 LUFS / True Peak -1.0 dB (`loudnorm`).
    """
    preset_expr = DSP_MASTERING_PRESETS.get(dsp_preset_name, "")
    has_clip = (clip_start_sec is not None and clip_start_sec > 0) or (clip_end_sec is not None and clip_end_sec > 0)

    if not trim_silence and not apply_active_loudnorm and not preset_expr and not has_clip:
        return False

    path = Path(file_path).resolve()
    if not path.exists() or not ffmpeg_path or not Path(ffmpeg_path).exists():
        return False

    filters: list[str] = []
    if trim_silence:
        filters.append(
            "silenceremove=start_periods=1:start_duration=0.15:start_threshold=-50dB:"
            "stop_periods=1:stop_duration=0.5:stop_threshold=-50dB"
        )
        filters.append("afade=t=in:ss=0:d=0.15")
    if preset_expr:
        filters.append(preset_expr)
    if apply_active_loudnorm:
        filters.append("loudnorm=I=-14:TP=-1.0:LRA=11")

    tmp_out = path.with_name(f"{path.stem}._dsp_tmp{path.suffix}")

    ext = path.suffix.lower()
    codec_args: list[str] = []
    if ext == ".mp3":
        codec_args = ["-c:a", "libmp3lame", "-b:a", "320k"]
    elif ext == ".flac":
        codec_args = ["-c:a", "flac"]
    elif ext in (".m4a", ".mp4"):
        codec_args = ["-c:a", "aac", "-b:a", "256k"]
    elif ext == ".opus":
        codec_args = ["-c:a", "libopus", "-b:a", "160k"]

    time_args: list[str] = []
    if clip_start_sec is not None and clip_start_sec >= 0:
        time_args.extend(["-ss", f"{clip_start_sec:.3f}"])
    if clip_end_sec is not None and clip_end_sec > (clip_start_sec or 0.0):
        time_args.extend(["-to", f"{clip_end_sec:.3f}"])

    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *time_args,
        "-i",
        str(path),
    ]
    if filters:
        cmd.extend(["-af", ",".join(filters), *codec_args])
    else:
        cmd.extend(["-c", "copy"])
    cmd.append(str(tmp_out))

    try:
        subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_sec,
            check=True,
            shell=False,
            creationflags=get_no_window_creationflags(),
        )
        if tmp_out.exists() and tmp_out.stat().st_size > 1024:
            shutil.move(str(tmp_out), str(path))
            return True
    except Exception:
        pass
    finally:
        if tmp_out.exists():
            try:
                tmp_out.unlink()
            except Exception:
                pass
    return False


def generate_audio_spectrogram(
    file_path: str | Path,
    ffmpeg_path: str | None,
    output_png: str | Path | None = None,
    timeout_sec: int = 35,
) -> Path | None:
    """
    Gera um gráfico de espectrograma de frequências (até 22 kHz) em PNG usando o filtro
    `showspectrumpic` do FFmpeg para auditar visualmente a qualidade real do áudio.
    """
    path = Path(file_path).resolve()
    if not path.exists() or not ffmpeg_path or not Path(ffmpeg_path).exists():
        return None

    if output_png is None:
        out_dir = Path.home() / ".central_de_musica" / "spectrograms"
        out_dir.mkdir(parents=True, exist_ok=True)
        output_png = out_dir / f"{path.stem}_spectrogram.png"

    out_path = Path(output_png).resolve()
    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(path),
        "-lavfi",
        "showspectrumpic=s=960x480:legend=1:color=intensity",
        str(out_path),
    ]
    try:
        subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_sec,
            check=True,
            shell=False,
            creationflags=get_no_window_creationflags(),
        )
        return out_path if out_path.exists() else None
    except Exception:
        return None


def split_media_by_chapters(
    source_file: str | Path,
    base_dir: str | Path,
    base_meta: MediaMetadata,
    chapters: list[ChapterMarker],
    ffmpeg_path: str | None,
    flat_single: bool = False,
    remove_original_after_split: bool = True,
) -> list[Path]:
    src = Path(source_file).resolve()
    if not src.exists() or not chapters or not ffmpeg_path or not Path(ffmpeg_path).exists():
        return []

    ext = src.suffix.lstrip(".").lower() or "mp3"
    total_chaps = len(chapters)
    generated_files: list[Path] = []

    for idx, ch in enumerate(chapters, start=1):
        start_sec = max(0.0, ch.start_ms / 1000.0)
        end_sec = max(start_sec + 0.5, ch.end_ms / 1000.0)

        ch_path = build_safe_media_path(
            base_dir=base_dir,
            album_artist=base_meta.album_artist,
            year=base_meta.release_date[:4] if base_meta.release_date else base_meta.original_year,
            album=base_meta.album if base_meta.album != "Singles" else base_meta.title,
            track_number=idx,
            title=ch.title,
            ext=ext,
            flat_single=flat_single,
            origin=base_meta.origin or None,
            genre=base_meta.genre or None,
        )
        ch_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(ffmpeg_path),
            "-hide_banner",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-to",
            f"{end_sec:.3f}",
            "-i",
            str(src),
            "-c",
            "copy",
            str(ch_path),
        ]

        try:
            subprocess.run(
                cmd,
                capture_output=True,
                timeout=120,
                check=True,
                shell=False,
                creationflags=get_no_window_creationflags(),
            )
            if ch_path.exists():
                ch_meta = MediaMetadata(
                    title=ch.title,
                    artist=base_meta.artist,
                    album_artist=base_meta.album_artist,
                    album=base_meta.album if base_meta.album != "Singles" else base_meta.title,
                    track_number=idx,
                    track_total=total_chaps,
                    disc_number=base_meta.disc_number,
                    disc_total=base_meta.disc_total,
                    is_compilation=base_meta.is_compilation,
                    composer=base_meta.composer,
                    lyricist=base_meta.lyricist,
                    producer=base_meta.producer,
                    record_label=base_meta.record_label,
                    release_date=base_meta.release_date,
                    original_year=base_meta.original_year,
                    genre=base_meta.genre,
                    isrc=base_meta.isrc,
                    musicbrainz_track_id=base_meta.musicbrainz_track_id,
                    explicit=base_meta.explicit,
                    bpm=base_meta.bpm,
                    initial_key=base_meta.initial_key,
                    cover_bytes=base_meta.cover_bytes,
                    replaygain_track_gain=base_meta.replaygain_track_gain,
                    replaygain_track_peak=base_meta.replaygain_track_peak,
                    source_url=base_meta.source_url,
                )
                try:
                    write_metadata(ch_path, ch_meta, write_lrc_sidecar=False)
                except Exception:
                    pass
                generated_files.append(ch_path)
        except Exception:
            continue

    if generated_files and remove_original_after_split and src.exists() and src not in generated_files:
        try:
            src.unlink()
        except Exception:
            pass

    return generated_files


def generate_cue_sheet(
    media_file: str | Path,
    meta: MediaMetadata,
    chapters: list[ChapterMarker],
) -> Path | None:
    """
    Gera um arquivo `.cue` (Cue Sheet padrão para Foobar2000, Poweramp e VLC) ao lado do
    arquivo de áudio único quando ele possui capítulos e o usuário prefere Gapless Playback contínuo.
    """
    src = Path(media_file).resolve()
    if not src.exists() or not chapters:
        return None

    fmt_label = "FLAC" if src.suffix.lower() == ".flac" else ("MP3" if src.suffix.lower() == ".mp3" else "WAVE")
    cue_path = src.with_suffix(".cue")

    def _ms_to_cue_index(ms: int) -> str:
        total_secs = max(0, ms) // 1000
        frames = int(((max(0, ms) % 1000) / 1000.0) * 75)
        mins, secs = divmod(total_secs, 60)
        return f"{mins:02d}:{secs:02d}:{frames:02d}"

    safe_album = (meta.album if meta.album != "Singles" else meta.title).replace('"', "'")
    safe_artist = meta.artist.replace('"', "'")
    lines = [
        f'REM GENRE "{meta.genre}"',
        f'REM DATE "{meta.release_date[:4] if meta.release_date else meta.original_year}"',
        f'PERFORMER "{safe_artist}"',
        f'TITLE "{safe_album}"',
        f'FILE "{src.name}" {fmt_label}',
    ]
    for idx, ch in enumerate(chapters, start=1):
        ch_title = ch.title.replace('"', "'")
        lines.append(f"  TRACK {idx:02d} AUDIO")
        lines.append(f'    TITLE "{ch_title}"')
        lines.append(f'    PERFORMER "{safe_artist}"')
        lines.append(f"    INDEX 01 {_ms_to_cue_index(ch.start_ms)}")

    cue_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return cue_path


def organize_and_retag_local_folder(
    source_folder: str | Path,
    target_library_root: str | Path,
    ffmpeg_path: str | None = None,
    use_online_catalog: bool = True,
    fetch_lrc: bool = True,
    write_plex_assets: bool = True,
    folder_template: str = "nacional_artista_album",
    custom_template: str = "",
    normalize_genres: bool = True,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> list[Path]:
    """
    Importa uma pasta local do computador contendo arquivos `.mp3`, `.flac`, `.m4a` ou `.opus`,
    limpa o nome do arquivo (`smart_clean_title`), consulta opcionalmente o catálogo oficial
    (iTunes/MusicBrainz + LRCLIB), mede LUFS/BPM/Key via FFmpeg, grava todas as tags padronizadas
    e organiza na estrutura `Artista do Álbum / (Ano) Álbum / 01 - Faixa.ext`.
    """
    src_dir = Path(source_folder).resolve()
    dst_root = Path(target_library_root).resolve()
    if not src_dir.exists():
        return []

    supported_exts = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
    files = sorted(
        [p for p in src_dir.rglob("*") if p.is_file() and p.suffix.lower() in supported_exts]
    )
    if not files:
        return []

    organized_paths: list[Path] = []
    total = len(files)

    for idx, f_path in enumerate(files, start=1):
        # Inferência inteligente de Artista e Álbum pela estrutura de pastas (ex: Biblioteca / Artista / Album / Faixa.mp3)
        parent_name = f_path.parent.name
        grandparent_name = f_path.parent.parent.name if f_path.parent.parent != f_path.parent else ""

        inferred_artist = src_dir.name
        inferred_album = "Singles"
        inferred_year = "2026"

        if f_path.resolve().is_relative_to(dst_root):
            rel_parts = f_path.resolve().relative_to(dst_root).parts
            if len(rel_parts) >= 3:
                inferred_artist = rel_parts[0]
                inferred_album = rel_parts[1]
            elif len(rel_parts) == 2:
                inferred_artist = rel_parts[0]
        elif f_path.parent != src_dir:
            if grandparent_name and f_path.parent.parent != src_dir:
                inferred_artist = grandparent_name
                inferred_album = parent_name
            else:
                inferred_artist = parent_name

        # Se o nome do álbum começa com "(Ano) Nome do Álbum", separa o ano e o álbum limpo
        year_album_match = re.match(r"^\((\d{4})\)\s*(.+)$", inferred_album)
        if year_album_match:
            inferred_year = year_album_match.group(1)
            inferred_album = year_album_match.group(2).strip()

        # Extrai número da faixa se houver no início do nome (ex: "01 - Faixa", "05. Faixa", "Track 03")
        track_num_match = re.match(r"^(?:track\s*)?(\d{1,3})\s*[-._\s]\s*(.+)$", f_path.stem, flags=re.IGNORECASE)
        if track_num_match:
            track_num = int(track_num_match.group(1))
            raw_stem = track_num_match.group(2).strip()
        else:
            track_num = idx
            raw_stem = f_path.stem.strip()

        cleaned = smart_clean_title(raw_stem, fallback_artist=inferred_artist)
        title = cleaned.title
        artist = cleaned.artist
        album_artist = re.sub(r"\s+feat\..*$", "", artist, flags=re.IGNORECASE).strip() or artist
        album = inferred_album
        year = inferred_year
        orig_year = inferred_year
        genre = "Music"
        isrc = ""
        mb_id = ""
        explicit = False
        track_tot = total
        cover_bytes: bytes | None = None

        # Verifica se já há capa local legítima (ignora Folder.jpg oculto/sistema gerado pelo WMP)
        for local_cov in ("cover.jpg", "folder.jpg", "front.jpg", "cover.png"):
            cov_candidate = f_path.parent / local_cov
            if cov_candidate.exists():
                if os.name == "nt":
                    try:
                        import ctypes
                        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(cov_candidate))
                        if attrs != -1 and (attrs & 0x06):  # Hidden or System
                            continue
                    except Exception:
                        pass
                try:
                    cover_bytes = crop_cover_with_anchor(cov_candidate.read_bytes(), anchor="center", target_size=800)
                    break
                except Exception:
                    pass

        if progress_callback:
            progress_callback(idx, total, f"Atualizando CD/Arquivo externo [{idx}/{total}]: {artist} - {title}")

        if use_online_catalog:
            cat = fetch_official_catalog_metadata(artist, title, fetch_high_res_cover=(cover_bytes is None))
            if cat:
                title = cat.title or title
                artist = cat.artist or artist
                album_artist = cat.album_artist or album_artist
                if album == "Singles" and cat.album:
                    album = cat.album
                year = cat.release_date or year
                orig_year = cat.original_year or orig_year
                genre = cat.genre or genre
                isrc = cat.isrc or isrc
                mb_id = cat.musicbrainz_track_id or mb_id
                explicit = cat.explicit
                if cat.track_number > 0 and not track_num_match:
                    track_num = cat.track_number
                if cat.track_total > 0:
                    track_tot = cat.track_total
                if cover_bytes is None and cat.artwork_bytes:
                    try:
                        cover_bytes = crop_cover_with_anchor(cat.artwork_bytes, anchor="center", target_size=800)
                    except Exception:
                        cover_bytes = None

        from library_organizer import detect_origin, normalize_primary_genre

        genre = normalize_primary_genre(genre, enabled=normalize_genres, artist_hint=album_artist or artist)
        origin = detect_origin(
            artist=album_artist or artist,
            title=title,
            album=album,
            genre=genre,
            isrc=isrc,
        )

        ext = f_path.suffix.lstrip(".").lower()
        new_path = build_safe_media_path(
            base_dir=dst_root,
            album_artist=album_artist,
            year=year,
            album=album,
            track_number=track_num,
            title=title,
            ext=ext,
            flat_single=False,
            origin=origin,
            genre=genre,
            folder_template=folder_template,
            custom_template=custom_template,
        )
        new_path.parent.mkdir(parents=True, exist_ok=True)
        if f_path.resolve() != new_path.resolve():
            shutil.copy2(str(f_path), str(new_path))
            # Se o arquivo original estava dentro da própria biblioteca raiz (ex: usuário colou o CD na pasta do artista),
            # remove o arquivo antigo sem padrão após copiar para o caminho padronizado
            if f_path.resolve().is_relative_to(dst_root) and new_path.exists():
                try:
                    f_path.unlink()
                except Exception:
                    pass

        meta = MediaMetadata(
            title=title,
            artist=artist,
            album_artist=album_artist,
            album=album,
            track_number=track_num,
            track_total=track_tot,
            release_date=year,
            original_year=orig_year,
            origin=origin,
            genre=genre,
            isrc=isrc,
            musicbrainz_track_id=mb_id,
            explicit=explicit,
            cover_bytes=cover_bytes,
        )

        if ffmpeg_path:
            loud = analyze_ebur128_loudness(new_path, ffmpeg_path=ffmpeg_path)
            if loud:
                meta.replaygain_track_gain = loud.formatted_gain
                meta.replaygain_track_peak = loud.formatted_peak
            bk = detect_audio_bpm_and_key(new_path, ffmpeg_path=ffmpeg_path)
            if bk:
                meta.bpm = bk.bpm
                meta.initial_key = bk.musical_key

        if fetch_lrc and ext != "mp4":
            lrc = fetch_lyrics_lrclib(artist=artist, title=title, album=album)
            if lrc.synced_lrc:
                meta.synced_lyrics_lrc = lrc.synced_lrc
            elif lrc.plain_lyrics:
                meta.unsynced_lyrics = lrc.plain_lyrics

        try:
            write_metadata(new_path, meta, write_lrc_sidecar=False)
        except Exception:
            pass

        if folder_template in ("nacional_artista", "artista"):
            from library_organizer import cleanup_shared_folder_art
            cleanup_shared_folder_art(new_path.parent)
        elif write_plex_assets:
            try:
                write_media_server_assets(
                    album_dir=new_path.parent,
                    album_title=album,
                    album_artist=album_artist,
                    year=year,
                    genre=genre,
                    cover_bytes=cover_bytes,
                )
            except Exception:
                pass

        organized_paths.append(new_path)

    return organized_paths


def crop_cover_with_anchor(
    raw_bytes: bytes,
    anchor: CropAnchor = "center",
    target_size: int = 800,
) -> bytes:
    if not raw_bytes or not isinstance(raw_bytes, (bytes, bytearray)):
        raise SecurityError("Dados de capa vazios.")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise SecurityError("Imagem de capa excede 15 MB.")

    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(BytesIO(raw_bytes)) as img:
            img.load()
            w, h = img.size
            if w <= 0 or h <= 0 or (w * h > Image.MAX_IMAGE_PIXELS):
                raise SecurityError("Dimensões de imagem inválidas.")

            rgb = img.convert("RGB")
            min_side = min(w, h)

            if anchor == "top_left":
                left, top = 0, 0
            elif anchor == "bottom_right":
                left, top = w - min_side, h - min_side
            else:
                left = (w - min_side) // 2
                top = (h - min_side) // 2

            square = rgb.crop((left, top, left + min_side, top + min_side))
            if min_side != target_size:
                square = square.resize((target_size, target_size), Image.Resampling.LANCZOS)

            buf = BytesIO()
            square.save(
                buf,
                format="JPEG",
                quality=92,
                optimize=True,
                progressive=False,
                subsampling=0,
            )
            return buf.getvalue()
    except SecurityError:
        raise
    except Exception as exc:
        raise SecurityError(f"Imagem de capa malformada: {exc}") from exc


@dataclass
class DuplicateGroup:
    reason: str
    key: str
    keep_file: Path
    duplicate_files: list[Path]
    reclaimable_bytes: int


@dataclass
class AnalyzedTrackItem:
    file_path: str
    rel_path: str
    title: str
    artist: str
    album_artist: str
    album: str
    year: str
    genre: str
    isrc: str
    duration_sec: int
    bitrate_kbps: int
    file_size: int
    ext: str
    sha256: str
    version_tags: list[str] = field(default_factory=list)
    collab_artists: list[str] = field(default_factory=list)
    cover_quality: str = "missing"
    has_lyrics: bool = False
    distinct_version_note: str = ""


@dataclass
class DuplicateVersionGroup:
    group_id: str
    classification: Literal["exact_duplicate", "possible_duplicate", "different_version"]
    label: str
    song_key: str
    nuances: list[str] = field(default_factory=list)
    recommended_keep: str = ""
    items: list[AnalyzedTrackItem] = field(default_factory=list)


_VERSION_MARKER_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("ao_vivo", re.compile(r"\b(?:ao\s+vivo|live|unplugged|ac[uú]stico\s+mtv|tour|show)\b", re.I)),
    ("acustico", re.compile(r"\b(?:ac[uú]stico|acoustic|voz\s+e\s+viol[aã]o|piano\s+version)\b", re.I)),
    ("remix", re.compile(r"\b(?:remix|mix|edit|club|extended|dj|dub|slowed|reverb|sped\s+up)\b", re.I)),
    ("remaster", re.compile(r"\b(?:remaster(?:ed)?|anniversary|deluxe)\b", re.I)),
    ("regravacao", re.compile(r"\b(?:regrava[çc][aã]o|re-recorded|new\s+version|vers[aã]o\s+est[uú]dio|20\d{2}\s+version)\b", re.I)),
    ("instrumental", re.compile(r"\b(?:instrumental|karaoke|playback)\b", re.I)),
]


def _fold_ascii(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def extract_version_markers(title: str = "", album: str = "", stem: str = "") -> set[str]:
    combined = f"{title} {album} {stem}"
    markers: set[str] = set()
    for tag, pat in _VERSION_MARKER_RULES:
        if pat.search(combined):
            markers.add(tag)
    return markers


def extract_collab_artists(artist: str = "", title: str = "", stem: str = "") -> set[str]:
    collabs: set[str] = set()
    for txt in (artist, title, stem):
        if not txt:
            continue
        m = re.search(
            r"[\(\[]?\b(?:feat\.?|ft\.?|part\.?|participa[çc][ãa]o(?:\s+de)?|with|com)\s+([^)\]\-]+)",
            txt,
            flags=re.IGNORECASE,
        )
        if m:
            raw_part = m.group(1)
            for tok in re.split(r"[,&]|\be\b|\band\b", raw_part, flags=re.IGNORECASE):
                cleaned = re.sub(r"\W+", "", _fold_ascii(tok).lower())
                if len(cleaned) >= 2:
                    collabs.add(cleaned)
    return collabs


def build_base_song_key(artist: str = "", title: str = "", stem: str = "") -> tuple[str, str]:
    """
    Constrói a chave canônica da obra (Artista Principal + Título Base), removendo marcadores
    de versão (Ao Vivo, Acústico, Remix, etc.), parcerias (feat.) e sufixos de ripper,
    para agrupar gravações da mesma música e analisar nuances entre elas.
    """
    raw_stem = re.sub(r"^\d{1,3}\s*[-._\s]\s*", "", stem or "").strip()
    cleaned = smart_clean_title(title or raw_stem, fallback_artist=artist or "")
    base_art = re.sub(
        r"\s*(?:[\(\[]?\b(?:feat\.?|ft\.?|part\.?|participa[çc][ãa]o).*)$",
        "",
        cleaned.artist or artist or "",
        flags=re.IGNORECASE,
    ).strip()
    # Se o artista for "Artista A & Artista B" ou "Artista A feat. B", usa o 1º artista como raiz da obra
    primary_art = re.split(r"\s*(?:,|&|\bcom\b)\s*", base_art, maxsplit=1, flags=re.IGNORECASE)[0].strip()

    base_ttl = cleaned.title or raw_stem
    # Remove marcadores entre parênteses/colchetes de versão ou qualidade para achar a obra base
    base_ttl = re.sub(
        r"\s*[\(\[]\s*(?:ao\s+vivo|live|ac[uú]stico|acoustic|unplugged|remix|remaster(?:ed)?(?:\s+\d{4})?|"
        r"instrumental|karaoke|mp3[_\s]*\d+k?|vers[aã]o[^)\]]*|feat\.?[^)\]]*|ft\.?[^)\]]*)\s*[\)\]]",
        "",
        base_ttl,
        flags=re.IGNORECASE,
    )
    base_ttl = re.sub(r"\s+-\s+(?:ao\s+vivo|live|ac[uú]stico|acoustic|remix).*$", "", base_ttl, flags=re.IGNORECASE)
    base_ttl = re.sub(r"\s+", " ", base_ttl).strip(" -–—")

    norm_art = re.sub(r"\W+", "", _fold_ascii(primary_art).lower())
    norm_ttl = re.sub(r"\W+", "", _fold_ascii(base_ttl).lower())
    display_key = f"{primary_art or 'Artista'} — {base_ttl or title or raw_stem}".strip()
    return f"{norm_art}::{norm_ttl}", display_key


def analyze_library_duplicates_and_versions(
    library_root: str | Path,
    history_db: Any = None,
) -> dict[str, Any]:
    """
    Analisa toda a biblioteca identificando duplicatas exatas, possíveis duplicatas e
    regravações / versões distintas / parcerias SEM nunca apagar arquivos automaticamente.
    """
    root = Path(library_root).resolve()
    empty_res: dict[str, Any] = {
        "groups": [],
        "counts": {"exact_duplicate": 0, "possible_duplicate": 0, "different_version": 0, "total_groups": 0},
        "file_flags": {},
    }
    if not root.is_dir():
        return empty_res

    from library_organizer import extract_existing_file_metadata

    supported_exts = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
    all_files = sorted(
        [
            p
            for p in root.rglob("*")
            if p.is_file()
            and p.suffix.lower() in supported_exts
            and "._dsp_tmp" not in p.name
            and ".part" not in p.name
        ]
    )
    if len(all_files) < 2:
        return empty_res

    notes_map: dict[str, str] = {}
    cached_sha_map: dict[str, tuple[int, str]] = {}
    if history_db is not None:
        try:
            for ent in history_db.list_recent(limit=5000):
                if not ent.file_path:
                    continue
                res_fp = str(Path(ent.file_path).resolve())
                if getattr(ent, "distinct_version_note", ""):
                    notes_map[res_fp] = ent.distinct_version_note
                sha_val = getattr(ent, "sha256", "") or ""
                size_val = int(getattr(ent, "file_size", 0) or 0)
                if sha_val and size_val > 0:
                    cached_sha_map[res_fp] = (size_val, sha_val)
        except Exception:
            pass

    file_sizes: dict[Path, int] = {}
    size_counts: Counter[int] = Counter()
    for f_path in all_files:
        try:
            sz = f_path.stat().st_size
            if sz > 0:
                file_sizes[f_path] = sz
                size_counts[sz] += 1
        except OSError:
            continue

    items: list[tuple[AnalyzedTrackItem, str, str]] = []
    ext_priority = {".flac": 0, ".m4a": 1, ".mp3": 2, ".opus": 3, ".mp4": 4}

    for f_path in all_files:
        try:
            f_size = file_sizes.get(f_path, 0)
            if f_size <= 0:
                continue
            resolved_str = str(f_path.resolve())
            cached_info = cached_sha_map.get(resolved_str)
            if cached_info and cached_info[0] == f_size:
                sha_hex = cached_info[1]
            elif size_counts[f_size] > 1:
                # Só calcula SHA-256 em disco quando há colisão real de tamanho sem cache válido
                sha = hashlib.sha256()
                with open(f_path, "rb") as fp:
                    while chunk := fp.read(65536):
                        sha.update(chunk)
                sha_hex = sha.hexdigest()
            else:
                sha_hex = ""

            tags = extract_existing_file_metadata(f_path)
            fallback_art = tags.artist or tags.album_artist or (
                f_path.parent.name if f_path.parent != root else "Desconhecido"
            )
            cleaned = smart_clean_title(tags.title or f_path.stem, fallback_artist=fallback_art)
            title = tags.title or cleaned.title
            artist = tags.artist or cleaned.artist
            album_artist = tags.album_artist or artist
            album = tags.album or "Singles"
            year = (tags.orig_year or tags.year or "")[:4]
            isrc = (tags.isrc or "").strip().upper()
            v_tags = sorted(extract_version_markers(title, album, f_path.stem))
            collabs = sorted(extract_collab_artists(artist, title, f_path.stem))
            canon_key, display_key = build_base_song_key(artist, title, f_path.stem)

            try:
                rel_p = str(f_path.resolve().relative_to(root))
            except ValueError:
                rel_p = f_path.name

            item = AnalyzedTrackItem(
                file_path=str(f_path.resolve()),
                rel_path=rel_p,
                title=title,
                artist=artist,
                album_artist=album_artist,
                album=album,
                year=year,
                genre=tags.genre or "",
                isrc=isrc,
                duration_sec=tags.duration_sec,
                bitrate_kbps=tags.bitrate_kbps,
                file_size=f_size,
                ext=f_path.suffix.lstrip(".").upper(),
                sha256=sha_hex,
                version_tags=v_tags,
                collab_artists=collabs,
                cover_quality=tags.cover_quality,
                has_lyrics=tags.has_lyrics,
                distinct_version_note=notes_map.get(str(f_path.resolve()), ""),
            )
            items.append((item, canon_key, display_key))
        except Exception:
            continue

    # Union-Find para agrupar itens conectados por SHA-256, ISRC ou mesma obra (canon_key)
    n = len(items)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_sha: dict[str, int] = {}
    by_isrc: dict[str, int] = {}
    by_canon: dict[str, int] = {}

    for idx, (it, canon_key, _) in enumerate(items):
        if it.sha256:
            if it.sha256 in by_sha:
                union(idx, by_sha[it.sha256])
            else:
                by_sha[it.sha256] = idx

        if it.isrc and len(it.isrc) >= 10:
            if it.isrc in by_isrc:
                union(idx, by_isrc[it.isrc])
            else:
                by_isrc[it.isrc] = idx

        title_part = canon_key.split("::", 1)[-1]
        if title_part and len(title_part) >= 3:
            if canon_key in by_canon:
                union(idx, by_canon[canon_key])
            else:
                by_canon[canon_key] = idx

    clusters: dict[int, list[tuple[AnalyzedTrackItem, str]]] = {}
    for idx, (it, _, display_key) in enumerate(items):
        clusters.setdefault(find(idx), []).append((it, display_key))

    groups_out: list[dict[str, Any]] = []
    counts = {"exact_duplicate": 0, "possible_duplicate": 0, "different_version": 0, "total_groups": 0}
    file_flags: dict[str, dict[str, Any]] = {}

    for root_idx, members in clusters.items():
        if len(members) < 2:
            continue

        group_items = [m[0] for m in members]
        song_key = members[0][1]

        # Ordena por melhor qualidade técnica para recomendação visual
        group_items.sort(
            key=lambda x: (
                ext_priority.get("." + x.ext.lower(), 9),
                -x.bitrate_kbps,
                -x.file_size,
                len(x.file_path),
            )
        )

        shas_non_empty = {it.sha256 for it in group_items if it.sha256}
        is_exact_binary = len(shas_non_empty) == 1 and all(bool(it.sha256) for it in group_items)
        isrcs = {it.isrc for it in group_items if it.isrc and len(it.isrc) >= 10}
        version_sets = {tuple(it.version_tags) for it in group_items}
        collab_sets = {tuple(it.collab_artists) for it in group_items}
        durs = [it.duration_sec for it in group_items if it.duration_sec > 0]
        dur_diff = (max(durs) - min(durs)) if len(durs) >= 2 else 0
        years = sorted({int(it.year) for it in group_items if it.year.isdigit()})
        albums_non_generic = {
            it.album.strip().lower()
            for it in group_items
            if it.album and it.album.strip().lower() not in ("singles", "unknown", "")
        }
        all_marked_distinct = all(bool(it.distinct_version_note) for it in group_items)

        nuances: list[str] = []
        if is_exact_binary:
            nuances.append("Arquivo binário 100% idêntico (mesmo SHA-256)")
        if len(version_sets) > 1:
            labels_v = sorted({v.replace("_", " ").title() for s in version_sets for v in s} or {"Estúdio"})
            if any(not s for s in version_sets):
                labels_v.append("Estúdio")
            nuances.append("Versões diferentes (" + " vs ".join(dict.fromkeys(labels_v)) + ")")
        if len(collab_sets) > 1:
            nuances.append("Parceria / participação diferente")
        if len(isrcs) > 1:
            nuances.append("Códigos ISRC distintos (regravações/fonogramas diferentes)")
        elif len(isrcs) == 1 and len(group_items) > 1 and all(it.isrc in isrcs for it in group_items):
            nuances.append(f"Mesmo fonograma ISRC ({next(iter(isrcs))})")
        if dur_diff > 15:
            nuances.append(f"Duração diferente (variação de {dur_diff}s)")
        if len(years) >= 2 and (max(years) - min(years)) >= 2 and len(albums_non_generic) > 1:
            nuances.append(f"Lançamentos em épocas diferentes ({min(years)} vs {max(years)})")
        bitrates = {it.bitrate_kbps for it in group_items if it.bitrate_kbps > 0}
        if len(bitrates) > 1:
            nuances.append("Qualidade/bitrate diferente (" + " vs ".join(f"{b} kbps" for b in sorted(bitrates, reverse=True)) + ")")
        if all_marked_distinct:
            nuances.append("Confirmada pelo usuário como versões distintas")

        # Classificação inteligente (prioriza detectar nuances de regravação/parceria antes de marcar como duplicata)
        if is_exact_binary:
            classification: Literal["exact_duplicate", "possible_duplicate", "different_version"] = "exact_duplicate"
            label = "Duplicata Exata"
        elif (
            all_marked_distinct
            or len(version_sets) > 1
            or len(collab_sets) > 1
            or len(isrcs) > 1
            or dur_diff > 15
            or (len(years) >= 2 and (max(years) - min(years)) >= 2 and len(albums_non_generic) > 1)
        ):
            classification = "different_version"
            label = "Regravação / Outra Versão / Parceria"
        elif len(isrcs) == 1 and all(it.isrc for it in group_items) and dur_diff <= 5:
            classification = "exact_duplicate"
            label = "Duplicata Exata (Mesmo ISRC)"
        else:
            classification = "possible_duplicate"
            label = "Possível Duplicata"
            if not nuances:
                nuances.append("Mesmo artista e título base sem marcadores de versão diferente")

        gid = f"dup_{hashlib.sha1(song_key.encode('utf-8')).hexdigest()[:10]}_{root_idx}"
        counts[classification] += 1
        counts["total_groups"] += 1

        grp_dict = asdict(
            DuplicateVersionGroup(
                group_id=gid,
                classification=classification,
                label=label,
                song_key=song_key,
                nuances=nuances,
                recommended_keep=group_items[0].file_path,
                items=group_items,
            )
        )
        groups_out.append(grp_dict)

        for it in group_items:
            file_flags[it.file_path] = {
                "group_id": gid,
                "classification": classification,
                "label": label,
                "nuances": nuances,
                "count": len(group_items),
            }

    # Ordena: Duplicatas Exatas -> Possíveis Duplicatas -> Regravações/Versões
    order_cls = {"exact_duplicate": 0, "possible_duplicate": 1, "different_version": 2}
    groups_out.sort(key=lambda g: (order_cls.get(g["classification"], 9), g["song_key"].lower()))

    return {"groups": groups_out, "counts": counts, "file_flags": file_flags}


def scan_library_for_duplicates(
    library_root: str | Path,
    remove_duplicates: bool = False,
) -> tuple[list[DuplicateGroup], int]:
    """
    Detector de Duplicatas Acústicas / Metadados (Audio Deduplicator):
    Mantém compatibilidade retornando `(grupos, bytes_liberaveis)`, mas preserva
    sempre regravações, versões Ao Vivo/Acústico e parcerias (`different_version`)
    sem nunca removê-las como duplicata.
    """
    analysis = analyze_library_duplicates_and_versions(library_root)
    groups: list[DuplicateGroup] = []
    total_reclaimable = 0

    for g in analysis["groups"]:
        if g["classification"] == "different_version":
            continue
        items = g["items"]
        if len(items) < 2:
            continue
        keep_p = Path(items[0]["file_path"])
        dup_paths = [Path(it["file_path"]) for it in items[1:]]
        reclaim = sum(int(it["file_size"]) for it in items[1:])
        total_reclaimable += reclaim
        groups.append(
            DuplicateGroup(
                reason=g["label"],
                key=g["song_key"],
                keep_file=keep_p,
                duplicate_files=dup_paths,
                reclaimable_bytes=reclaim,
            )
        )
        if remove_duplicates:
            for d_p in dup_paths:
                try:
                    d_p.unlink()
                    lrc_sidecar = d_p.with_suffix(".lrc")
                    if lrc_sidecar.exists():
                        lrc_sidecar.unlink()
                except Exception:
                    pass

    return groups, total_reclaimable

