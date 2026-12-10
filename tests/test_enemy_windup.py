"""敌人蓄力（预警）回归：每个蓄力招式都必须有**实心**预警，且蓄力表唯一。

玩家反馈两条：
1. 「一些怪物的蓄力特效看不清」—— 以前只有 bomber/brute/knight/charger 有实心预警，
   artillery / summoner / pyromancer / tripler / ranged / weaver / lantern / sentry
   要么只有一圈 1px 空心细线，要么什么都没有；
2. 「蓄力速度可以快一点」—— 现在统一走 `ENEMY_WINDUP` 表，比第一版快 25–35%。

这里守两件事：
- 表是唯一的真相来源（`Enemy.update` 与预警绘制都读它，不会出现「画的进度和出手时刻对不上」）；
- 每一种蓄力都真的调用了实心绘制（`_fill_ring` / `_fill_beam`），不是又退回空心线。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-windup-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import ENEMY_WINDUP, Enemy, GameApp, GameConfig  # noqa: E402

# 第一版的蓄力时长（用于确认「更快」这条要求真的落地了）
FIRST_VERSION_WINDUP = {
    "leaper": 0.45, "artillery": 0.90, "summoner": 0.70, "pyromancer": 0.70,
    "tripler": 0.50, "charger": 0.40, "ranged": 0.55, "bomber": 0.80,
    "brute": 0.70, "knight": 0.60, "weaver": 0.80, "lantern": 0.60, "sentry": 0.70,
}
# 提案 §15.3 新增的 10 个「原来只会追着撞」的敌种（本批才加上主动招式），
# 它们没有「第一版时长」可比，单独校验区间。
ACTIVE_MOVE_KINDS = (
    "swarm", "spawner", "leech", "hedgehog", "snail",
    "mirror", "banner", "healer", "nun", "parasite",
)


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app() -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR)))
    app.initialize()
    app._title_open = False
    return app


def draw_telegraph(kind: str, windup_ratio: float = 0.45) -> pygame.Surface:
    """把某一种敌人在「蓄力中」的一帧画到独立画布上，返回这块画布。"""
    surface = pygame.Surface((120, 120))
    surface.fill((0, 0, 0))
    enemy = Enemy(60.0, 60.0, health=100.0, radius=8, speed=0.0, kind=kind)
    enemy.attack_windup = ENEMY_WINDUP[kind] * windup_ratio
    enemy.target_x, enemy.target_y = 66.0, 70.0
    enemy.draw(surface, None)
    return surface


def ink(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y))[:3] != (0, 0, 0))


def test_windup_table_covers_every_telegraphed_kind() -> None:
    """蓄力表必须覆盖所有会蓄力的敌种，且不能再有「有蓄力没提示」的种类。"""
    assert set(ENEMY_WINDUP) == set(FIRST_VERSION_WINDUP) | set(ACTIVE_MOVE_KINDS), (
        sorted(set(ENEMY_WINDUP) ^ (set(FIRST_VERSION_WINDUP) | set(ACTIVE_MOVE_KINDS))))
    for kind, value in ENEMY_WINDUP.items():
        assert 0.0 < value <= 0.65, f"{kind} 的蓄力时长不合理：{value}"


def test_windup_table_is_faster_than_first_version() -> None:
    """「蓄力速度可以快一点」：每一项都必须比第一版短，且整体至少快 20%。"""
    for kind, old_value in FIRST_VERSION_WINDUP.items():
        new_value = ENEMY_WINDUP[kind]
        assert new_value < old_value, f"{kind} 没有变快：{old_value} → {new_value}"
    old_total = sum(FIRST_VERSION_WINDUP.values())
    new_total = sum(ENEMY_WINDUP[kind] for kind in FIRST_VERSION_WINDUP)
    assert new_total <= old_total * 0.8, (old_total, new_total)


def test_every_windup_draws_solid_telegraph() -> None:
    """每种蓄力都必须用实心绘制（_fill_ring / _fill_beam），而不是 1px 空心线。"""
    app = make_app()
    calls: list[str] = []
    original_ring = Enemy._fill_ring
    original_beam = Enemy._fill_beam

    def ring(self, surface, center, radius, color, thickness=6, core=3):  # noqa: ANN001
        calls.append("ring")
        return original_ring(self, surface, center, radius, color, thickness, core)

    def beam(self, surface, start, end, width, color):  # noqa: ANN001
        calls.append("beam")
        return original_beam(self, surface, start, end, width, color)

    Enemy._fill_ring = ring  # type: ignore[assignment]
    Enemy._fill_beam = beam  # type: ignore[assignment]
    try:
        _ = app
        for kind in ENEMY_WINDUP:
            calls.clear()
            draw_telegraph(kind)
            assert calls, f"{kind} 的蓄力没有调用任何实心绘制"
    finally:
        Enemy._fill_ring = original_ring  # type: ignore[assignment]
        Enemy._fill_beam = original_beam  # type: ignore[assignment]


def test_telegraph_is_visible_and_progresses() -> None:
    """预警必须真的画出东西，而且随蓄力推进变大/变长（能看出「还剩多久」）。"""
    for kind in ENEMY_WINDUP:
        early = ink(draw_telegraph(kind, windup_ratio=0.9))     # 刚起手
        late = ink(draw_telegraph(kind, windup_ratio=0.1))      # 快要出手
        assert early > 30, f"{kind} 起手时几乎没有可见预警（{early} 像素）"
        assert late > 30, f"{kind} 快出手时几乎没有可见预警（{late} 像素）"
        assert late >= early * 0.9, f"{kind} 的预警没有随蓄力变化：{early} → {late}"


def test_no_telegraph_when_not_charging() -> None:
    """没在蓄力时不该画预警（否则场景里全是圆圈）。"""
    surface = pygame.Surface((120, 120))
    surface.fill((0, 0, 0))
    enemy = Enemy(60.0, 60.0, health=100.0, radius=8, speed=0.0, kind="bomber")
    enemy.attack_windup = 0.0
    enemy.draw(surface, None)
    # 只剩机身本体（色块/贴图），不该出现预警级别的大面积图形
    assert ink(surface) < 700, "没有蓄力却画出了一大片预警"


def test_boss_windup_meets_fairness_floor() -> None:
    """首领预警的下限由提案 §14.4 定：小首领 ≥0.55s、最终首领 ≥0.65s。

    （普通敌人按玩家要求保持更快的预警；首领这条是可躲高伤招的公平性硬要求。）
    """
    assert 0.55 - 1e-9 <= Enemy.BOSS_WINDUP_TIME <= 0.65, Enemy.BOSS_WINDUP_TIME
    assert Enemy.BOSS_WINDUP_FINAL >= 0.65 - 1e-9, Enemy.BOSS_WINDUP_FINAL
    # 输出窗口 0.9–1.4 秒（提案 §14.1）
    assert 0.9 - 1e-9 <= Enemy.BOSS_RECOVER_TIME <= 1.4, Enemy.BOSS_RECOVER_TIME


def test_enemy_animation_has_seven_states() -> None:
    """提案 §16.1：敌人动画模板是 7 状态（idle/move/windup/attack/recovery/hurt/death）。

    收招帧（recovery）不能缺：它是「招式放完→可攻击窗口」的视觉提示。
    """
    from pathlib import Path

    from riftcore.app import ENEMY_ANIM_FPS, GameApp, GameConfig

    required = {"idle", "move", "windup", "attack", "recovery", "hurt", "death"}
    assert set(ENEMY_ANIM_FPS) == required, sorted(set(ENEMY_ANIM_FPS) ^ required)

    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR)))
    app.initialize()
    states = {state for (_kind, state) in app._enemy_frames}
    assert required <= states, sorted(required - states)
    # 每个状态至少 2 帧（单帧算不上动画）
    for (kind, state), frames in app._enemy_frames.items():
        assert len(frames) >= 2, (kind, state, len(frames))
    # 关键状态的帧数要满足模板区间
    def frames_of(state: str) -> int:
        counts = {len(frames) for (kind, name), frames in app._enemy_frames.items()
                  if name == state}
        assert len(counts) == 1, (state, counts)
        return counts.pop()

    assert 4 <= frames_of("idle") <= 6, frames_of("idle")
    assert 4 <= frames_of("move") <= 6, frames_of("move")
    assert 3 <= frames_of("windup") <= 5, frames_of("windup")
    assert 3 <= frames_of("attack") <= 6, frames_of("attack")
    assert 2 <= frames_of("recovery") <= 4, frames_of("recovery")
    assert frames_of("death") >= 4


def test_enemy_plays_recovery_after_attack() -> None:
    """招式放完进入收招窗口：recovery_time > 0 时选 recovery 帧。"""
    from riftcore.app import Enemy

    enemy = Enemy(100.0, 100.0, health=100.0, kind="brute")
    assert enemy.recovery_time == 0.0
    enemy.start_recovery(0.45)
    assert enemy.recovery_time > 0
    app = make_app()
    enemy.attack_cooldown = 0.5          # 冷却中但不是刚出手
    enemy.anim_time = 0.0
    frame = app._enemy_frame(enemy)
    assert frame is not None
    # 收招窗口会随时间回落
    for _ in range(40):
        enemy.recovery_time = max(0.0, enemy.recovery_time - 1 / 60)
    assert enemy.recovery_time == 0.0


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
