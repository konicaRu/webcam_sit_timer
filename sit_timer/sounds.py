"""Сигналы напоминания: синтезируются на лету, звуковых файлов в программе нет."""
from __future__ import annotations

import ctypes
import io
import math
import struct
import wave
from dataclasses import dataclass

RATE = 22050
DEFAULT_SOUND = "soft"
DEFAULT_VOLUME = 50


@dataclass(frozen=True)
class Sound:
    title: str
    length: float                               # секунды
    notes: tuple[tuple[float, float], ...]      # (начало, частота)
    decay: float                                # чем больше, тем короче звучит нота
    partials: tuple[tuple[float, float], ...] = ((1, 1.0), (2, 0.12))   # (множитель частоты, сила)
    attack: float = 0.04


SOUNDS: dict[str, Sound] = {
    "soft": Sound("Мягкий", 1.8, ((0.0, 523.25), (0.28, 659.25)), 3.2),
    "bell": Sound("Колокольчик", 2.2, ((0.0, 880.0),), 2.6, ((1, 1.0), (2.76, 0.3), (5.4, 0.08)), 0.01),
    "bowl": Sound("Чаша", 3.5, ((0.0, 220.0),), 1.1, ((1, 1.0), (2.7, 0.3), (5.1, 0.06)), 0.09),
    "harp": Sound("Арфа", 2.2, ((0.0, 523.25), (0.13, 659.25), (0.26, 783.99), (0.39, 1046.5)), 3.4,
                  attack=0.012),
    "marimba": Sound("Маримба", 1.2, ((0.0, 392.0), (0.2, 523.25)), 7.0, ((1, 1.0), (4, 0.15)), 0.006),
    "drops": Sound("Капли", 0.9, ((0.0, 1046.5), (0.17, 1318.5), (0.4, 1174.7)), 15.0, attack=0.008),
}

_samples: dict[str, list[float]] = {}
_playing = None     # буфер должен жить, пока Windows его проигрывает


def _render(name: str) -> list[float]:
    """Отсчёты звука с пиком 1.0."""
    if name not in _samples:
        s = SOUNDS[name]
        total = int(RATE * s.length)
        out = [0.0] * total
        for start, freq in s.notes:
            first = int(start * RATE)
            for i in range(first, total):
                t = (i - first) / RATE
                env = min(1.0, t / s.attack) * math.exp(-t * s.decay)
                out[i] += env * sum(a * math.sin(2 * math.pi * freq * k * t) for k, a in s.partials)
        fade = int(RATE * 0.2)      # плавный конец без щелчка
        for i in range(fade):
            out[total - 1 - i] *= i / fade
        peak = max(map(abs, out))
        _samples[name] = [v / peak for v in out]
    return _samples[name]


def wav_bytes(name: str, volume: int) -> bytes:
    """WAV в памяти. Громкость 0–100, по квадрату: так ползунок ощущается ровнее."""
    gain = 32767 * (max(0, min(100, volume)) / 100) ** 2
    samples = _render(name if name in SOUNDS else DEFAULT_SOUND)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{len(samples)}h", *(int(v * gain) for v in samples)))
    return buf.getvalue()


def play(name: str, volume: int) -> None:
    """Проиграть, не дожидаясь конца. Предыдущий звук обрывается."""
    global _playing
    data = wav_bytes(name, volume)
    buf = ctypes.create_string_buffer(data, len(data))
    play_sound = ctypes.windll.winmm.PlaySoundW
    play_sound.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    # SND_ASYNC | SND_NODEFAULT | SND_MEMORY
    ok = play_sound(ctypes.addressof(buf), None, 0x1 | 0x2 | 0x4)
    _playing = buf      # старый буфер освобождаем только теперь, когда его уже не играют
    if not ok:
        raise OSError("PlaySound не смог проиграть сигнал")
