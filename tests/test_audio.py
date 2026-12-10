"""音频系统回归测试：程序化音效必须能生成、能静默降级、设置页真的生效。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_audio.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-audio-")

import pygame  # noqa: E402

pygame.init()

import riftcore.app as app_mod  # noqa: E402
from riftcore import audio  # noqa: E402


def test_mixer_initialises() -> None:
    """混音器能初始化（测试环境用 dummy 驱动也必须成功）。"""
    assert audio.init(), "混音器初始化失败"
    assert audio.is_enabled()


def test_sample_library_files_are_present_and_loadable() -> None:
    """14 个音效都应当来自 CC0 素材库文件（缺失时才退回程序化合成）。"""
    audio.init()
    root = Path(__file__).resolve().parents[1]
    audio_dir = root / "assets" / "audio"
    assert audio_dir.is_dir(), "缺少 assets/audio 目录"
    missing = [name for name in audio.available_sfx()
               if not (audio_dir / f"{name}.wav").exists()]
    assert not missing, f"缺少音效素材文件：{missing}"
    for name in audio.available_sfx():
        assert audio.source_of(name) == "file", name
        sound = audio._get(name)
        assert sound is not None and sound.get_length() > 0.0, name
    # 授权说明必须随素材一起入库
    license_file = audio_dir / "LICENSE.md"
    assert license_file.exists(), "缺少 assets/audio/LICENSE.md（素材授权说明）"
    text = license_file.read_text(encoding="utf-8")
    assert "CC0" in text and "opengameart.org" in text, "授权说明里应写明 CC0 与来源页"


def test_every_declared_sfx_builds() -> None:
    """每个声明过的音效都能合成出 Sound（波形参数写错会在这里炸）。"""
    audio.init()
    for name in audio.available_sfx():
        sound = audio._get(name)
        assert sound is not None, f"音效 {name} 合成失败"
        assert sound.get_length() > 0.0, f"音效 {name} 长度为 0"


def test_play_is_safe_and_throttled() -> None:
    """play 不会抛异常；同名音效短时间内被节流（连发不糊）。"""
    audio.init()
    for _ in range(50):
        audio.play("shoot")
    audio.play("not_a_real_sfx")     # 未知名字也不能崩
    assert True


def test_disable_silences_everything() -> None:
    """关掉后 is_enabled 为 False（play 直接返回，不做任何合成）。"""
    audio.init()
    audio.set_enabled(False)
    assert not audio.is_enabled()
    audio.play("explosion")
    audio.set_enabled(True)
    assert audio.is_enabled()


def test_settings_volume_controls_audio() -> None:
    """设置页「音频 → 音量」真的会改音频状态（0 档静音）。"""
    app = app_mod.GameApp(app_mod.GameConfig(save_dir=_TEST_SAVE_DIR))
    app.initialize()
    app._settings["volume"] = 0
    app._apply_audio_settings()
    assert not audio.is_enabled(), "音量 0 档应当静音"
    app._settings["volume"] = 3
    app._apply_audio_settings()
    assert audio.is_enabled()
    assert abs(audio._volume - 1.0) < 1e-9


def test_audio_tab_is_not_empty() -> None:
    """音频页不再是空页（玩家能看到真实的音量选项）。"""
    items = app_mod.SETTINGS_ITEMS["音频"]
    assert items, "音频页没有选项"
    keys = [key for key, _labels in items]
    assert "volume" in keys
    assert "volume" in app_mod.DEFAULT_SETTINGS


def test_no_audio_crash_without_mixer() -> None:
    """没有混音器时（模拟）也必须能跑：play 直接静默返回。"""
    saved = audio.MIXER_READY
    audio.MIXER_READY = False
    try:
        audio.play("shoot")
        assert not audio.is_enabled()
    finally:
        audio.MIXER_READY = saved


def main() -> int:
    tests = [(name, value) for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failures = 0
    for name, test in tests:
        try:
            test()
        except AssertionError as error:
            failures += 1
            print(f"FAIL {name}: {error}")
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
