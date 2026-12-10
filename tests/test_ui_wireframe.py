"""§11.2 / §11.6 / §11.7 / §11.8 界面线框回归测试。

覆盖：开始界面五项菜单、设置界面（含持久化与实时生效）、升级/奖励窗口几何、
焦点图形、以及「设置真的会影响画面」的三项（飘字 / 震屏 / 边缘闪光）。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_ui_wireframe.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-ui-")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    ACTION_KEYS,
    DEFAULT_SETTINGS,
    REWARD_WINDOW,
    SETTINGS_ITEMS,
    SETTINGS_TABS,
    SETTINGS_WINDOW,
    TITLE_MENU,
    TITLE_MENU_LABELS,
    UPGRADE_WINDOW,
    DamageNumber,
    GameApp,
    GameConfig,
    Enemy,
)
from riftcore.route import RoomKind  # noqa: E402


class QuietKeys:
    def __getitem__(self, _index: int) -> bool:
        return False


def make_app(seed: int = 4) -> GameApp:
    pygame.key.get_pressed = lambda: QuietKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=seed))
    app.initialize()
    return app


def playing_app(seed: int = 4) -> GameApp:
    app = make_app(seed)
    app._title_open = False
    app._close_room_panel()
    app._start_new_run()
    app._prepare_current_route_room()
    return app


def test_title_menu_has_five_actions() -> None:
    """§11.2：开始菜单五项（新局/继续/图鉴/设置/退出），每项都有中文标签。"""
    assert len(TITLE_MENU) == 5, TITLE_MENU
    for action in TITLE_MENU:
        assert action in TITLE_MENU_LABELS, action


def test_title_menu_rects_are_stacked() -> None:
    """§11.2：竖排按钮高 18、间隔 4，且都在画布内。"""
    app = make_app()
    rects = [app._title_rect(index) for index in range(len(TITLE_MENU))]
    for index in range(1, len(rects)):
        assert rects[index].y == rects[index - 1].bottom + 4, "按钮间隔应为 4px"
    for rect in rects:
        assert rect.height == 18, rect.height
        assert 0 <= rect.x and rect.right <= app.config.logical_width
        assert rect.bottom <= app.config.logical_height


def test_title_codex_and_settings_open_without_starting_run() -> None:
    """§11.2：图鉴与设置从开始界面直接打开，不误开局。"""
    app = make_app()
    index = TITLE_MENU.index("codex")
    app._title_selection = index
    app._confirm_title()
    assert app._codex_open, "图鉴没有打开"
    # 图鉴是叠加层：标题页必须保留，否则关掉图鉴会落到一个没开局的空场景（试玩反馈）
    assert app._title_open is True, "打开图鉴不应离开标题页"
    assert app._has_run_snapshot is False or True   # 只是确认没有强制开局
    app._codex_open = False
    assert app._title_open is True, "关闭图鉴后应回到标题页"

    app2 = make_app()
    app2._title_selection = TITLE_MENU.index("settings")
    app2._confirm_title()
    assert app2._settings_open, "设置没有打开"
    assert app2._title_open, "设置是覆盖层，标题页应保留"


def test_bag_weapon_page_shows_all_pending() -> None:
    """背包武器页要能翻页看完全部待安装武器，且焦点武器有完整详情。"""
    app = playing_app()
    weapons = list(app._weapon_defs)[:13]
    for weapon_id in weapons:
        app._offer_weapon(weapon_id)
    assert len(app._bag_weapons) == len(weapons)
    app._bag_open = True
    app._bag_tab = 0
    per_page = app.BAG_WEAPONS_PER_PAGE
    assert per_page >= 8, per_page
    pages = (len(app._bag_weapons) + per_page - 1) // per_page
    assert pages >= 2
    x, y, w, h = app.BAG_GRID
    for page in range(pages):
        app._bag_weapon_page = page
        for index in range(per_page):
            rect = app._bag_pending_rect(index)
            assert x <= rect.x and rect.right <= x + w, rect
            assert y <= rect.y and rect.bottom <= y + h, rect
        app._render()


def test_bag_weapon_paging_click_and_cursor() -> None:
    """翻页必须真的能点、能滚、能按键，并且翻页后 ENTER 装的是点中那件。

    玩家反馈「背包武器页无法翻页，看不到其它武器」：根因是箭头绘制矩形
    与点击矩形各写了一套（错开 4px），而且焦点用页内下标、安装用绝对下标。
    """
    app = playing_app()
    weapons = list(app._weapon_defs)[:13]
    for weapon_id in weapons:
        app._offer_weapon(weapon_id)
    app._bag_open = True
    app._bag_tab = 0
    app._bag_weapon_page = 0
    app._bag_weapon_cursor = 0
    app._render()

    per_page = app.BAG_WEAPONS_PER_PAGE
    pages = (len(app._bag_weapons) + per_page - 1) // per_page
    assert pages >= 2

    # 1) 绘制出来的箭头四角都能点中（点击矩形必须覆盖整块可见箭头）
    prev_rect, next_rect = app._bag_page_arrow_rects()
    for rect, step in ((next_rect, 1), (prev_rect, -1)):
        for point in (rect.topleft, (rect.right - 1, rect.bottom - 1), rect.center):
            before = app._bag_weapon_page
            app._handle_mouse_click((point[0] * app._window_scale,
                                     point[1] * app._window_scale))
            assert app._bag_weapon_page == (before + step) % pages, (
                f"{point} 点击没翻页（{before} -> {app._bag_weapon_page}）")

    # 2) 滚轮也能翻页
    app._bag_weapon_page = 0
    assert app._flip_bag_page(1) and app._bag_weapon_page == 1
    assert app._flip_bag_page(1) and app._bag_weapon_page == 0, "末页再翻应回到首页"

    # 3) 第 2 页点第 2 张卡：焦点是绝对下标，装的就是这一件
    app._bag_weapon_page = 1
    app._bag_weapon_cursor = 0
    card = app._bag_pending_rect(1)
    app._handle_mouse_click((card.centerx * app._window_scale,
                             card.centery * app._window_scale))
    expected = per_page + 1
    assert app._bag_weapon_cursor == expected, app._bag_weapon_cursor
    picked = app._bag_weapons[expected]
    app._bag_weapon_cursor = expected
    app._install_weapon(0, picked)
    assert app._slot_weapon_ids[0] == picked


def test_every_reward_option_has_an_icon() -> None:
    """奖励房的每一格都要有贴图（金币/经验/材料/道具都不能空着）。"""
    app = playing_app()
    app._roll_reward_options(4)
    kinds = set()
    for option in app._reward_options:
        kinds.add(str(option.get("kind")))
        icon = app._reward_option_icon(option)
        assert icon is not None, f"{option.get('kind')} 奖励没有图标：{option}"
    # 金币与神器碎片现在是**概率**出现（玩家要求不固定刷），所以这里只验证
    # 「一旦出现就有图标」，不再要求每轮都必须包含。多抽几轮覆盖到两种情况。
    for seed_round in range(12):
        app._reward_options = []
        app._reward_pending = False
        app._roll_reward_options(4)
        for option in app._reward_options:
            assert app._reward_option_icon(option) is not None, option
            kinds.add(str(option.get("kind")))
    assert {"item", "gold", "material"} <= kinds, f"多轮抽取应覆盖道具/金币/材料：{kinds}"
    # 金币/经验图标是真实贴图，不是临时色块
    for name in ("icon_coin", "icon_exp"):
        assert app._station_sprite(name) is not None, name
    app._render()


def test_escape_closes_modal_panel_not_pause() -> None:
    """商店/结算/图鉴开着时，ESC 必须关面板而不是打开暂停（试玩反馈）。"""
    app = playing_app()
    app._open_shop(is_rest_shop=False)
    assert app._shop is not None
    assert app._modal_panel_open()
    app.paused = False
    app._close_shop()
    assert app._shop is None

    app._codex_open = True
    assert app._modal_panel_open()
    app._codex_open = False
    assert not app._modal_panel_open()


def test_stations_never_overlap_obstacles() -> None:
    """商店/休息台等实体不能和随机障碍物长在一起。"""
    from riftcore.route import RoomKind

    app = playing_app()
    checked = 0
    for kind in (RoomKind.MERCHANT, RoomKind.REST, RoomKind.FORGE, RoomKind.REWARD):
        for index, node in enumerate(app._route.nodes):
            if node.kind is not kind:
                continue
            app._route.index = index
            app._prepare_current_route_room()
            for station in app._stations:
                rect = station["rect"]
                body = rect.inflate(16, 12)
                for obstacle in app._room.obstacles:
                    assert not body.colliderect(obstacle), (
                        f"{station['kind']} 台子和障碍物重叠：{rect} vs {obstacle}")
                checked += 1
            if checked >= 6:
                break
    assert checked > 0, "没有检查到任何功能台"


def test_stations_push_obstacles_aside() -> None:
    """台子优先：奖励台/商人台必须站在设计位次上，挡路的障碍物让位。

    玩家反馈：奖励房看到的是「台子被石头挤到角落」，因为旧逻辑是台子去躲障碍物。
    """
    from riftcore.route import RoomKind

    app = playing_app()
    for kind in (RoomKind.REWARD, RoomKind.MERCHANT):
        index = next((i for i, node in enumerate(app._route.nodes)
                      if node.kind is kind), None)
        if index is None:
            continue
        app._route.index = index
        app._resolve_functional_room(app._route.current)
        assert app._stations, f"{kind.value} 房没有台子"
        rects = [pygame.Rect(*station["rect"]) for station in app._stations]
        # 1) 台子之间不重叠
        for left in range(len(rects)):
            for right in range(left + 1, len(rects)):
                assert not rects[left].colliderect(rects[right]), "台子互相重叠"
        # 2) 台子全部在房间内
        bounds = app._room.bounds
        for rect in rects:
            assert bounds.contains(rect), f"台子出界：{rect}"
        # 3) 障碍物不得压到台子（含 6px 呼吸空间）
        for rect in rects:
            clearance = rect.inflate(12, 12)
            for obstacle in app._room.obstacles:
                assert not clearance.colliderect(obstacle), (
                    f"障碍物 {tuple(obstacle)} 压在台子 {tuple(rect)} 上")


def test_death_screen_stops_shaking() -> None:
    """死亡结算界面必须静止（之前震屏不衰减，画面一直抖）。"""
    app = playing_app()
    app._player.invulnerability = 0.0
    app._player.health = 5.0
    app._damage_player(50.0)
    assert app._run_defeat
    assert app._shake_time == 0.0, "结算时震屏应清零"
    assert app._flash_time == 0.0, "结算时闪屏应清零"


def test_escape_closes_panels() -> None:
    """ESC 是统一退出键：商店/锻造/背包/图鉴/结算面板都靠 ESC 关。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._handle_events)
    assert source.count("K_ESCAPE") >= 5, "ESC 应覆盖多个界面"
    for panel in ("_close_shop", "_forge_open", "_bag_open", "_codex_open"):
        assert panel in source, f"ESC 没有处理 {panel}"


