"""美术覆盖回归测试：缺图 / 空白图 / 撞图 / 悬空弹体引用。

玩家反馈「四相晶核还没有贴图」暴露的真问题是：文件齐全但九件材料画得几乎一样，
16px 下等于没画。所以这里既查「有没有」，也查「像不像同一张」。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_art_coverage.py
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_SPEC = importlib.util.spec_from_file_location(
    "check_art_coverage", ROOT / "tools" / "check_art_coverage.py")
assert _SPEC is not None and _SPEC.loader is not None
coverage = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(coverage)


def test_no_missing_or_blank_art() -> None:
    """所有会出现在屏幕上的图标都要有图、且不是全透明。"""
    problems = [line for line in coverage.run()
                if line.startswith(("缺文件", "缺少", "接近空白", "缺高清"))]
    assert not problems, "美术资产缺失：\n  " + "\n  ".join(problems[:12])


def test_no_duplicate_art() -> None:
    """同类图标不能撞脸（相似度 ≥ 0.90 在 16px 下就是同一张图）。"""
    problems = [line for line in coverage.run() if line.startswith("撞脸")]
    assert not problems, "图标撞脸：\n  " + "\n  ".join(problems[:12])


def test_every_weapon_bullet_exists() -> None:
    """武器引用的弹体必须在弹体库里，否则战斗中看不到弹体。"""
    problems = [line for line in coverage.run() if "未定义的弹体" in line]
    assert not problems, "悬空弹体引用：\n  " + "\n  ".join(problems[:8])


def test_material_icons_are_distinct() -> None:
    """九件材料图标必须两两不同（四相晶核曾经和同族其他两件几乎一样）。"""
    import pygame

    import riftcore.special_art as special_art

    signatures = {material: coverage.pixel_signature(special_art.material_icon(material))
                  for material in special_art.MATERIAL_FAMILY}
    keys = list(signatures)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            value = coverage.similarity(signatures[keys[i]], signatures[keys[j]])
            assert value < coverage.SIMILARITY_LIMIT, (
                f"{keys[i]} 与 {keys[j]} 太像（{value:.2f}）")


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
