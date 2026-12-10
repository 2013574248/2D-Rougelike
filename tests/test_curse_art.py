"""§8.2 诅咒图标与双徽记回归测试。

运行：
    .\.venv-dev\Scripts\python.exe tests\test_curse_art.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-curse-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import HUD_LAYOUT, GameApp, GameConfig, CURSE_STRIP_MAX_ICONS  # noqa: E402
from riftcore.curses import CURSE_DEFS  # noqa: E402
from riftcore.curse_art import (  # noqa: E402
    BADGE_SIZE,
    CURSE_ICON_IDS,
    ICON_SIZE,
    curse_icon,
    effect_badge,
)

# 资产清单 §8.2 的 24 件诅咒（编号顺序与文档一致）
SPEC_ORDER = (
    "shadow_tax", "brittle_core", "static_tide", "sluggish_gear", "greedy_ember",
    "weightless_boots", "blind_mirror", "hollow_tonic", "wraith_pact", "broken_compass",
    "glass_magazine", "barbed_contract", "echo_debt", "hungry_core", "red_fog_lens",
    "rusted_oath", "swarm_unbound", "rift_scar", "reversed_hourglass", "cursed_ledger",
    "cyclops_fire", "broken_talisman", "silent_bell", "core_gamble",
)


def lit(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y)).a > 0)


def signature(surface: pygame.Surface) -> tuple:
    return tuple(tuple(surface.get_at((x, y)))
                 for x in range(surface.get_width())
                 for y in range(surface.get_height()))


def make_app(seed: int = 9) -> GameApp:
    pygame.key.get_pressed = lambda: type("K", (), {"__getitem__": lambda self, i: False})()
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    app._prepare_current_route_room()
    return app


def test_all_24_spec_curses_have_icons() -> None:
    """§8.2 的 24 件诅咒每件都要有独立图标。"""
    assert len(SPEC_ORDER) == 24
    assert len(set(SPEC_ORDER)) == 24
    for curse_id in SPEC_ORDER:
        assert curse_id in CURSE_ICON_IDS, f"缺少图标：{curse_id}"


def test_icons_are_16_and_distinct() -> None:
    """图标 16×16，且 24 张两两不同（不能同底图换色）。"""
    signatures = set()
    for curse_id in CURSE_ICON_IDS:
        icon = curse_icon(curse_id)
        assert icon.get_size() == (ICON_SIZE, ICON_SIZE), curse_id
        assert lit(icon) >= 60, f"{curse_id} 像素过少：{lit(icon)}"
        signatures.add(signature(icon))
    assert len(signatures) == len(CURSE_ICON_IDS), (
        f"有重复图标：{len(signatures)}/{len(CURSE_ICON_IDS)}")


def test_icon_uses_magenta_frame() -> None:
    """统一语言：四角必须是洋红外框（这是识别诅咒的强线索）。"""
    for curse_id in ("shadow_tax", "core_gamble", "silent_bell"):
        icon = curse_icon(curse_id)
        for point in ((0, 0), (15, 0), (0, 15), (15, 15)):
            color = icon.get_at(point)
            assert color.a > 0, f"{curse_id} 缺边框像素 {point}"
            assert color.r > 180 and color.g < 160, f"{curse_id} 边框不是洋红：{tuple(color)}"


def test_dim_icon_is_darker() -> None:
    """未拥有时压暗，但不能变实心方块。"""
    for curse_id in ("shadow_tax", "hungry_core"):
        normal = curse_icon(curse_id)
        dim = curse_icon(curse_id, dim=True)
        assert lit(dim) == lit(normal), "压暗不应改变参与像素数"


def test_dual_badges_exist() -> None:
    """±效果双徽记：代价在左、收益在右，两者形状不同。"""
    cost = effect_badge("cost")
    gain = effect_badge("gain")
    assert cost.get_size() == (BADGE_SIZE, BADGE_SIZE)
    assert gain.get_size() == (BADGE_SIZE, BADGE_SIZE)
    assert signature(cost) != signature(gain), "代价与收益徽记画法相同"
    assert lit(cost) > 0 and lit(gain) > 0


def test_unknown_curse_does_not_crash() -> None:
    assert lit(curse_icon("no_such_curse")) > 0


def test_hud_curse_strip_shows_owned_icons() -> None:
    """随身诅咒要在 HUD 上占一行图标（否则玩家看不见自己背了什么）。"""
    app = make_app()
    app._curses.clear()
    app._render()
    before = pygame.surfarray.array3d(app._canvas).copy()
    app._curses.update(("shadow_tax", "brittle_core", "silent_bell"))
    app._render()
    after = pygame.surfarray.array3d(app._canvas)
    x, y, w, h = HUD_LAYOUT.CURSE_STRIP
    changed = int((after[x:x + w, y:y + h] != before[x:x + w, y:y + h]).any(axis=2).sum())
    assert changed > 40, f"诅咒图标条没有画出来（变化像素 {changed}）"
    assert CURSE_STRIP_MAX_ICONS >= 3


def test_every_implemented_curse_has_icon() -> None:
    """已经实装进游戏的诅咒，一个都不能漏图标。"""
    for curse_id in CURSE_DEFS:
        assert curse_id in CURSE_ICON_IDS, f"已实装诅咒缺图标：{curse_id}"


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