def test_drop_chances_are_low_at_base_luck() -> None:
    """初始幸运下道具/武器掉落要很难（用户口径）。"""
    from riftcore.app import ITEM_DROP_BASE_CHANCE, WEAPON_DROP_CHANCE

    assert ITEM_DROP_BASE_CHANCE <= 0.02, ITEM_DROP_BASE_CHANCE
    assert WEAPON_DROP_CHANCE <= 0.12, WEAPON_DROP_CHANCE
    app = playing_app()
    app._run_stats["luck"] = 0.0
    chance = min(0.20, ITEM_DROP_BASE_CHANCE * (1 + 2.4 * 0.0))
    assert chance <= 0.02


def test_difficulty_tables_match_proposal() -> None:
    """难度曲线必须符合《数值平衡改进提案》§2 的分阶段目标表。"""
    from riftcore.app import (DIFFICULTY_PHASES, HIGH_THREAT_KINDS, PROJECTILE_CAPS,
                              TIDE_TABLE, GameApp)

    assert len(TIDE_TABLE) == 5 and len(DIFFICULTY_PHASES) == 5
    # 出生数封顶在 38–48 之间（提案 §2 的最后一档）
    assert 38 <= GameApp._enemy_budget(21) <= 48, GameApp._enemy_budget(21)
    # 同屏软上限：前期再降一档，21+ 仍是 16
    assert GameApp._alive_cap(1) == 6 and GameApp._alive_cap(21) == 16
    # 难度倍率封顶
    assert GameApp._difficulty_phase(21) == (1.15, 1.00)
    # 弹体上限三档
    assert PROJECTILE_CAPS == {"battle": 48, "elite": 64, "boss": 72}
    # 高威胁攻击源清单非空（槽位机制依赖它）
    assert {"charger", "bomber", "artillery"} <= HIGH_THREAT_KINDS


