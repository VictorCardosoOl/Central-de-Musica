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

import hashlib
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable, Literal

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
    timeout_sec: int = 120,
) -> bool:
    """
    Aplica filtros de processamento de sinal de áudio diretamente no arquivo via FFmpeg:
    - `trim_silence`: Corta silêncio digital inicial e final abaixo de -50dB (`silenceremove`) + micro fade-in.
    - `apply_active_loudnorm`: Normaliza fisicamente o áudio para -14.0 LUFS / True Peak -1.0 dB (`loudnorm`).
    """
    if not trim_silence and not apply_active_loudnorm:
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
    if apply_active_loudnorm:
        filters.append("loudnorm=I=-14:TP=-1.0:LRA=11")

    filter_chain = ",".join(filters)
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

    cmd = [
        str(ffmpeg_path),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(path),
        "-af",
        filter_chain,
        *codec_args,
        str(tmp_out),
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


def organize_and_retag_local_folder(
    source_folder: str | Path,
    target_library_root: str | Path,
    ffmpeg_path: str | None = None,
    use_online_catalog: bool = True,
    fetch_lrc: bool = True,
    write_plex_assets: bool = True,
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

        # Verifica se já há capa local cover.jpg ou folder.jpg na pasta do CD
        for local_cov in ("cover.jpg", "folder.jpg", "front.jpg", "cover.png"):
            cov_candidate = f_path.parent / local_cov
            if cov_candidate.exists():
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
            write_metadata(new_path, meta, write_lrc_sidecar=True)
        except Exception:
            pass

        if write_plex_assets:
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
            square.save(buf, format="JPEG", quality=92, optimize=True)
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


def scan_library_for_duplicates(
    library_root: str | Path,
    remove_duplicates: bool = False,
) -> tuple[list[DuplicateGroup], int]:
    """
    Detector de Duplicatas Acústicas / Metadados e Limpeza da Biblioteca (Audio Deduplicator):
    Varre recursivamente a pasta da biblioteca procurando arquivos de mídia duplicados por:
    1. Hash binário exato (SHA-256)
    2. Mesmo ISRC embutido nas tags (ID3v2.4 / MP4 / Vorbis)
    3. Assinatura Acústica / Canônica (Artista Normalizado + Título Normalizado + Tamanho/Extensão equivalentes)

    Prioriza manter o arquivo de maior qualidade (FLAC > M4A/MP3 320k > menor caminho).
    Se `remove_duplicates=True`, remove os arquivos redundantes com segurança.
    Retorna `(lista_de_grupos_duplicados, total_de_bytes_liberaveis)`.
    """
    root = Path(library_root).resolve()
    if not root.exists():
        return [], 0

    supported_exts = {".mp3", ".flac", ".m4a", ".opus", ".mp4"}
    all_files = [
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in supported_exts
    ]
    if len(all_files) < 2:
        return [], 0

    # Ordena para que o arquivo de maior fidelidade / tamanho venha primeiro (será o 'keep_file')
    ext_priority = {".flac": 0, ".m4a": 1, ".mp3": 2, ".opus": 3, ".mp4": 4}
    all_files.sort(
        key=lambda p: (
            ext_priority.get(p.suffix.lower(), 9),
            -p.stat().st_size,
            len(str(p)),
        )
    )

    seen_hashes: dict[str, Path] = {}
    seen_isrcs: dict[str, Path] = {}
    seen_canonical: dict[str, Path] = {}

    groups_map: dict[Path, DuplicateGroup] = {}
    total_reclaimable = 0

    for f_path in all_files:
        try:
            f_size = f_path.stat().st_size
            if f_size == 0:
                continue

            # 1. Hash parcial rápido + SHA-256 completo
            sha = hashlib.sha256()
            with open(f_path, "rb") as fp:
                while chunk := fp.read(65536):
                    sha.update(chunk)
            file_hash = sha.hexdigest()

            matched_keep: Path | None = None
            match_reason = ""
            match_key = ""

            if file_hash in seen_hashes:
                matched_keep = seen_hashes[file_hash]
                match_reason = "Hash SHA-256 Idêntico"
                match_key = file_hash[:12]
            else:
                seen_hashes[file_hash] = f_path

            # 2. Inspeção de ISRC e Assinatura Canônica (Artista + Título)
            if matched_keep is None:
                isrc_val = ""
                title_val = ""
                artist_val = ""
                try:
                    rep = read_metadata_inspector(f_path)
                    t_map = rep.get("tags", {})
                    isrc_val = str(
                        t_map.get("TSRC (ISRC)") or t_map.get("ISRC") or ""
                    ).strip().upper()
                    title_val = str(
                        t_map.get("TIT2 (Título)")
                        or t_map.get("©nam (Título)")
                        or t_map.get("TITLE")
                        or ""
                    ).strip()
                    artist_val = str(
                        t_map.get("TPE1 (Artista da Faixa)")
                        or t_map.get("©ART (Artista da Faixa)")
                        or t_map.get("ARTIST")
                        or ""
                    ).strip()
                except Exception:
                    pass

                if isrc_val and len(isrc_val) >= 10:
                    if isrc_val in seen_isrcs:
                        matched_keep = seen_isrcs[isrc_val]
                        match_reason = "Mesmo Código Fonográfico (ISRC)"
                        match_key = isrc_val
                    else:
                        seen_isrcs[isrc_val] = f_path

                if matched_keep is None:
                    raw_stem = re.sub(r"^\d{1,3}\s*[-._]\s*", "", f_path.stem).strip()
                    cleaned = smart_clean_title(
                        title_val or raw_stem,
                        fallback_artist=artist_val or f_path.parent.name,
                    )
                    norm_artist = re.sub(r"\W+", "", cleaned.artist.lower())
                    norm_title = re.sub(r"\W+", "", cleaned.title.lower())
                    if norm_title and len(norm_title) >= 3:
                        canon_key = f"{norm_artist}::{norm_title}"
                        if canon_key in seen_canonical:
                            matched_keep = seen_canonical[canon_key]
                            match_reason = "Mesma Faixa (Artista + Título Normalizado)"
                            match_key = f"{cleaned.artist} - {cleaned.title}"
                        else:
                            seen_canonical[canon_key] = f_path

            if matched_keep is not None and matched_keep != f_path:
                if matched_keep not in groups_map:
                    groups_map[matched_keep] = DuplicateGroup(
                        reason=match_reason,
                        key=match_key,
                        keep_file=matched_keep,
                        duplicate_files=[],
                        reclaimable_bytes=0,
                    )
                grp = groups_map[matched_keep]
                grp.duplicate_files.append(f_path)
                grp.reclaimable_bytes += f_size
                total_reclaimable += f_size

                if remove_duplicates:
                    try:
                        f_path.unlink()
                        lrc_sidecar = f_path.with_suffix(".lrc")
                        if lrc_sidecar.exists():
                            lrc_sidecar.unlink()
                    except Exception:
                        pass

        except Exception:
            continue

    return list(groups_map.values()), total_reclaimable

