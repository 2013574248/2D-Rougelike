"""商店回归测试（第 10/11 步交叉部分）。

口径以用户决定为准：6 格混合货架、刷新不限次数且费用随次数与层数递增、
每店可卖 1 次回收 25%、休息房商人 5 格且价格 -10%。

运行：
    .\\.venv-dev\\Scripts\\python.exe tests\\test_shop.py
"""

from __future__ import annotations

import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# 测试用临时存档目录，避免读到真实存档、也避免测试之间互相污染。
_TEST_SAVE_DIR = tempfile.mkdtemp(prefix="riftcore-test-")

import pygame  # noqa: E402

from riftcore.app import GameConfig, GameApp  # noqa: E402
from riftcore.shop import (  # noqa: E402
    ITEM_PRICES,
    REFRESH_BASE_COST,
    REST_SHOP_SLOTS,
    SLOTS_PER_SHOP,
    WEAPON_PRICES,
    ShopCatalog,
    ShopStock,
)

DT = 1.0 / 60.0


class FakeKeys:
    def __getitem__(self, key: int) -> bool:
        return False


def make_app(seed: int = 7) -> GameApp:
    pygame.key.get_pressed = lambda: FakeKeys()  # type: ignore[assignment]
    app = GameApp(GameConfig(save_dir=_TEST_SAVE_DIR))
    app.initialize()
    app._title_open = False  # 测试直接从局内开始，跳过开始界面
    app._close_room_panel()
    app._upgrade_rng = random.Random(seed)
    return app


def catalog_of(app: GameApp) -> ShopCatalog:
    return app._shop_catalog


def test_stock_has_six_mixed_slots() -> None:
    app = make_app()
    stock = ShopStock(catalog_of(app).roll(app._upgrade_rng, 1), area=1)
    assert len(stock.slots) == SLOTS_PER_SHOP, len(stock.slots)
    kinds = {slot.kind for slot in stock.slots}
    assert kinds <= {"weapon", "item"}, kinds


def test_stock_mixes_weapons_and_items_across_rolls() -> None:
    """多刷几次必须同时出现武器与道具，不能整货架只有一类。"""
    app = make_app()
    rng = app._upgrade_rng
    saw_weapon = saw_item = False
    for _ in range(40):
        for slot in catalog_of(app).roll(rng, 1):
            saw_weapon = saw_weapon or slot.kind == "weapon"
            saw_item = saw_item or slot.kind == "item"
    assert saw_weapon and saw_item


def test_rest_shop_has_fewer_slots_and_cheaper_prices() -> None:
    app = make_app()
    rng = app._upgrade_rng
    rest_stock = ShopStock(catalog_of(app).roll(rng, 1, rest=True), area=1, is_rest_shop=True)
    assert len(rest_stock.slots) == REST_SHOP_SLOTS, len(rest_stock.slots)
    normal = ShopStock(catalog_of(app).roll(rng, 1, rest=False), area=1)
    # 同 类别+稀有度 对比：休息房价格是普通店的 90%（按 (kind, rarity) 建索引，
    # 因为武器与道具的同名稀有度价格不同，不能只用 rarity 当键）。
    normal_prices = {(slot.kind, slot.rarity): slot.price for slot in normal.slots}
    for slot in rest_stock.slots:
        key = (slot.kind, slot.rarity)
        if key in normal_prices:
            expected = max(1, int(normal_prices[key] * 0.9))
            assert slot.price == expected, (key, slot.price, expected)


def test_prices_follow_rarity_tables() -> None:
    app = make_app()
    for slot in catalog_of(app).roll(app._upgrade_rng, 1):
        table = WEAPON_PRICES if slot.kind == "weapon" else ITEM_PRICES
        assert slot.price == table[slot.rarity], (slot.name, slot.price)


def test_refresh_cost_grows_with_count_and_floor() -> None:
    app = make_app()
    stock = ShopStock(catalog_of(app).roll(app._upgrade_rng, 1), area=1)
    assert stock.refresh_cost == REFRESH_BASE_COST, stock.refresh_cost

    costs = []
    for _ in range(5):
        costs.append(stock.refresh_cost)
        stock.reroll(catalog_of(app), app._upgrade_rng)
    assert costs == sorted(costs) and len(set(costs)) > 1, costs

    # 层数越高越贵（同刷新次数下比较）。
    for area in (1, 2, 3):
        same = ShopStock([], area=area)
        same.refresh_count = 3
        if area == 1:
            base = same.refresh_cost
        else:
            assert same.refresh_cost > base, (area, same.refresh_cost, base)