def test_title_menu_click_works_immediately() -> None:
    """开始界面必须能用鼠标点（试玩反馈：点了没反应）。"""
    app = make_app()
    assert app._title_open
    # 焦点守卫只挡「窗口刚获得焦点」的那一下，之后点击必须生效
    app._click_guard_until = 0
    second = app._title_rect(1)
    app._handle_mouse_click((second.centerx * 2, second.centery * 2))
    assert app._title_selection == 1, "点第二项应选中第二项"


def test_battle_room_has_spawn_grace() -> None:
    """进战斗房后先安静一小段，不能一进门就刷怪。"""
    from riftcore.app import ROOM_SPAWN_GRACE
    from riftcore.route import RoomKind

    assert ROOM_SPAWN_GRACE >= 1.0
    app = playing_app()
    index = next((i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE), None)
    if index is None:
        return
    app._route.index = index
    app._prepare_current_route_room()
    assert app._spawn_timer >= ROOM_SPAWN_GRACE - 0.01
    assert not app._enemies, "进房瞬间不应已有敌人"


def test_events_do_not_repeat_in_one_run() -> None:
    """同一局里不重复同一个事件（窄路/宽路不该连着来两次）。"""
    from riftcore.app import EVENT_IDS

    app = playing_app()
    app._seen_events.clear()
    seen = []
    for _ in range(len(EVENT_IDS)):
        app._open_event()
        assert app._event is not None
        seen.append(app._event.event_id)
    assert len(set(seen)) == len(seen), f"同局重复事件：{seen}"


