"""The one sound the system makes itself: to test the speakers, and for the bell of the terminal."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path


def test_tone(path: Path) -> Path:
    """A short two-note chime, written once to the runtime folder."""
    if not path.exists():
        rate = 44100
        frames = bytearray()
        for n, freq in enumerate((660.0, 880.0)):
            for i in range(int(rate * 0.22)):
                env = min(1.0, i / 600) * max(0.0, 1 - i / (rate * 0.22))
                v = int(9000 * env * math.sin(2 * math.pi * freq * i / rate))
                frames += struct.pack("<hh", v if n == 0 else v // 2, v // 2 if n == 0 else v)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(frames))
    return path