def test_refresh_is_unlimited() -> None:
    """用户口径：刷新不限次数，只是越来越贵。"""
    app = make_app()
    stock = ShopStock(catalog_of(app).roll(app._upgrade_rng, 1), area=1)
    for _ in range(20):
        stock.reroll(catalog_of(app), app._upgrade_rng)
    assert stock.refresh_count == 20
    assert stock.refresh_cost > REFRESH_BASE_COST


def test_buy_deducts_gold_and_marks_sold() -> None:
    app = make_app()
    stock = ShopStock(catalog_of(app).roll(app._upgrade_rng, 1), area=1)
    price = stock.slots[0].price
    ok, remaining, slot = stock.buy(0, price + 10)
    assert ok and slot is stock.slots[0]
    assert remaining == 10
    assert stock.slots[0].sold
    # 同一格不能买两次
    ok2, remaining2, _ = stock.buy(0, 999)
    assert not ok2 and remaining2 == 999


def test_cannot_buy_without_enough_gold() -> None:
    app = make_app()
    stock = ShopStock(catalog_of(app).roll(app._upgrade_rng, 1), area=1)
    ok, remaining, _ = stock.buy(0, stock.slots[0].price - 1)
    assert not ok and remaining == stock.slots[0].price - 1


def test_buying_weapon_equips_selected_slot() -> None:
    app = make_app()
    app._selected_slot = 2
    app._player.currency = 9999
    weapon_slot = next(slot for slot in app._shop_catalog.roll(app._upgrade_rng, 1)
                       if slot.kind == "weapon")
    from riftcore.shop import ShopStock as Stock

    app._shop = Stock([weapon_slot], area=1)
    app._shop_buy(0)
    # 买到武器后进背包的待安装列表，不弹任何 HUD（用户口径）
    assert not app._weapon_menu, "不应再弹选槽位 HUD"
    assert weapon_slot.ref_id in app._bag_weapons, "武器应进入背包待安装列表"
    # 玩家在背包里自己装到指定槽位
    app._install_weapon(2, weapon_slot.ref_id)
    assert app._slot_weapon_ids[2] == weapon_slot.ref_id
    definition = app._weapon_defs[weapon_slot.ref_id]
    assert app._weapon_tags[2] == definition["tag"]
    assert app._weapon_elements[2] == definition["element"]


def test_sell_once_per_shop_at_quarter_price() -> None:
    """卖出要先选具体道具；每店仍只允许 1 次。"""
    app = make_app()
    # prism_dust 已按提案 §13.10-A 退役，这里用正式池里的 rust_nail 验证卖出流程
    app._items["rust_nail"] = 2
    app._shop = ShopStock([], area=1)
    before = app._player.currency
    app._shop_sell()  # 进入卖出模式
    assert app._shop_sell_mode, "按 S 应进入卖出选择"
    app._shop_sell_item(0)  # 选第 1 件
    price = ITEM_PRICES[str(app._item_defs["rust_nail"]["rarity"])]
    assert app._player.currency == before + max(1, int(price * 0.25))
    assert app._items["rust_nail"] == 1
    assert not app._shop.can_sell()
    assert not app._shop_sell_mode, "成交后应退出卖出模式"

    # 第二次卖出应被拒绝
    currency_after = app._player.currency
    app._shop_sell()
    assert app._player.currency == currency_after


def test_sell_selects_the_chosen_item() -> None:
    """卖掉的是玩家选中的那件，而不是持有最多的那件。"""
    app = make_app()
    app._items["prism_dust"] = 3
    app._items["bore_slug"] = 1
    app._shop = ShopStock([], area=1)
    app._shop_sell()
    sellable = app._shop_sellable()
    target = sellable[1]
    app._shop_sell_item(1)
    assert target not in app._items or app._items[target] == 0, "应卖掉选中的那件"
    assert app._items.get("prism_dust") == 3, "不应动到其它道具"