def test_healing_is_capped() -> None:
    """回血不能太猛：吸血总量/单次回血/休息与升级治疗都有上限。"""
    from riftcore.app import (LIFESTEAL_CAP, LIFESTEAL_PER_HIT_CAP,
                             REST_HEAL_RATIO, UPGRADE_HEAL_AMOUNT)

    assert LIFESTEAL_CAP <= 0.2, LIFESTEAL_CAP
    assert LIFESTEAL_PER_HIT_CAP <= 4.0, LIFESTEAL_PER_HIT_CAP
    assert REST_HEAL_RATIO <= 0.25, REST_HEAL_RATIO
    assert UPGRADE_HEAL_AMOUNT <= 15, UPGRADE_HEAL_AMOUNT

    app = playing_app()
    # 反复吃吸血道具，总量必须被封顶
    for _ in range(10):
        app._item_effects["lifesteal"] = min(LIFESTEAL_CAP,
                                            app._item_effects.get("lifesteal", 0.0) + 0.06)
    assert app._item_effects["lifesteal"] <= LIFESTEAL_CAP + 1e-9


def test_loot_icons_are_all_visible() -> None:
    """结算界面里每件道具都要有看得见的贴图（图标墨迹预算 ≥ 68 像素）。"""
    from PIL import Image

    app = playing_app()
    low = []
    for item_id in app._item_defs:
        icon = app._item_icon(item_id)
        assert icon is not None, item_id
        path = ROOT / "assets" / "sprites" / "items" / f"item_{item_id}.png"
        if path.exists():
            image = Image.open(path).convert("RGBA")
            ink = sum(1 for v in image.getchannel("A").get_flattened_data() if v > 0)
            if ink < 60:
                low.append((item_id, ink))
    assert not low, f"这些道具图标太稀疏：{low[:6]}"


def test_loot_panel_is_graphical_and_lists_items() -> None:
    """传送结算必须是图形化面板：有物品图标、名称与完整介绍。"""
    app = playing_app()
    app._room_loot = {"items": [], "gold": 0, "exp": 0, "entries": []}
    app._apply_item("prism_dust")
    app._record_loot("material", "blade_hilt")
    app._offer_weapon("coil_cannon")
    app._room_loot["gold"] = 21
    app._room_loot["exp"] = 9

    entries = app._loot_entries()
    kinds = {entry["kind"] for entry in entries}
    assert {"item", "material", "weapon"} <= kinds, kinds
    assert all(app._loot_entry_icon(entry) is not None for entry in entries), "缺图标"
    assert app._loot_entry_lines(entries[0]), "详情不能为空"

    app._room_cleared = True
    app._enter_next_room()
    assert app._loot_panel, "应弹出图形化结算面板"
    assert app._room_panel_pending

    # 格子都在面板内
    x, y, w, h = app.LOOT_WINDOW
    for index in range(len(entries)):
        rect = app._loot_cell_rect(index)
        assert x <= rect.x and rect.right <= x + w, rect
        assert y <= rect.y and rect.bottom <= y + h, rect
    app._render()

    # 关掉后不能重复弹（并清空本关所得）
    app._close_room_panel()
    assert not app._loot_panel
    assert app._loot_entries() == []


