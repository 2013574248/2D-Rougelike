"""商店：6 格混合货架（武器 + 道具）、刷新涨价、卖出回收。

口径以用户 2026-11-07 的决定为准（覆盖策划案 §13 原有的「武器商人 3 把 + 道具商人 4 件、
只可刷新一次」）：

- 每次上架 6 件商品，武器与道具混排；休息房商人少 1 件（5 件）且价格 -10%。
- 刷新不限次数，费用随「本次已刷新次数」与「所在层数/区域」递增。
- 每店可卖出 1 次，回收价为原价的 25%。
- 武器价格按稀有度：普通 35 / 罕见 50 / 史诗 75；道具价格按稀有度：18 / 32 / 55 / 90。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import random
from collections.abc import Callable

# 稀有度 → 价格。武器与道具分开定价（策划案 §13）。
# 基础价（策划案定价）。实际售价再乘层级系数：
# 越深的区域物价越高，避免后期金币溢出。
# 《数值平衡改进提案》§3：区域系数 1.0 / 1.25 / 1.50（原 1.0/1.6/2.2 涨得太狠）
AREA_PRICE_STEP = 0.25
WEAPON_PRICES = {"common": 35, "uncommon": 50, "rare": 50, "epic": 75, "legendary": 110}
# 提案 §3 定价：普通道具 18、罕见 32、史诗 55（原史诗 90 偏贵）
ITEM_PRICES = {"common": 18, "uncommon": 32, "rare": 55, "epic": 55, "legendary": 140}

# 上架稀有度权重：商店以普通/罕见为主，史诗少量。
SHOP_RARITY_WEIGHTS = {"common": 52, "uncommon": 28, "rare": 15, "epic": 5}

SLOTS_PER_SHOP = 6
REST_SHOP_SLOTS = 5
REST_SHOP_PRICE_SCALE = 0.9
SELL_REFUND_RATIO = 0.25

# 特殊材料货架：6% 概率出现一件材料，价格 45–75，每商人最多一件。
MATERIAL_SHELF_CHANCE = 0.06
MATERIAL_PRICE_RANGE = (45, 75)

# 刷新费（提案 §3）：ceil(10 × (1 + 本店已刷新次数) × 区域系数)
REFRESH_BASE_COST = 10
REFRESH_COUNT_STEP = 1.0
REFRESH_FLOOR_STEP = 0.25

# 购买阶梯（提案 §3）：本局前 2 件 ×1.0、第 3–4 件 ×1.15、第 5–6 件 ×1.35、第 7 件起 ×1.60
PURCHASE_TIERS = ((2, 1.0), (4, 1.15), (6, 1.35), (10**9, 1.60))


def purchase_multiplier(purchased: int) -> float:
    """本局已购买件数 → 价格倍率（越买越贵，避免一局买空货架）。"""
    for limit, factor in PURCHASE_TIERS:
        if purchased < limit:
            return factor
    return PURCHASE_TIERS[-1][1]


@dataclass(slots=True)
class ShopSlot:
    """一格商品。`kind` 为 weapon 或 item；`sold` 后不再可买。"""

    kind: str
    ref_id: str
    name: str
    rarity: str
    price: int
    # 基础价（不含「本局已购买件数」的阶梯倍率），用于重新计价
    base_price: int = 0
    sold: bool = False
    # §8.2 C20 诅咒契约书：商人会随机锁死一格，锁住的格子不能买
    locked: bool = False

    @property
    def affordable_label(self) -> str:
        return self.name


class ShopStock:
    """一次商店访问的货架：商品、刷新计数与卖出额度。"""

    def __init__(self, slots: list[ShopSlot], area: int, is_rest_shop: bool = False) -> None:
        self.slots = slots
        self.area = max(1, area)
        self.is_rest_shop = is_rest_shop
        self.refresh_count = 0
        self.sell_used = False

    @property
    def refresh_cost(self) -> int:
        """刷新费 = ceil(10 × (1 + 本店已刷新次数) × 区域系数)（提案 §3）。"""
        count_factor = 1.0 + REFRESH_COUNT_STEP * self.refresh_count
        floor_factor = 1.0 + REFRESH_FLOOR_STEP * (self.area - 1)
        return int(-(-REFRESH_BASE_COST * count_factor * floor_factor // 1))

    def apply_purchase_multiplier(self, purchased: int) -> None:
        """按「本局已买件数」重算售价（提案 §3 的购买阶梯）。"""
        factor = purchase_multiplier(purchased)
        for slot in self.slots:
            base = slot.base_price or slot.price
            slot.price = max(1, round(base * factor))

    def reroll(self, catalog: "ShopCatalog", rng: random.Random,
               purchased: int = 0) -> None:
        """刷新：消耗由调用方结算，这里只换货并累加计数。

        提案 §3 要求「每次刷新至少保留一件低价货」，否则后期反复刷新
        会把货架洗成三件史诗，玩家只能空手离开。
        """
        self.slots = catalog.roll(rng, self.area, rest=self.is_rest_shop)
        self.refresh_count += 1
        cheapest = min((slot.price for slot in self.slots), default=0)
        # 「低价」的门槛：本地区普通道具的售价
        floor_factor = 1.0 + AREA_PRICE_STEP * (max(1, self.area) - 1)
        threshold = max(1, int(ITEM_PRICES["common"] * floor_factor))
        if self.slots and cheapest > threshold:
            pool = {ref_id: definition for ref_id, definition in catalog.items.items()
                    if str(definition.get("rarity")) == "common"}
            if pool:
                ref_id = rng.choice(sorted(pool))
                price = threshold
                if self.is_rest_shop:
                    price = max(1, int(price * REST_SHOP_PRICE_SCALE))
                self.slots[rng.randrange(len(self.slots))] = ShopSlot(
                    kind="item", ref_id=ref_id,
                    name=str(pool[ref_id].get("name", ref_id)),
                    rarity="common", price=price, base_price=price)
        self.apply_purchase_multiplier(purchased)

    def buy(self, index: int, currency: int) -> tuple[bool, int, ShopSlot | None]:
        """返回（是否成功, 剩余金币, 买到的商品）。"""
        if not 0 <= index < len(self.slots):
            return False, currency, None
        slot = self.slots[index]
        if slot.sold or slot.price > currency:
            return False, currency, None
        slot.sold = True
        return True, currency - slot.price, slot

    def refund_value(self, price: int) -> int:
        """卖出回收价：原价 25%，每店限 1 次。"""
        return max(1, int(price * SELL_REFUND_RATIO))

    def can_sell(self) -> bool:
        return not self.sell_used

    def mark_sold_item(self) -> None:
        self.sell_used = True


@dataclass(slots=True)
class ShopCatalog:
    """商品来源：武器表与道具表，按稀有度权重抽取。"""

    weapons: dict[str, dict[str, object]] = field(default_factory=dict)
    items: dict[str, dict[str, object]] = field(default_factory=dict)

    def _pick(self, rng: random.Random, table: dict[str, dict[str, object]],
              allowed: set[str] | None = None) -> str | None:
        """按稀有度权重抽一件；`allowed` 限定可选集合（已解锁内容）。"""
        pool = {ref_id: definition for ref_id, definition in table.items()
                if allowed is None or ref_id in allowed}
        if not pool:
            pool = table
        by_rarity: dict[str, list[str]] = {}
        for ref_id, definition in pool.items():
            rarity = str(definition.get("rarity", ""))
            if rarity in SHOP_RARITY_WEIGHTS:
                by_rarity.setdefault(rarity, []).append(ref_id)
        available = [rarity for rarity in SHOP_RARITY_WEIGHTS if by_rarity.get(rarity)]
        if not available:
            return rng.choice(list(pool)) if pool else None
        rarity = rng.choices(available, weights=[SHOP_RARITY_WEIGHTS[r] for r in available], k=1)[0]
        return rng.choice(by_rarity[rarity])

    def roll(self, rng: random.Random, area: int, rest: bool = False,
             material_pick: Callable[[], str] | None = None,
             allowed_weapons: set[str] | None = None,
             allowed_items: set[str] | None = None) -> list[ShopSlot]:
        """生成一货架：6 件（休息房 5 件），武器与道具混排，只出已解锁内容。"""
        count = REST_SHOP_SLOTS if rest else SLOTS_PER_SHOP
        slots: list[ShopSlot] = []
        used: set[tuple[str, str]] = set()
        for _ in range(count):
            # 约四成武器、六成道具，避免货架全是同类。
            kind = "weapon" if rng.random() < 0.4 else "item"
            for _attempt in range(12):
                table = self.weapons if kind == "weapon" else self.items
                allowed = allowed_weapons if kind == "weapon" else allowed_items
                ref_id = self._pick(rng, table, allowed)
                if ref_id is None or (kind, ref_id) not in used:
                    break
                kind = "item" if kind == "weapon" else "weapon"
            else:
                continue
            table = self.weapons if kind == "weapon" else self.items
            if ref_id is None:
                continue
            used.add((kind, ref_id))
            definition = table[ref_id]
            rarity = str(definition.get("rarity", "common"))
            base = (WEAPON_PRICES if kind == "weapon" else ITEM_PRICES).get(rarity, 30)
            # 层级系数：第 n 区物价上涨 (1 + (n-1)*0.30)
            floor_factor = 1.0 + AREA_PRICE_STEP * (max(1, area) - 1)
            price = max(1, int(base * floor_factor))
            if rest:
                price = max(1, int(price * REST_SHOP_PRICE_SCALE))
            slots.append(ShopSlot(kind=kind, ref_id=ref_id,
                                  name=str(definition.get("name", ref_id)),
                                  rarity=rarity, price=price, base_price=price))

        # 特殊材料货架：6% 概率把一件商品换成材料，每商人最多一件（策划案 §附录）。
        if material_pick is not None and rng.random() < MATERIAL_SHELF_CHANCE and slots:
            material_id = material_pick()
            price = rng.randint(*MATERIAL_PRICE_RANGE)
            price = max(1, int(price * (1.0 + AREA_PRICE_STEP * (max(1, area) - 1))))
            if rest:
                price = max(1, int(price * REST_SHOP_PRICE_SCALE))
            slots[rng.randrange(len(slots))] = ShopSlot(
                kind="material", ref_id=material_id, name=material_id,
                rarity="material", price=price, base_price=price,
            )
        return slots