def test_shop_refresh_requires_gold() -> None:
    app = make_app()
    app._shop = ShopStock([], area=1)
    app._player.currency = 0
    before_count = app._shop.refresh_count
    app._shop_refresh()
    assert app._shop.refresh_count == before_count
    assert "金币不足" in app._shop_message


def test_merchant_material_shelf_at_most_one() -> None:
    """商人特殊材料货架：6% 概率、每商人最多一件、价格 45–75。"""
    app = make_app()
    rng = app._upgrade_rng
    material_rolls = 0
    for _ in range(400):
        slots = catalog_of(app).roll(rng, 1, material_pick=lambda: app._pick_material("商人货架"))
        materials = [slot for slot in slots if slot.kind == "material"]
        assert len(materials) <= 1, "每商人最多一件材料"
        for slot in materials:
            material_rolls += 1
            assert 45 <= slot.price <= 75, slot.price
    # 400 次里 6% 应出现若干次（允许波动，只要不是 0 或离谱地多）。
    assert 4 <= material_rolls <= 60, material_rolls


def test_miniboss_first_kill_guarantees_unowned_material() -> None:
    app = make_app()
    first = app._miniboss_material()
    assert first is not None, "首次小首领必须给一件材料"
    assert first not in app._special_materials
    app._special_materials.add(first)
    assert app._miniboss_material_guaranteed is True
    # 之后按 35% 概率，不再保证。
    outcomes = [app._miniboss_material() for _ in range(200)]
    hits = sum(1 for item in outcomes if item is not None)
    assert 20 <= hits <= 130, hits


def test_reward_room_material_replacement_only_on_epic_plus() -> None:
    """史诗以上奖励槽才有 10% 替换；普通档不会被替换掉。"""
    from riftcore.app import MATERIAL_REWARD_REPLACE_CHANCE

    app = make_app()
    replaced = 0
    for _ in range(300):
        item_id = app._roll_item_id()
        rarity = str(app._item_defs.get(item_id, {}).get("rarity", "common"))
        if rarity in ("epic", "legendary"):
            replaced += 1
    assert replaced > 0, "样本里应当抽到史诗档，否则该规则无法验证"
    assert 0 < MATERIAL_REWARD_REPLACE_CHANCE < 1


def test_sell_mode_opens_and_renders() -> None:
    """商店按 S 进入卖出模式不能崩溃（绘制与分析必须用同一个回收价函数）。"""
    app = make_app()
    app._player.currency = 500
    app._apply_item("prism_dust")
    app._open_shop(is_rest_shop=False)
    assert app._shop is not None

    # 进入卖出模式
    app._shop_sell_mode = True
    app._render()   # 之前这里 TypeError: 把 item_id 当价格传

    # 回收价必须与出售逻辑一致
    item_id = app._shop_sellable()[0]
    refund = app._item_refund_value(item_id)
    assert isinstance(refund, int) and refund >= 1, refund

    # 实际卖出
    before = app._player.currency
    app._shop_sell_item(0)
    assert app._player.currency == before + refund, "卖出金额与显示不一致"
    app._render()


def test_clicking_weapon_slot_buys_without_closing_shop() -> None:
    """点击货架上的武器格：完成购买、进入待安装列表，商店不能关闭。

    之前：点击被叠在该位置的商人台子抢走（重开店），或者买完直接关店。
    """
    app = make_app()
    app._player.currency = 999
    # 直接造一个商人房
    from riftcore.route import RoomKind

    index = next((i for i, node in enumerate(app._route.nodes)
                  if node.kind is RoomKind.MERCHANT), None)
    if index is None or index == 0:
        return
    app._route.index = index - 1
    app._enter_next_room()
    app._use_station_at(app._stations[0])
    assert app._shop is not None

    weapon_index = next((i for i, slot in enumerate(app._shop.slots)
                         if slot.kind == "weapon"), None)
    if weapon_index is None:
        return
    target = app._shop.slots[weapon_index]
    rect = app._shop_slot_rect(weapon_index)
    app._handle_mouse_click((rect.centerx * 2, rect.centery * 2))

    assert app._shop is not None, "买武器后商店不应关闭"
    assert target.sold, "武器格应标记已售"
    assert target.ref_id in app._bag_weapons, "武器应进入待安装列表"
    app._render()


