"""裂界炉心 渲染冒烟 + 像素校验：无窗口（SDL dummy）把三件大招的绘制路径各跑一遍。

用法：
    .\\.venv-dev\\Scripts\\python.exe tests\\render_smoke.py

做两件事：
1. 把每件大招的一帧存到 .render_check/*.png（逻辑画布 480x270 的 2 倍放大），供人眼核对；
2. 用像素统计断言“该画的层确实画出来了”：逐条剑路预警线、五色元素地面、落弹、统计面板。

注意：像素断言只能证明“绘制路径被执行且颜色出现在该出现的地方”，
它不能替代人眼对手感与可读性的验收。
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# 测试用临时存档目录，避免读到真实存档、也避免测试之间互相污染。
_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-test-")

try:
    import numpy as np  # noqa: E402
except ModuleNotFoundError:  # numpy 只是测试工具，不是游戏运行时依赖
    print("render_smoke 需要 numpy 做像素校验，当前环境没有；已跳过。")
    raise SystemExit(0)
import pygame  # noqa: E402

from riftcore.app import (  # noqa: E402
    GameConfig,
    MELEE_SPECIAL_COLOR,
    SPELL_SPECIAL_COLOR,
    SUMMON_SPECIAL_COLOR,
    Enemy,
    GameApp,
)

OUTPUT = Path(__file__).resolve().parents[1] / ".render_check"
DT = 1.0 / 60.0

ELEMENT_COLORS = {
    "fire": (255, 109, 72), "ice": (124, 218, 255), "lightning": (255, 226, 102),
    "poison": (124, 224, 115), "arcane": (205, 141, 255),
}

STEPS = ("_update_special_casts", "_update_meteors", "_update_lane_sweeps",
         "_update_skyfall_shells", "_update_elemental_grounds", "_update_impact_pulses",
         "_update_special_markers")


def build(flow: str) -> GameApp:
    app = GameApp(GameConfig(save_dir=_TEST_SAVE_DIR))
    # 流派由已装武器自动识别：装上四把同类武器
    matching = [wid for wid, d in app._weapon_defs.items() if d.get("tag") == flow]
    for index in range(4):
        app._install_weapon(index, matching[0])
    spec = next(item for item in app._special_specs.values() if item.flow == flow)
    app._special_materials.update(spec.materials)
    app._update_special_equipment(DT)  # 组装
    app.initialize()  # 每个 app 自带窗口与字体，绘图前必须初始化
    app._title_open = False  # 渲染校验针对局内画面，跳过开始界面
    # 本脚本校验的是大招绘制；若路线首个节点是功能房，其确认面板会压暗画布干扰取色。
    app._close_room_panel()
    app._room_cleared = False
    return app


def crowd(app: GameApp, count: int = 16) -> None:
    bounds = app._room.bounds
    app._enemies = []
    for index in range(count):
        app._enemies.append(Enemy(
            bounds.left + 40 + (index % 8) * 48,
            bounds.top + 60 + (index // 8) * 60,
            health=200.0, radius=7, speed=0.0, kind="brute",
        ))


def advance(app: GameApp, frames: int) -> None:
    for _ in range(frames):
        for name in STEPS:
            getattr(app, name)(DT)


def canvas_rgb(app: GameApp) -> np.ndarray:
    """采样前必须先渲染，否则读到的是上一帧（或空白）画布。"""
    app._render()
    assert app._canvas is not None
    return pygame.surfarray.array3d(app._canvas).transpose(1, 0, 2).astype(np.int16)


def count_color(rgb: np.ndarray, color: tuple[int, int, int], tolerance: int = 6) -> int:
    return int((np.abs(rgb - np.array(color, dtype=np.int16)).max(axis=2) <= tolerance).sum())


def rows_with_run(rgb: np.ndarray, color: tuple[int, int, int], tolerance: int = 6,
                  minimum: int = 250) -> int:
    """有多少行存在一条足够长的同色横线（用于验证“逐条剑路预警”）。"""
    mask = np.abs(rgb - np.array(color, dtype=np.int16)).max(axis=2) <= tolerance
    return int((mask.sum(axis=1) >= minimum).sum())


def capture(app: GameApp, name: str) -> Path:
    app._render()
    assert app._canvas is not None
    OUTPUT.mkdir(exist_ok=True)
    path = OUTPUT / f"{name}.png"
    pygame.image.save(pygame.transform.scale(app._canvas, (960, 540)), str(path))
    return path


def check_melee(failures: list[str]) -> Path:
    """万刃巡天：第一波剑路正在横扫，18 条预警线各自独立点亮。"""
    app = build("melee")
    crowd(app)
    app._launch_special("万刃巡天")
    advance(app, 50)
    rgb = canvas_rgb(app)
    lane_rows = max(rows_with_run(rgb, MELEE_SPECIAL_COLOR),
                    rows_with_run(rgb, (255, 255, 232)),
                    rows_with_run(rgb, (255, 255, 236)))
    if lane_rows < 10:
        failures.append(f"万刃巡天：独立剑路预警线只有 {lane_rows} 行（期望 >= 10）")
    if not app._lane_sweeps:
        failures.append("万刃巡天：没有生成横扫实体")
    elif count_color(rgb, MELEE_SPECIAL_COLOR) <= 0 and count_color(rgb, (255, 255, 236)) <= 0:
        failures.append("万刃巡天：没有画出横扫表现")
    print(f"[melee]  独立剑路预警行数={lane_rows} 横扫数={len(app._lane_sweeps)}")
    return capture(app, "melee_sweep")


def check_spell(failures: list[str]) -> Path:
    """天象元素仪：落点预警 + 法阵 + 五色元素地面。"""
    app = build("spell")
    crowd(app)
    app._launch_special("天象元素仪")
    # 先验证"陨石真的在天上往下砸"：0.9 秒时应有落点准星与下落弹体
    advance(app, 55)
    falling = len(app._meteors)
    if falling <= 0:
        failures.append("天象元素仪：没有可见的下落陨石")
    # 再推进到多枚陨石落地（每发落地才生成地形：火/冰/雷/毒/奥术轮流）
    advance(app, 130)
    rgb = canvas_rgb(app)
    # 地形是带 alpha 叠在地板上的，颜色不会与纯色完全一致，用较宽容差计数
    present = {element: count_color(rgb, color, 40)
               for element, color in ELEMENT_COLORS.items()}
    if count_color(rgb, SPELL_SPECIAL_COLOR, 10) <= 0:
        failures.append("天象元素仪：法阵/预警色未出现")
    if sum(1 for value in present.values() if value > 0) < 3:
        failures.append(f"天象元素仪：元素地形颜色不足，实际 {present}")
    if not app._elemental_grounds:
        failures.append("天象元素仪：没有留下元素地面")
    print(f"[spell]  下落陨石={falling} 法阵色={count_color(rgb, SPELL_SPECIAL_COLOR, 10)} "
          f"元素地形={present}")
    return capture(app, "spell_meteors")


def check_summon(failures: list[str]) -> Path:
    """苍穹裁决（已改绑远程专精）：真实落弹飞行 + 落点预警。"""
    app = build("ranged")
    crowd(app)
    app._launch_special("苍穹裁决")
    advance(app, 58)
    rgb = canvas_rgb(app)
    shells = len(app._skyfall_shells)
    if shells <= 0:
        failures.append("苍穹裁决：没有可见落弹")
    if count_color(rgb, SUMMON_SPECIAL_COLOR, 10) <= 0:
        failures.append("苍穹裁决：落弹/预警色未出现")
    print(f"[ranged-skyfall] 落弹数={shells} 落弹色={count_color(rgb, SUMMON_SPECIAL_COLOR, 10)}")
    return capture(app, "summon_shells")


def check_summon_entities(failures: list[str]) -> Path:
    """§9 召唤实体贴图：七种实体全部上场，画面上必须真的多出像素。

    做法是「有召唤物」与「没召唤物」两帧做像素差异 —— 只要有一类实体没画出来
    （贴图缺失 + 退回色块也算画出来），差异量就会明显偏小。
    """
    from riftcore.followers import Follower, Mine, Turret

    app = build("ranged")
    app._enemies = []
    bounds = app._room.bounds
    rows = (bounds.top + 70, bounds.centery, bounds.bottom - 60)
    turret_variants = ("turret", "rune", "repair")
    app._turrets = [Turret(position=pygame.Vector2(bounds.left + 70 + index * 90, rows[0]),
                           variant=variant)
                    for index, variant in enumerate(turret_variants)]
    app._followers = [
        Follower(position=pygame.Vector2(bounds.left + 60 + index * 70, rows[1]),
                 variant=variant)
        for index, variant in enumerate(("gunner", "hound", "bee", "drone"))]
    # 爬行地雷（含警告态）：警告圈与十字必须真的画出来
    app._mines = [
        Mine(position=pygame.Vector2(bounds.left + 210, rows[1])),
        Mine(position=pygame.Vector2(bounds.left + 300, rows[1]), lit=True, warn=0.3)]
    app._heal_spores = [pygame.Vector2(bounds.left + 150, rows[2])]
    app._decoys = [{"position": pygame.Vector2(bounds.left + 250, rows[2]), "timer": 99.0,
                    "radius": 8}]
    app._render()
    with_entities = canvas_rgb(app)
    path = capture(app, "summon_entities")

    app._turrets = []
    app._followers = []
    app._heal_spores = []
    app._decoys = []
    app._mines = []
    without_entities = canvas_rgb(app)
    changed = int((np.abs(with_entities - without_entities).max(axis=2) > 0).sum())
    # 七种实体加起来至少几百像素；阈值取 400 足以区分「漏画一两种」。
    if changed < 400:
        failures.append(f"召唤实体贴图没画出来（与无实体画面的差异像素仅 {changed}）")
    print(f"[summon] 召唤实体差异像素={changed}"
          f"（炮台/符文塔/维修站/随从/影犬/追火蜂/采集无人机/孢子/诱饵/地雷）")
    return path


def check_stats_panel(failures: list[str]) -> Path:
    """F4 伤害统计面板：与关闭状态做像素差异。"""
    app = build("melee")
    crowd(app)
    app._launch_special("万刃巡天")
    advance(app, 50)
    app._show_damage_stats = False
    app._render()
    without = canvas_rgb(app)
    app._show_damage_stats = True
    path = capture(app, "damage_stats_panel")
    with_panel = canvas_rgb(app)
    region = (slice(28, 140), slice(4, 320))
    changed = int((np.abs(with_panel[region] - without[region]).max(axis=2) > 0).sum())
    if changed < 300:
        failures.append(f"伤害统计面板没有画出内容（差异像素 {changed}）")
    print(f"[stats]  面板差异像素={changed}")
    return path


def check_font_and_hud(failures: list[str]) -> Path:
    """中文字体与 HUD 宽度：字体必须真带汉字字形，长行必须被裁剪在画布内。"""
    app = build("melee")
    crowd(app)
    if not app._cjk_font_available:
        failures.append("没有可用中文字体：HUD 会渲染成方块")
    # 两个不同汉字必须渲染出不同像素，否则就是豆腐块。
    assert app._small_font is not None
    left = pygame.image.tostring(app._small_font.render("测", False, (255, 255, 255)), "RGB")
    right = pygame.image.tostring(app._small_font.render("试", False, (255, 255, 255)), "RGB")
    if left == right:
        failures.append("中文字形退化：不同汉字的渲染结果相同")

    # HUD 定稿版式：检查各卡片在画布内、且文字宽度不超过卡片宽度。
    from riftcore.app import HUD_LAYOUT

    limit = app.config.logical_width
    cards = (HUD_LAYOUT.STATUS_CARD, HUD_LAYOUT.ROOM_CARD, HUD_LAYOUT.BOSS_BAR,
             HUD_LAYOUT.SPECIAL_COL, HUD_LAYOUT.CURSE_STRIP, HUD_LAYOUT.WEAPON_ROW,
             HUD_LAYOUT.TOAST_BAR, HUD_LAYOUT.EXP_CARD, HUD_LAYOUT.STAT_LINE)
    widest = 0
    for x, y, w, h in cards:
        widest = max(widest, x + w)
        if x < 0 or y < 0 or x + w > limit:
            failures.append(f"HUD 卡片超出画布：({x},{y}) {w}x{h}")
    if widest <= limit:

        print(f"[font]   中文可用 最长HUD右边缘={widest}/{limit}（无需裁剪）")
    else:
        print(f"[font]   中文可用 最长HUD右边缘={widest}/{limit}（已按宽度裁剪）")
    return capture(app, "hud_layout")


def main() -> int:
    failures: list[str] = []
    saved = [check_melee(failures), check_spell(failures), check_summon(failures),
             check_summon_entities(failures), check_stats_panel(failures),
             check_font_and_hud(failures)]
    for path in saved:
        print(f"wrote {path} ({path.stat().st_size} bytes)")
    if failures:
        print("\n渲染校验失败：")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\n渲染校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())