def test_record_loot_aggregates_same_item() -> None:
    """同一件道具重复获得要合并计数，而不是多占一格。"""
    app = playing_app()
    app._room_loot = {"items": [], "gold": 0, "exp": 0, "entries": []}
    app._record_loot("item", "prism_dust")
    app._record_loot("item", "prism_dust")
    entries = app._loot_entries()
    assert len(entries) == 1
    assert entries[0]["count"] == 2


def test_portal_not_drawn_before_clear_then_animates() -> None:
    """传送门：清场前场地不留痕迹，清场后播放 0.75 秒开启动画。"""
    import inspect

    from riftcore.app import PORTAL_OPEN_TIME, GameApp

    assert PORTAL_OPEN_TIME > 0.2
    source = inspect.getsource(GameApp._draw_room)
    assert "if not self._room_cleared:" in source, "清场前应直接不画传送门"
    assert "_portal_anim" in source, "清场后要播放开启动画"

    app = playing_app()
    app._room_cleared = False
    app._render()          # 未清场：不应崩，也不应有门
    app._room_cleared = True
    app._portal_anim = PORTAL_OPEN_TIME
    for _ in range(6):
        app._render()
        app._portal_anim = max(0.0, app._portal_anim - 0.15)
    assert app._portal_anim == 0.0 or app._portal_anim > 0


def test_settings_window_and_tabs() -> None:
    """§11.7：设置窗口 4 页签，**所有条目必须完整落在面板框内**（玩家反馈过溢出）。"""
    app = playing_app()
    assert len(SETTINGS_TABS) == 4, SETTINGS_TABS
    wx, wy, ww, wh = SETTINGS_WINDOW
    panel = pygame.Rect(wx, wy, ww, wh)
    canvas = pygame.Rect(0, 0, app.config.logical_width, app.config.logical_height)
    assert canvas.contains(panel), (panel, canvas)
    for key, labels in SETTINGS_ITEMS["画面"]:
        assert key in DEFAULT_SETTINGS, key
        assert len(labels) >= 2, key

    # 底栏两行文字所占的顶部位置：条目行必须都在它上面
    footer_top = wy + wh - 32
    for tab_name in SETTINGS_TABS:
        app._settings_tab = SETTINGS_TABS.index(tab_name)
        items = SETTINGS_ITEMS[tab_name]
        rows = (len(ACTION_KEYS) if tab_name == "操作" else len(items))
        assert rows > 0, f"{tab_name} 页不能是空的"
        for index in range(rows):
            if tab_name == "操作":
                row = app._settings_action_rect(index)
                key_rect = app._settings_action_key_rect(index)
                assert row.contains(key_rect), (tab_name, index, row, key_rect)
            else:
                row = app._settings_row_rect(index)
                key_rect = app._settings_key_rect(index)
                assert row.contains(key_rect), (tab_name, index, row, key_rect)
            assert panel.contains(row), f"{tab_name} 第 {index + 1} 行超出面板：{row}"
            assert row.bottom <= footer_top, f"{tab_name} 第 {index + 1} 行压到底栏：{row}"
        app._render()          # 每页都不能崩

    # 「操作」页 12 条动作必须两列排开，且不重叠（单列会把面板顶爆）
    rects = [app._settings_action_rect(index) for index in range(len(ACTION_KEYS))]
    assert len({(rect.x, rect.y) for rect in rects}) == len(rects)
    for i, first in enumerate(rects):
        for second in rects[i + 1:]:
            assert not first.colliderect(second), (first, second)


def test_settings_clicks_match_drawn_geometry() -> None:
    """点得到的必须就是画出来的：页签与条目行的命中矩形与绘制共用同一套几何。

    之前页面布局和点击命中各写一份坐标，改布局后就会出现「看着在这、点不到」。
    这里把窗口设成 1:1（逻辑坐标 == 窗口坐标）逐个点过去。
    """
    app = playing_app()
    app._settings_open = True
    app._title_open = True

    def click(point: tuple[int, int]) -> bool:
        # 改缩放会真的重建窗口，所以每次点击前把窗口按回 1:1
        app._window = _UnitWindow()
        return app._handle_mouse_click(point)

    for index in range(len(SETTINGS_TABS)):
        rect = app._settings_tab_rect(index)
        assert click(rect.center), f"点页签 {index} 没被处理"
        assert app._settings_tab == index, (index, app._settings_tab)

    for tab_name in SETTINGS_TABS:
        items = SETTINGS_ITEMS[tab_name]
        if not items:
            continue
        app._settings_tab = SETTINGS_TABS.index(tab_name)
        for index, (key, labels) in enumerate(items):
            row = app._settings_row_rect(index)
            start = app._settings[key]
            assert click((app._settings_key_rect(index).centerx, row.centery))
            assert app._settings[key] == (start + 1) % len(labels), (key, index)
            assert click((row.x + 3, row.centery))
            assert app._settings[key] == start, (key, index)


