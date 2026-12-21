#!/usr/bin/env python3
"""
Генератор стартовых робо-звуков (.mp3) для DFPlayer Mini (чип MH2024K-24SS).
Создаёт папку sounds/01/ с готовыми файлами 001.mp3..004.mp3,
которую можно напрямую скопировать в корень microSD-карты.

Использование:
    python3 tools/build_sounds.py
"""

import subprocess
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "sounds" / "01"
SR = 44100


def synth_chirp(
    dur_s: float,
    f_start: float,
    f_end: float,
    curve: float = 1.0,
    vib_hz: float = 0.0,
    vib_depth: float = 0.0,
    h2: float = 0.22,
    h3: float = 0.06,
    attack_s: float = 0.012,
    release_s: float = 0.035,
    amp: float = 1.0,
) -> np.ndarray:
    """Мягкий выразительный робо-чирп с плавным глайдом частоты и тёплыми гармониками."""
    n = int(SR * dur_s)
    t = np.linspace(0.0, dur_s, n, endpoint=False)
    u = np.linspace(0.0, 1.0, n, endpoint=False) ** curve

    # Экспоненциальная интерполяция высоты звучит музыкальнее линейной
    freq = f_start * ((f_end / f_start) ** u)
    if vib_hz > 0 and vib_depth > 0:
        freq = freq * (1.0 + vib_depth * np.sin(2.0 * np.pi * vib_hz * t))

    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    sig = np.sin(phase) + h2 * np.sin(2.0 * phase) + h3 * np.sin(3.0 * phase)
    sig /= 1.0 + h2 + h3

    # Гладкая огибающая (косинусный attack/release -> 0 щелчков)
    env = np.ones(n, dtype=np.float64)
    na = max(1, min(int(SR * attack_s), n // 2))
    nr = max(1, min(int(SR * release_s), n // 2))
    env[:na] = 0.5 * (1.0 - np.cos(np.pi * np.linspace(0, 1, na)))
    env[-nr:] = 0.5 * (1.0 + np.cos(np.pi * np.linspace(0, 1, nr)))

    return sig * env * amp


def silence(dur_s: float) -> np.ndarray:
    return np.zeros(int(SR * dur_s), dtype=np.float64)


def finalize_and_save_mp3(segments: list[np.ndarray], out_mp3: Path) -> None:
    # 60 мс тишины в начале и 80 мс в конце — чтобы MH2024K-24SS не «съедал» атаку звука
    audio = np.concatenate([silence(0.06), *segments, silence(0.08)])
    # Мягкий low-pass фильтр убирает резкие верхние обертоны — звук становится тёплым и уютным
    sos = butter(3, 1800 / (SR / 2), btype="low", output="sos")
    audio = sosfiltfilt(sos, audio)
    peak = np.max(np.abs(audio))
    if peak > 0:
        audio = audio / peak * 0.78  # комфортная громкость без перегруза и резкости

    wav_path = out_mp3.with_suffix(".wav")
    pcm16 = np.int16(np.clip(audio, -1.0, 1.0) * 32767)
    wavfile.write(wav_path, SR, pcm16)

    # Конвертируем в моно MP3 44.1 кГц 128 кбит/с CBR (самый надёжный формат для DFPlayer)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(wav_path),
            "-ac",
            "1",
            "-ar",
            "44100",
            "-b:a",
            "128k",
            "-write_xing",
            "0",
            str(out_mp3),
        ],
        check=True,
    )
    wav_path.unlink()
    dur_ms = int(len(audio) / SR * 1000)
    print(f"OK {out_mp3.name}: {dur_ms} ms, {out_mp3.stat().st_size} bytes")


def build() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 001.mp3 — Приветствие / проснулся / кофе (тёплый мягкий «буп-боп-вии!», ~390–780 Гц)
    s1 = [
        synth_chirp(0.115, 392, 523, curve=0.8, h2=0.14, h3=0.02, attack_s=0.016, release_s=0.04, amp=0.88),
        silence(0.045),
        synth_chirp(0.105, 523, 466, curve=1.0, h2=0.12, h3=0.01, attack_s=0.016, release_s=0.04, amp=0.82),
        silence(0.045),
        synth_chirp(0.24, 554, 784, curve=0.75, vib_hz=14, vib_depth=0.015, h2=0.14, h3=0.02, attack_s=0.018, release_s=0.07),
    ]
    finalize_and_save_mp3(s1, OUT_DIR / "001.mp3")

    # 002.mp3 — Радость / улыбка / смех / сердечко (мягкая весёлая трель, ~520–980 Гц)
    s2 = [
        synth_chirp(0.09, 523, 587, curve=0.9, h2=0.14, h3=0.02, attack_s=0.015, release_s=0.035, amp=0.85),
        silence(0.025),
        synth_chirp(0.09, 659, 698, curve=0.9, h2=0.14, h3=0.02, attack_s=0.015, release_s=0.035, amp=0.90),
        silence(0.025),
        synth_chirp(0.10, 784, 830, curve=0.85, h2=0.15, h3=0.02, attack_s=0.015, release_s=0.04, amp=0.94),
        silence(0.03),
        synth_chirp(0.25, 784, 988, curve=0.68, vib_hz=16, vib_depth=0.018, h2=0.12, h3=0.01, attack_s=0.018, release_s=0.08),
    ]
    finalize_and_save_mp3(s2, OUT_DIR / "002.mp3")

    # 003.mp3 — Удивление / чёртик (игривое вопросительное «оу-уии?!», ~350–880 Гц)
    s3 = [
        synth_chirp(0.10, 440, 349, curve=1.2, h2=0.16, h3=0.03, attack_s=0.016, release_s=0.04, amp=0.86),
        silence(0.035),
        synth_chirp(0.27, 370, 880, curve=0.72, vib_hz=13, vib_depth=0.016, h2=0.15, h3=0.02, attack_s=0.018, release_s=0.065),
    ]
    finalize_and_save_mp3(s3, OUT_DIR / "003.mp3")

    # 004.mp3 — Сон / грусть (бархатный нисходящий вздох «ууу-ммм…», ~250–490 Гц)
    s4 = [
        synth_chirp(0.19, 494, 415, curve=1.1, h2=0.08, h3=0.0, attack_s=0.028, release_s=0.06, amp=0.82),
        silence(0.05),
        synth_chirp(0.44, 392, 247, curve=1.35, vib_hz=5, vib_depth=0.010, h2=0.06, h3=0.0, attack_s=0.032, release_s=0.15, amp=0.80),
    ]
    finalize_and_save_mp3(s4, OUT_DIR / "004.mp3")


if __name__ == "__main__":
    build()
