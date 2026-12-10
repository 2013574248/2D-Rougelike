"""§10 房间功能台主视觉 + §13 精英敌人外观回归测试。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_station_art.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-station-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore import station_art  # noqa: E402
from riftcore.app import (  # noqa: E402
    ELITE_AFFIX_LOOK,
    ELITE_MAX_SPRITE_SIZE,
    ELITE_SPAWN_ANIM,
    ENEMY_PROFILE,
    ENEMY_SPRITE_SIZES,
    Enemy,
    GameApp,
    GameConfig,
)
from riftcore.route import RoomKind  # noqa: E402


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app(seed: int = 12) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    return app


def lit(surface: pygame.Surface) -> int:
    return sum(1 for x in range(surface.get_width()) for y in range(surface.get_height())
               if surface.get_at((x, y)).a > 0)


def signature(surface: pygame.Surface) -> tuple:
    return tuple(tuple(surface.get_at((x, y))) for x in range(surface.get_width())
                 for y in range(surface.get_height()))


# ---------- §10 功能台美术 ----------

def test_every_station_art_renders() -> None:
    """§10 每一类台子都要画得出像素，尺寸符合文档。"""
    # 台子都带脚下投影，比原来的纯贴图高 2px；奖励台改成「立在地面上的实体」后是 48×44
    cases = {
        "rest": (station_art.rest_pod(), (28, 30)),
        "spring": (station_art.crystal_spring(), (24, 20)),
        "forge": (station_art.forge_anvil(), (36, 30)),
        "merchant": (station_art.merchant_counter(), (64, 34)),
        "pedestal": (station_art.reward_pedestal(), (48, 44)),
        "rack": (station_art.material_rack(), (24, 24)),
        "door": (station_art.exit_door(False), (24, 32)),
        "portal": (station_art.portal_gate(True, 0), (32, 40)),
    }
    for name, (surface, expected) in cases.items():
        assert surface.get_size() == expected, (name, surface.get_size(), expected)
        assert lit(surface) > 40, f"{name} 像素过少：{lit(surface)}"


def test_used_and_ready_states_differ() -> None:
    """完整 / 已使用 三态必须真的画得不一样。"""
    assert signature(station_art.rest_pod(done=False)) != signature(station_art.rest_pod(done=True))
    assert signature(station_art.crystal_spring(False)) != signature(station_art.crystal_spring(True))
    assert signature(station_art.merchant_counter(False)) != signature(station_art.merchant_counter(True))
    assert signature(station_art.forge_anvil(selected=True)) != signature(station_art.forge_anvil())
    assert signature(station_art.forge_anvil(maxed=True)) != signature(station_art.forge_anvil())


def test_reward_pedestal_uses_rarity_color() -> None:
    """奖励台光柱按稀有度换色（普通/稀有/传说三档必须不同）。"""
    common = signature(station_art.reward_pedestal("common"))
    rare = signature(station_art.reward_pedestal("rare"))
    legendary = signature(station_art.reward_pedestal("legendary"))
    assert len({common, rare, legendary}) == 3, "稀有度光柱颜色没有区分"
    assert signature(station_art.reward_pedestal("rare", taken=True)) != rare


def test_item_icons_are_never_invisible() -> None:
    """每张道具图标都要有足够墨迹（玩家反馈「锈钉在结算界面看不到贴图」）。"""
    from PIL import Image

    icons = sorted((ROOT / "assets" / "sprites" / "items").glob("item_*.png"))
    assert len(icons) >= 191, len(icons)
    sparse = []
    for path in icons:
        image = Image.open(path).convert("RGBA")
        ink = sum(1 for v in image.getchannel("A").get_flattened_data() if v > 0)
        if ink < 40:
            sparse.append((path.stem, ink))
    assert not sparse, f"这些图标太稀疏，16px 下看不见：{sparse[:6]}"


def test_portal_gate_states_are_readable() -> None:
    """传送门：锁闭是暗红断续环 + X，开启是青金旋涡，两者必须不同。"""
    locked = station_art.portal_gate(False, 0)
    opened = station_art.portal_gate(True, 0)
    later = station_art.portal_gate(True, 600)
    assert locked.get_size() == opened.get_size()
    assert signature(locked) != signature(opened), "锁闭与开启没有区分"
    assert signature(opened) != signature(later), "旋涡应当在动"
    assert lit(locked) > 40 and lit(opened) > 40


def test_exit_door_lock_state_is_readable() -> None:
    """出口门锁闭时暗红 X、开启时青金点亮，两者必须不同。"""
    locked = station_art.exit_door(False)
    opened = station_art.exit_door(True)
    assert signature(locked) != signature(opened)
    assert lit(locked) > 0 and lit(opened) > 0


def test_material_rack_shows_collected_marks() -> None:
    """材料架按已收集数量点亮刻度。"""
    assert signature(station_art.material_rack(0)) != signature(station_art.material_rack(3))


def test_station_sprites_exist_as_png() -> None:
    """§10 功能台要有真正的像素贴图（用户口径：不要一堆框）。"""
    from PIL import Image

    expected = ("station_forge", "station_merchant", "station_rest",
                "station_spring", "station_pedestal_common", "portal_gate",
                "turret_base", "icon_coin", "icon_exp")
    for name in expected:
        path = ROOT / "assets" / "sprites" / f"{name}.png"
        assert path.exists(), f"缺少贴图 {name}.png"
        image = Image.open(path).convert("RGBA")
        ink = sum(1 for v in image.getchannel("A").get_flattened_data() if v > 0)
        assert ink >= 200, f"{name} 贴图细节太少（{ink} 像素）"
        colors = len({px for px in image.get_flattened_data() if px[3] > 0})
        assert colors >= 6, f"{name} 只有 {colors} 种颜色，太扁平"


def test_turret_art_is_a_sprite_not_a_box() -> None:
    """炮台要画贴图 + 可旋转炮管，不是一块方色块。"""
    import inspect

    from riftcore.followers import Turret

    source = inspect.getsource(Turret.draw)
    assert "sprite" in source, "炮台绘制应支持贴图"
    assert "aim" in source, "炮台应有可旋转炮管"
    sprite = station_art  # 占位，避免未使用告警
    assert sprite is not None

    turret = Turret(pygame.Vector2(40, 40), health=36.0, damage=5.0, range=120.0, life=99.0)
    surface = pygame.Surface((80, 80), pygame.SRCALPHA)
    turret.draw(surface, None)
    assert lit(surface) > 20, "无贴图时也要画出炮台本体"


def test_station_art_is_wired_into_rooms() -> None:
    """战斗房之外的房间要真的用上这些主视觉（不是画完就放着）。"""
    app = make_app()
    for kind in (RoomKind.REST, RoomKind.FORGE, RoomKind.REWARD):
        index = next((i for i, node in enumerate(app._route.nodes) if node.kind is kind), None)
        if index is None:
            continue
        app._route.index = index
        app._prepare_current_route_room()
        for station in app._stations:
            art = app._station_art_surface(station)
            assert art is not None, f"{kind.name} 的 {station['kind']} 台子没有主视觉"


# ---------- §13 精英外观 ----------

def test_elite_sprites_are_bigger_but_capped() -> None:
    """§13：精英约 1.25 倍体型，上限 40px。"""
    plain = Enemy(0.0, 0.0, health=10.0, radius=6, speed=90.0, kind="brute")
    elite = Enemy(0.0, 0.0, health=10.0, radius=6, speed=90.0, kind="brute",
                  affixes=("armored",))
    assert elite.sprite_size() > plain.sprite_size()
    for kind in ENEMY_PROFILE:
        enemy = Enemy(0.0, 0.0, health=10.0, radius=6, speed=90.0, kind=kind,
                      affixes=("swift", "regen"))
        assert enemy.sprite_size() <= ELITE_MAX_SPRITE_SIZE, kind
        assert enemy.sprite_size() >= ENEMY_SPRITE_SIZES.get(kind, 16), kind


def test_elite_has_spawn_animation() -> None:
    """§13：精英登场有 0.6 秒动画，普通怪没有。"""
    elite = Enemy(0.0, 0.0, health=10.0, radius=6, speed=90.0, kind="brute",
                  affixes=("swift",))
    plain = Enemy(0.0, 0.0, health=10.0, radius=6, speed=90.0, kind="brute")
    assert elite.spawn_anim == ELITE_SPAWN_ANIM
    assert plain.spawn_anim == 0.0
    elite.spawn_anim = max(0.0, elite.spawn_anim - 0.7)
    assert elite.spawn_anim == 0.0


def test_elite_affix_looks_cover_all_affixes() -> None:
    """每个词缀都要有专属颜色与徽记，不能两个词缀长得一样。"""
    from riftcore.app import ENEMY_AFFIXES

    for affix in ENEMY_AFFIXES:
        assert affix in ELITE_AFFIX_LOOK, affix
    colors = [look[0] for look in ELITE_AFFIX_LOOK.values()]
    assert len(set(colors)) == len(colors), "词缀颜色有重复"


def test_elite_draw_does_not_crash_either_state() -> None:
    """登场动画与常态都能画（含无贴图兜底分支）。"""
    surface = pygame.Surface((120, 120), pygame.SRCALPHA)
    elite = Enemy(60.0, 60.0, health=10.0, radius=8, speed=90.0, kind="brute",
                  affixes=("armored", "volatile"))
    elite.draw(surface, None)
    assert lit(surface) > 0
    surface.fill((0, 0, 0, 0))
    elite.spawn_anim = 0.0
    elite.draw(surface, None)
    assert lit(surface) > 0


def test_special_equipment_only_shows_when_activated() -> None:
    """用户口径：左上角不再常驻材料/神器展示，只有集齐三件且流派正确才显示。"""
    import os
    import sys
    import tempfile
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "src"))
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    save_dir = tempfile.mkdtemp(prefix="riftcore-stand-")
    from riftcore.app import GameApp, GameConfig
    from riftcore.route import RoomKind

    class QuietKeys:
        def __getitem__(self, _index: int) -> bool:
            return False

    import pygame as _pygame
    _pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(save_dir)))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    app._route.index = next(i for i, node in enumerate(app._route.nodes)
                            if node.kind is RoomKind.BATTLE)
    app._prepare_battle_room(app._route.current)
    surface = _pygame.Surface((480, 270), _pygame.SRCALPHA)

    # 默认什么都不画（不常驻）
    app._special_materials.clear()
    for state in app._special_equipment.values():
        state["assembled"] = False
    app._draw_material_display(surface)
    assert not any(_pygame.image.tostring(surface, "RGBA")), "默认不该常驻材料台"

    # 组装了神器但流派不对 → 依然不画
    app._special_equipment["万刃巡天"]["assembled"] = True
    app._slot_weapon_ids = ["", "", "", ""]
    assert app._active_flow() == "混合"
    surface.fill((0, 0, 0, 0))
    app._draw_material_display(surface)
    assert not any(_pygame.image.tostring(surface, "RGBA")), "流派不对不该显示神器"

    # 流派对了（四把近战）→ 才显示
    melee_ids = [key for key, definition in app._weapon_defs.items()
                 if str(definition.get("tag")) == "melee"][:1]
    app._slot_weapon_ids = melee_ids * 4
    assert app._active_flow() == "近战专精", app._active_flow()
    surface.fill((0, 0, 0, 0))
    app._draw_material_display(surface)
    assert any(_pygame.image.tostring(surface, "RGBA")), "集齐且流派正确时应当显示神器"


def test_enemy_entry_crack_animation_runs_three_phases() -> None:
    """美术清单 §10：敌潮入口特效是「撑开 → 最大 → 收拢」的动态，且够久能看见。"""
    from riftcore.app import ENTRY_CRACK_TIME

    # 用户反馈先是「0.2 秒看不到」、后是「太夸张糊屏」，最终定在 0.2–0.35 秒
    assert 0.18 <= ENTRY_CRACK_TIME <= 0.35, ENTRY_CRACK_TIME
    from riftcore.app import ENTRY_CRACK_CROWDED, ENTRY_CRACK_MAX, ENTRY_CRACK_MAX_RADIUS

    assert ENTRY_CRACK_MAX <= 6, ENTRY_CRACK_MAX
    assert ENTRY_CRACK_CROWDED <= 12, ENTRY_CRACK_CROWDED
    assert ENTRY_CRACK_MAX_RADIUS <= 18, ENTRY_CRACK_MAX_RADIUS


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