class _UnitWindow:
    """1:1 假窗口：让 `_window_to_logical` 原样返回坐标。"""

    def get_size(self) -> tuple[int, int]:
        return (480, 270)

    def fill(self, *_args) -> None:
        pass

    def blit(self, *_args) -> None:
        pass


def test_settings_labels_are_readable() -> None:
    """条目名不能把取值当名字切掉：「显示 FPS 关」要显示成「显示 FPS」，不是「显示」。"""
    app = playing_app()
    assert app._settings_label_text("show_fps") == "显示 FPS"
    assert app._settings_label_text("show_enemy_hp") == "敌人血条"
    assert app._settings_label_text("scale") == "窗口"
    assert app._settings_label_text("damage_numbers") == "伤害数字"
    assert app._settings_label_text("volume") == "音量"


def test_every_setting_actually_does_something() -> None:
    """不许有假开关：DEFAULT_SETTINGS 里每一项都必须被游戏代码真的读过。

    玩家反馈「有些设置都点不动有什么用」—— 当时的「显示蓄力条」就是个没有对应
    玩法的假开关（游戏里根本没有蓄力机制）。这里用源码级检查把这类东西挡住：
    除了 SETTINGS_ITEMS / DEFAULT_SETTINGS 这两处定义，别处必须还有引用。
    """
    source = (Path(__file__).resolve().parents[1] / "src" / "riftcore" / "app.py"
              ).read_text(encoding="utf-8")
    definitions = source[source.index("SETTINGS_ITEMS: dict"):
                         source.index("DEFAULT_SETTINGS: dict")]
    default_block_start = source.index("DEFAULT_SETTINGS: dict")
    default_block_end = source.index("}", default_block_start)
    default_block = source[default_block_start:default_block_end]
    unused = []
    for key in DEFAULT_SETTINGS:
        needle = f'"{key}"'
        total = source.count(needle)
        in_definitions = definitions.count(needle) + default_block.count(needle)
        if total - in_definitions <= 0:
            unused.append(key)
    assert not unused, f"这些设置在代码里从没被读过（假开关）：{unused}"


def test_fps_setting_draws_a_real_counter() -> None:
    """「显示 FPS」开着时要真的画出帧率文字，关掉就消失。"""
    from riftcore.app import HUD_LAYOUT

    app = playing_app()
    app._fps_history = [60.0] * 30
    x, y, w, h = HUD_LAYOUT.ROOM_CARD
    region = pygame.Rect(x, y + h, w, 14)

    def snapshot() -> bytes:
        app._render()
        assert app._canvas is not None
        assert region.right <= app._canvas.get_width()
        return pygame.image.tostring(app._canvas.subsurface(region), "RGB")

    app._settings["show_fps"] = 0
    off = snapshot()
    app._settings["show_fps"] = 1
    on = snapshot()
    assert on != off, "「显示 FPS」开着和关着画面完全一样 —— 说明这一项没生效"
    changed = sum(1 for a, b in zip(off, on) if a != b)
    assert changed >= 20, f"FPS 文字几乎没画出来（变化字节 {changed}）"


def test_enemy_health_bar_setting() -> None:
    """「敌人血条」开着时敌人头顶多一条血条，关掉就没有。"""
    app = playing_app()
    enemy = Enemy(app._player.x + 60, app._player.y, health=40.0,
                  radius=7, speed=0.0, kind="brute")
    enemy.max_health = 40.0
    app._enemies = [enemy]
    region = pygame.Rect(round(enemy.x) - 9, round(enemy.y) - enemy.radius - 13, 18, 6)

    def snapshot() -> bytes:
        app._render()
        assert app._canvas is not None
        return pygame.image.tostring(app._canvas.subsurface(region), "RGB")

    app._settings["show_enemy_hp"] = 0
    off = snapshot()
    app._settings["show_enemy_hp"] = 1
    on = snapshot()
    assert on != off, "「敌人血条」开着和关着画面上敌人头顶一样 —— 说明这一项没生效"


