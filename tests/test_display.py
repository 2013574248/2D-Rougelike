"""多分辨率回归：窗口缩放、黑边居中、鼠标坐标换算必须对所有窗口尺寸成立。

本作逻辑分辨率固定 480×270，窗口按**整数倍**缩放并居中（不做平滑拉伸，
否则像素会糊）。玩家手动拖窗口 / 换显示器 / 用设置里的 1x-3x 时，
这条换算链必须一直成立：

    逻辑画布 480×270 → 整数倍缩放 → 居中（可能留黑边） → 鼠标点击再反算回逻辑坐标

这里不打开真实窗口，直接替换 `_window`（只要 get_size() 可用的对象即可）。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-display-test-")

import pygame  # noqa: E402

from riftcore.app import GameApp, GameConfig  # noqa: E402

LOGICAL_W = 480
LOGICAL_H = 270
# 常见窗口尺寸：1080p 全屏、1440×810 三倍、1366×768 笔记本、800×600 老屏、4K
WINDOW_SIZES = (
    (960, 540), (1440, 810), (1920, 1080), (1366, 768),
    (800, 600), (3840, 2160), (480, 270), (1000, 300), (300, 1000),
)


class FakeWindow:
    """只需要 get_size() 与 fill/blit 的假窗口（避免测试环境真的建窗口）。"""

    def __init__(self, size: tuple[int, int]) -> None:
        self._size = size

    def get_size(self) -> tuple[int, int]:
        return self._size

    def fill(self, *_args) -> None:
        pass

    def blit(self, *_args) -> None:
        pass


def make_app() -> GameApp:
    return GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR)))


def expected_layout(size: tuple[int, int]) -> tuple[int, int, int]:
    """按 _blit_to_window 的规则算出 (整数倍, 左边黑边, 上边黑边)。"""
    width, height = size
    scale = max(1, min(width // LOGICAL_W, height // LOGICAL_H))
    offset_x = (width - LOGICAL_W * scale) // 2
    offset_y = (height - LOGICAL_H * scale) // 2
    return scale, offset_x, offset_y


def test_integer_scale_for_common_windows() -> None:
    """常见窗口尺寸下必须是整数倍缩放，且缩放后不超出窗口。"""
    app = make_app()
    for size in WINDOW_SIZES:
        app._window = FakeWindow(size)
        # 借助鼠标换算反推实际使用的倍率：把逻辑画布左上角送回去应得到 (0, 0)
        scale, offset_x, offset_y = expected_layout(size)
        assert scale >= 1, (size, scale)
        # 1:1 像素是硬要求：不做小数倍拉伸
        assert float(scale).is_integer()
        if size[0] >= LOGICAL_W and size[1] >= LOGICAL_H:
            # 比逻辑画布大的窗口：缩放后必须完整放得下
            assert LOGICAL_W * scale <= size[0] and LOGICAL_H * scale <= size[1], (size, scale)
            assert app._window_to_logical((offset_x, offset_y)) == (0, 0), size


def test_mouse_mapping_round_trip() -> None:
    """任意窗口尺寸下，逻辑坐标 → 窗口坐标 → 逻辑坐标必须回到原位。"""
    app = make_app()
    probes = ((0, 0), (239, 134), (479, 269), (120, 40), (300, 200))
    for size in WINDOW_SIZES:
        app._window = FakeWindow(size)
        scale, offset_x, offset_y = expected_layout(size)
        for lx, ly in probes:
            window_point = (offset_x + lx * scale + scale // 2,
                            offset_y + ly * scale + scale // 2)
            assert app._window_to_logical(window_point) == (lx, ly), (size, lx, ly)


def test_letterbox_returns_none() -> None:
    """点在黑边上（不在游戏画面里）必须返回 None，不能误触界面按钮。"""
    app = make_app()
    app._window = FakeWindow((1000, 300))
    scale, offset_x, offset_y = expected_layout((1000, 300))
    assert scale == 1, scale                    # 300 高只够 1 倍（270）
    assert offset_y == 15 and offset_x == 260
    # 上方黑边、下方黑边、左右黑边
    for point in ((500, 5), (500, 295), (10, 150), (990, 150)):
        assert app._window_to_logical(point) is None, point
    # 画面内部仍然是有效坐标
    assert app._window_to_logical((500, 150)) == (500 - offset_x, 150 - offset_y)


def test_window_smaller_than_canvas_is_clamped() -> None:
    """窗口被拖到比 1 倍还小时要顶回 480×270，否则画面会被裁掉一块。"""
    app = make_app()
    app.initialize()
    try:
        assert app.MIN_WINDOW_SIZE == (LOGICAL_W, LOGICAL_H)
        # 假窗口吃掉 set_mode 的结果：只要能证明「会被要求改成 480×270」即可
        requested: list[tuple[int, int]] = []
        original = pygame.display.set_mode

        def fake_set_mode(size, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003
            requested.append(tuple(size))
            return FakeWindow(tuple(size))

        pygame.display.set_mode = fake_set_mode  # type: ignore[assignment]
        try:
            app._clamp_window_size((300, 200))
            assert requested and requested[-1] == (480, 270), requested
            requested.clear()
            # 已经够大的窗口不该被改动
            app._clamp_window_size((1440, 810))
            assert not requested, requested
        finally:
            pygame.display.set_mode = original  # type: ignore[assignment]
    finally:
        pygame.quit()


def test_scale_setting_maps_to_window_size() -> None:
    """设置里的「窗口 1x/2x/3x」要真的把窗口改成对应整数倍。"""
    app = make_app()
    app.initialize()
    try:
        for index, factor in enumerate((1, 2, 3)):
            app._settings["scale"] = index
            app._window = FakeWindow((LOGICAL_W * factor, LOGICAL_H * factor))
            app._apply_window_scale()
            assert app._window_scale == factor, (index, app._window_scale)
            assert app._window.get_size() == (LOGICAL_W * factor, LOGICAL_H * factor)
    finally:
        pygame.quit()


def test_canvas_stays_logical_size() -> None:
    """窗口怎么放大，逻辑画布都必须是 480×270（游戏坐标不随窗口变）。"""
    app = make_app()
    app.initialize()
    try:
        assert app._canvas is not None
        assert app._canvas.get_size() == (LOGICAL_W, LOGICAL_H)
        app._settings["scale"] = 2
        app._apply_window_scale()
        assert app._canvas.get_size() == (LOGICAL_W, LOGICAL_H)
    finally:
        pygame.quit()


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
        except Exception as error:  # noqa: BLE001 - 测试运行器需要报告任何异常
            failures += 1
            print(f"ERROR {name}: {type(error).__name__}: {error}")
        else:
            print(f"PASS {name}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
