"""游戏音效：优先加载 `assets/audio/*.wav`（CC0 素材库），缺失时退回程序化合成。

素材来源见 `assets/audio/LICENSE.md`：
「The Essential Retro Video Game Sound Effects Collection [512 sounds]」，作者 Juhani Junkala，
授权 **CC0 1.0**（公有领域，可商用可修改），下载自 OpenGameArt。
保留程序化合成为**兜底**：素材文件被删或打包漏带时，游戏仍有声音，不会静音崩溃。

设计口径：
- 每个音效都短（0.04–0.5 秒），重叠播放不会糊成噪音；
- 用「波形 + 包络 + 频率滑移」三件套表达语义：
  射击=短促方波下滑，命中=噪声爆点，受伤=低频钝音，拾取=上扬三角波，
  升级=三音上行，反应=金属泛音，首领技能=低频轰鸣；
- `enabled` 关闭或音频设备缺失时全部静默，**绝不因为音频问题崩游戏**。
"""

from __future__ import annotations

import math
from pathlib import Path
import random

import pygame

from .paths import resource_path

SAMPLE_RATE = 22050
MIXER_READY = False

# 音效名 → (生成参数)
#   kind: square / noise / triangle / sine
#   start/end: 起始与结束频率（Hz），用来做滑音
#   seconds: 时长
#   volume: 0–1
_SFX_SPECS: dict[str, dict[str, object]] = {
    "shoot": {"kind": "square", "start": 620, "end": 380, "seconds": 0.07, "volume": 0.18},
    "shoot_heavy": {"kind": "square", "start": 340, "end": 180, "seconds": 0.12,
                    "volume": 0.22},
    "hit": {"kind": "noise", "start": 0, "end": 0, "seconds": 0.06, "volume": 0.16},
    "enemy_die": {"kind": "noise", "start": 0, "end": 0, "seconds": 0.18, "volume": 0.2},
    "player_hurt": {"kind": "sine", "start": 180, "end": 90, "seconds": 0.22, "volume": 0.3},
    "pickup": {"kind": "triangle", "start": 740, "end": 1180, "seconds": 0.09, "volume": 0.16},
    "level_up": {"kind": "triangle", "start": 620, "end": 1240, "seconds": 0.3, "volume": 0.24},
    "reaction": {"kind": "sine", "start": 980, "end": 1480, "seconds": 0.16, "volume": 0.2},
    "explosion": {"kind": "noise", "start": 0, "end": 0, "seconds": 0.34, "volume": 0.28},
    "boss_skill": {"kind": "sine", "start": 120, "end": 60, "seconds": 0.4, "volume": 0.3},
    "ui_move": {"kind": "square", "start": 880, "end": 880, "seconds": 0.035, "volume": 0.10},
    "ui_confirm": {"kind": "square", "start": 660, "end": 990, "seconds": 0.07, "volume": 0.14},
    "shop_buy": {"kind": "triangle", "start": 520, "end": 780, "seconds": 0.12, "volume": 0.18},
    "dodge": {"kind": "noise", "start": 0, "end": 0, "seconds": 0.11, "volume": 0.12},
}

_sounds: dict[str, pygame.mixer.Sound] = {}
_AUDIO_DIR = resource_path("assets", "audio")
_enabled = True
_volume = 0.7
_last_played: dict[str, int] = {}
_MIN_INTERVAL_MS = 45          # 同名音效的最小间隔，避免连发糊成噪音


def init() -> bool:
    """初始化混音器。失败（无声卡/无 SDL_mixer）返回 False，一切照常运行。"""
    global MIXER_READY
    if MIXER_READY:
        return True
    try:
        if pygame.mixer.get_init() is None:
            pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1, buffer=512)
        MIXER_READY = True
    except (pygame.error, OSError):
        MIXER_READY = False
    return MIXER_READY


def set_enabled(value: bool) -> None:
    global _enabled
    _enabled = bool(value)


def set_volume(value: float) -> None:
    global _volume
    _volume = max(0.0, min(1.0, value))


def is_enabled() -> bool:
    return _enabled and MIXER_READY


def _envelope(index: int, total: int, attack: float = 0.12) -> float:
    """快速起音 + 指数衰减，避免爆音与拖尾。"""
    attack_samples = max(1, int(total * attack))
    if index < attack_samples:
        return index / attack_samples
    decay = (index - attack_samples) / max(1, total - attack_samples)
    return max(0.0, (1.0 - decay) ** 2.2)


def _build(spec: dict[str, object]) -> pygame.mixer.Sound | None:
    seconds = float(spec["seconds"])
    total = max(8, int(SAMPLE_RATE * seconds))
    start = float(spec["start"])
    end = float(spec["end"])
    kind = str(spec["kind"])
    volume = float(spec["volume"])
    samples = bytearray(total * 2)
    rng = random.Random(hash((kind, start, end, seconds)) & 0xFFFF)
    phase = 0.0
    for index in range(total):
        progress = index / max(1, total - 1)
        frequency = start + (end - start) * progress
        env = _envelope(index, total)
        if kind == "noise":
            value = (rng.random() * 2.0 - 1.0)
        else:
            phase += frequency / SAMPLE_RATE
            if kind == "square":
                value = 1.0 if (phase % 1.0) < 0.5 else -1.0
            elif kind == "triangle":
                value = 4.0 * abs((phase % 1.0) - 0.5) - 1.0
            else:  # sine
                value = math.sin(phase * math.tau)
        sample = int(max(-32767, min(32767, value * env * volume * 32767)))
        samples[index * 2] = sample & 0xFF
        samples[index * 2 + 1] = (sample >> 8) & 0xFF
    try:
        return pygame.mixer.Sound(buffer=bytes(samples))
    except pygame.error:
        return None


def _load_file(name: str) -> pygame.mixer.Sound | None:
    """优先加载素材库文件（assets/audio/<name>.wav）。"""
    path = _AUDIO_DIR / f"{name}.wav"
    if not path.exists():
        return None
    try:
        return pygame.mixer.Sound(str(path))
    except (pygame.error, OSError):
        return None


def _get(name: str) -> pygame.mixer.Sound | None:
    if name in _sounds:
        return _sounds[name]
    sound = _load_file(name)
    if sound is None:
        spec = _SFX_SPECS.get(name)
        if spec is None:
            return None
        sound = _build(spec)
    if sound is not None:
        _sounds[name] = sound
    return sound


def play(name: str) -> None:
    """播放一个音效；任何异常都吞掉（音频永远不该影响玩法）。"""
    if not is_enabled():
        return
    now = pygame.time.get_ticks()
    last = _last_played.get(name, -9999)
    if now - last < _MIN_INTERVAL_MS:
        return
    sound = _get(name)
    if sound is None:
        return
    _last_played[name] = now
    try:
        sound.set_volume(_volume)
        sound.play()
    except pygame.error:
        pass


def available_sfx() -> tuple[str, ...]:
    return tuple(_SFX_SPECS)


def source_of(name: str) -> str:
    """该音效当前来源：file（素材库）/ synth（程序化兜底）/ missing。"""
    if (_AUDIO_DIR / f"{name}.wav").exists():
        return "file"
    return "synth" if name in _SFX_SPECS else "missing"


def file_backed_count() -> int:
    return sum(1 for name in _SFX_SPECS if (_AUDIO_DIR / f"{name}.wav").exists())
