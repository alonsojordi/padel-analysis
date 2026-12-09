"""Ball and racket hits from the match audio (T-40).

Hits are short, sharp sounds, so they stand out in the high-frequency energy of the audio. Between
points there are no hits for several seconds. The audio is read locally and never leaves the
computer; only the hit times are kept.
"""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import numpy.typing as npt

from padel.video.probe import require_tool

FloatArray = npt.NDArray[np.float64]

AUDIO_FILE = "audio.wav"
SAMPLE_RATE = 16_000
FRAME_S = 0.02
HIT_FACTOR = 5.0  # a hit is this many times louder (sharp-sound energy) than the usual background
MIN_HIT_GAP_S = 0.25  # one hit makes several close peaks
MAX_HIT_WIDTH_S = 99.0  # a racket hit is short; longer loud sounds are walls, bounces, noise
MIN_STRENGTH = 0.0  # weakest accepted hit, in multiples of the background (>= HIT_FACTOR)


def extract_audio(source: Path, out: Path) -> Path:
    """Mono 16 kHz WAV of the first audio track."""
    ffmpeg = require_tool("ffmpeg")
    tmp = out.with_suffix(".part.wav")
    cmd = [
        ffmpeg, "-y", "-loglevel", "error", "-i", str(source), "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(tmp),
    ]  # fmt: skip
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    if result.returncode != 0:
        raise OSError("No se pudo extraer el audio del vídeo")
    tmp.replace(out)
    return out


def read_wav(path: Path) -> tuple[FloatArray, int]:
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float64) / 32768.0, rate


def sharp_energy(samples: FloatArray, rate: int) -> FloatArray:
    """RMS of the second difference (emphasises sharp sounds) every FRAME_S seconds."""
    sharp = np.diff(samples, 2)
    hop = max(int(rate * FRAME_S), 1)
    n = len(sharp) // hop
    return np.sqrt((sharp[: n * hop].reshape(n, hop) ** 2).mean(axis=1))


def hit_times(samples: FloatArray, rate: int) -> FloatArray:
    """Times (s) of the hits found in the audio."""
    return hit_events(samples, rate)[0]


def hit_events(samples: FloatArray, rate: int) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Hit times, how long each stays above the threshold (s) and its strength (x background)."""
    empty = np.zeros(0)
    energy = sharp_energy(samples, rate)
    if len(energy) < 3:
        return empty, empty, empty
    floor = float(np.median(energy))
    if floor <= 0.0:
        return empty, empty, empty
    thr = HIT_FACTOR * floor
    peaks = np.flatnonzero(
        (energy[1:-1] > thr) & (energy[1:-1] >= energy[:-2]) & (energy[1:-1] > energy[2:])
    )
    kept: list[int] = []
    for k in (int(v) + 1 for v in peaks):
        if not kept or (k - kept[-1]) * FRAME_S >= MIN_HIT_GAP_S:
            kept.append(int(k))
    times, widths, strengths = [], [], []
    for k in kept:
        lo = hi = k
        while lo > 0 and energy[lo - 1] > thr:
            lo -= 1
        while hi < len(energy) - 1 and energy[hi + 1] > thr:
            hi += 1
        width = (hi - lo + 1) * FRAME_S
        strength = float(energy[k] / floor)
        if width <= MAX_HIT_WIDTH_S and strength >= MIN_STRENGTH:
            times.append(k * FRAME_S)
            widths.append(width)
            strengths.append(strength)
    return np.asarray(times), np.asarray(widths), np.asarray(strengths)


def load_hits(wav: Path) -> FloatArray:
    samples, rate = read_wav(wav)
    return hit_times(samples, rate)