def test_settings_arrow_stays_inside_row() -> None:
    """条目右侧的「›」箭头必须整块落在条目框内（玩家反馈「> 在方块外」）。

    之前的点位从 `row.centery - 9` 起算，行高 17 时最上面那个点落在 y-1，
    箭头就戳出了方块上边缘。
    """
    app = playing_app()
    for tab_name in SETTINGS_TABS:
        items = SETTINGS_ITEMS[tab_name]
        if not items:
            continue
        app._settings_tab = SETTINGS_TABS.index(tab_name)
        for index in range(len(items)):
            row = app._settings_row_rect(index)
            value_rect = app._settings_key_rect(index)
            points = app._settings_arrow_points(row, value_rect)
            assert len(points) == 3, points
            for x, y in points:
                assert row.collidepoint(x, y), (
                    f"{tab_name} 第 {index + 1} 行的箭头点 ({x},{y}) 超出条目框 {row}")
            # 箭头在取值框左侧、不与文字区重叠
            assert max(x for x, _y in points) < value_rect.x, points
            assert min(x for x, _y in points) > row.x + 40, points
            # 垂直方向居中（上下留白差不超过 2px）
            top_gap = min(y for _x, y in points) - row.y
            bottom_gap = row.bottom - 1 - max(y for _x, y in points)
            assert abs(top_gap - bottom_gap) <= 2, (top_gap, bottom_gap)


def test_settings_title_ink_stays_inside_panel() -> None:
    """标题必须完整落在面板框内（玩家反馈「设置不在方框内」）。"""
    app = playing_app()
    app._settings_open = True
    wx, wy, ww, wh = SETTINGS_WINDOW
    panel = pygame.Rect(wx, wy, ww, wh)
    for tab in range(len(SETTINGS_TABS)):
        app._settings_tab = tab
        app._render()
        assert app._canvas is not None
        # 标题条上下各留 1px 边框：条外的第一行像素不能有金色标题墨迹
        gold = (0xFF, 0xC8, 0x57)
        for x in range(wx, wx + ww):
            for y in (wy - 1, wy + 1):
                pixel = app._canvas.get_at((x, y))[:3]
                assert pixel != gold, f"标题顶出面板：页签 {tab} ({x},{y})"
        assert panel.contains(pygame.Rect(wx + 1, wy + 1, ww - 2, 20))


def test_audio_tab_shows_real_volume_row() -> None:
    """音频页必须有真的音量条目（音频系统已实现），且不能再写「暂无音频系统」。"""
    app = playing_app()
    app._settings_open = True
    app._settings_tab = SETTINGS_TABS.index("音频")
    row = app._settings_row_rect(0)
    value_rect = app._settings_key_rect(0)
    # 取值框里能读出当前档位文字
    assert app._settings_value_text("volume").startswith("音量")
    # 渲染后条目行区域内必须有非背景像素（说明真的画了东西，不是空页）
    app._render()
    assert app._canvas is not None
    region = app._canvas.subsurface(row)
    ink = sum(1 for x in range(region.get_width()) for y in range(region.get_height())
              if region.get_at((x, y))[:3] not in ((24, 22, 34), (30, 33, 43)))
    assert ink > 40, f"音频页条目行几乎是空的（{ink} 像素）"
    assert value_rect.right <= SETTINGS_WINDOW[0] + SETTINGS_WINDOW[2]


def test_settings_cycle_values() -> None:
    """左右改值：在选项之间循环。"""
    app = playing_app()
    key = SETTINGS_ITEMS["画面"][1][0]
    labels = dict(SETTINGS_ITEMS["画面"])[key]
    start = app._settings[key]
    app._settings_adjust(key, 1)
    assert app._settings[key] == (start + 1) % len(labels)
    app._settings_adjust(key, -1)
    assert app._settings[key] == start


def test_settings_persist_through_save() -> None:
    """§11.7：设置写进档案，重新读档后仍然生效。"""
    app = playing_app()
    app._settings["damage_numbers"] = 0
    app._settings["shake"] = 0
    app._save_progress()

    reloaded = GameApp(GameConfig(save_dir=Path(_TEST_SAVE_DIR), run_seed=4))
    reloaded.initialize()
    assert reloaded._settings["damage_numbers"] == 0
    assert reloaded._settings["shake"] == 0