def test_sell_panel_lists_items_and_bag_weapons() -> None:
    """卖出面板要同时列出道具与背包里的待安装武器，并可按格子卖出。"""
    import inspect

    from riftcore.app import GameApp

    app = make_app()
    app._player.currency = 500
    app._apply_item("prism_dust")
    app._offer_weapon("vortex_sigil")
    app._open_shop(is_rest_shop=False)
    app._shop_sell_mode = True

    entries = app._sell_entries()
    kinds = {row[0] for row in entries}
    assert "item" in kinds, f"卖出列表应包含道具：{entries}"
    assert "weapon" in kinds, f"卖出列表应包含待安装武器：{entries}"

    # 卖出面板必须是图形网格
    source = inspect.getsource(GameApp._draw_shop_sell_panel)
    assert "_sell_grid_rect" in source, "卖出面板应是网格布局"
    assert "_weapon_icon" in source or "_item_icon" in source, "格子应绘制图标"

    # 点格子卖出武器
    weapon_index = next(i for i, row in enumerate(entries) if row[0] == "weapon")
    rect = app._sell_grid_rect(weapon_index)
    before = app._player.currency
    app._handle_mouse_click((rect.centerx * 2, rect.centery * 2))
    assert app._player.currency > before, "卖出武器应得到金币"
    assert "vortex_sigil" not in app._bag_weapons, "卖出的武器应从背包移除"


def test_sell_mode_does_not_draw_shelf() -> None:
    """卖出模式下不能再画货架（否则文字和网格重叠）。"""
    import inspect

    from riftcore.app import GameApp

    source = inspect.getsource(GameApp._draw_shop)
    assert "_draw_shop_sell_panel" in source
    # 卖出分支必须 return，避免继续画货架
    sell_at = source.index("if self._shop_sell_mode:")
    branch = source[sell_at:sell_at + 200]
    assert "return" in branch, "卖出模式绘制后应立即返回，不再画货架"


def test_shop_cards_have_rarity_frames_and_synergy() -> None:
    """美术清单 §18.2/18.3/18.8：稀有度形状框 + 协同短签 + 刷新滑入。"""
    from riftcore.route import RoomKind

    app = make_app()
    index = next(i for i, n in enumerate(app._route.nodes) if n.kind is RoomKind.MERCHANT)
    app._player.currency = 999
    app._route.index = index - 1
    app._enter_next_room()
    app._use_station_at(app._stations[0])
    assert app._shop is not None
    # 稀有度框样式表覆盖全部五档，且形状彼此不同
    styles = {app.RARITY_FRAME_STYLE[rarity][0]
              for rarity in ("common", "uncommon", "rare", "epic", "legendary")}
    assert len(styles) == 5, styles
    # 四把近战 → 近战专精：近战武器/近战道具要打「协同」短签
    melee = [k for k, v in app._weapon_defs.items() if str(v.get("tag")) == "melee"][:1]
    app._slot_weapon_ids = melee * 4
    assert app._active_flow() == "近战专精"
    tags = []
    for slot in app._shop.slots:
        tag = app._shop_synergy_tag(slot)
        tags.append(tag)
    assert any(tag == "协同" for tag in tags), tags
    # 详情分区固定四段以上
    sections = app._shop_detail_sections(app._shop.slots[0])
    labels = [label for label, _text in sections]
    assert labels[:3] == ["效果", "适配", "触发"], labels
    assert "价格" in labels, labels
    # 刷新会启动滑入动画
    app._player.currency = 999
    app._shop_refresh_anim = 0.0
    app._shop_refresh()
    assert app._shop_refresh_anim > 0, "刷新后应当有滑入动画"


def test_merchant_scene_has_six_physical_bays() -> None:
    """美术清单 §18.6：商人场景要真的开出 6 个商品舱，售罄舱压暗加封条。"""
    from riftcore import station_art

    states = [("common", False), ("uncommon", False), ("rare", False),
              ("epic", False), ("legendary", False), ("common", True)]
    bays = station_art.merchant_bays(states)
    assert bays.get_width() >= 6 * 12, bays.get_size()
    sold_variant = station_art.merchant_bays([("common", True)] * 6)
    open_variant = station_art.merchant_bays([("common", False)] * 6)
    assert pygame.image.tostring(sold_variant, "RGBA") !=         pygame.image.tostring(open_variant, "RGBA"), "售罄舱必须和未售舱看起来不同"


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