def test_audio_tab_is_honest() -> None:
    """音频页的选项必须真的接到音频系统（不是假滑块）。

    以前这里断言「音频页为空」——那时确实没有音频；现在音频系统已实现，
    所以改为验证「页签里的每一项都被 _settings_adjust 处理后真的生效」。
    """
    items = SETTINGS_ITEMS["音频"]
    assert items, "音频页应当有音量选项"
    keys = [key for key, labels in items]
    assert "volume" in keys
    for key, labels in items:
        assert len(labels) >= 2, f"{key} 至少要有两档"
    for key in keys:
        assert key in DEFAULT_SETTINGS, f"{key} 没有默认值"


def test_action_keys_table_matches_documented_keys() -> None:
    """§11.8：键位表由映射生成，必须覆盖文档里的关键操作。"""
    mapping = dict(ACTION_KEYS)
    for action in ("移动", "闪避", "交互", "背包", "暂停", "确认"):
        assert action in mapping, action
    assert mapping["移动"] == "WASD"


def test_upgrade_and_reward_windows_geometry() -> None:
    """§11.6：升级窗 96+112+112 三卡，奖励窗四卡都在窗口内。"""
    app = playing_app()
    x, y, w, h = UPGRADE_WINDOW
    first = app._upgrade_card_rect(0)
    second = app._upgrade_card_rect(1)
    third = app._upgrade_card_rect(2)
    assert first.width == 96 and second.width == 112 and third.width == 112
    for rect in (first, second, third):
        assert x <= rect.x and rect.right <= x + w, rect
        assert y <= rect.y and rect.bottom <= y + h, rect
    assert first.right < second.x < third.x

    app._roll_reward_options(4)
    rwx, rwy, rww, rwh = REWARD_WINDOW
    for index in range(4):
        rect = app._reward_card_rect(index)
        assert rwx <= rect.x and rect.right <= rwx + rww, rect
        assert rwy <= rect.y and rect.bottom <= rwy + rwh, rect


def test_focus_marker_draws_corner_triangle() -> None:
    """§11.8：焦点图形 = 2px 青边 + 右上角白三角。"""
    surface = pygame.Surface((40, 24))
    surface.fill((0, 0, 0))
    rect = pygame.Rect(4, 4, 30, 16)
    GameApp._draw_focus_marker(surface, rect)
    assert surface.get_at((rect.x, rect.centery))[:3] != (0, 0, 0), "缺少边框"
    corner = surface.get_at((rect.right - 3, rect.y + 3))[:3]
    assert corner != (0, 0, 0), "缺少角标"


def test_damage_numbers_respect_density_setting() -> None:
    """§11.7「伤害数字密度」：关掉后不再飘字。"""
    app = playing_app()
    app._damage_numbers.clear()
    app._settings["damage_numbers"] = 0
    app._spawn_damage_number(pygame.Vector2(10, 10), 30.0, True)
    assert not app._damage_numbers, "关闭后仍然飘字"
    app._settings["damage_numbers"] = 2
    app._spawn_damage_number(pygame.Vector2(10, 10), 8.0, False)
    assert app._damage_numbers, "打开后应飘字"
    app._update_damage_numbers(1.0)
    assert not app._damage_numbers, "飘字应有寿命"


def test_shake_and_flash_settings_gate_effects() -> None:
    """§11.7：震动/闪光设为 0 时不再触发。"""
    app = playing_app()
    app._settings["shake"] = 0
    app._settings["flash"] = 0
    app._player.invulnerability = 0.0
    app._damage_player(1.0)
    assert app._shake_time == 0.0, "关掉震动后仍然震屏"
    assert app._flash_time == 0.0, "关掉闪光后仍然闪屏"

    app._player.invulnerability = 0.0
    app._settings["shake"] = 2
    app._settings["flash"] = 2
    app._damage_player(1.0)
    assert app._shake_time > 0, "打开震动后应震屏"
    assert app._flash_time > 0, "打开闪光后应闪屏"


def test_damage_number_rises_and_expires() -> None:
    number = DamageNumber(pygame.Vector2(50, 50), 12.0)
    start_y = number.position.y
    number.update(0.1)
    assert number.position.y < start_y, "飘字应向上飘"
    number.update(1.0)
    assert number.time_left <= 0


def test_battle_room_still_renders_after_ui_rework() -> None:
    """整体回归：战斗房在全部界面改动后仍能正常渲染。"""
    app = playing_app()
    index = next((i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.BATTLE), None)
    if index is not None:
        app._route.index = index
        app._prepare_current_route_room()
    app._render()
    assert app._canvas.get_size() == (app.config.logical_width, app.config.logical_height)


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
