"""开发者选项（仅用于快速测试，不影响正式平衡）。

F9 打开/关闭。设计原则：
- 所有开关只改运行态，不写存档，退出游戏即失效
- 面板本身不占用战斗 HUD 空间
- 每项都能被测试直接调用，便于自动化验证
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DevOptions:
    """开发者选项的开关与计数。"""

    open: bool = False
    god_mode: bool = False          # 玩家不受伤
    one_hit: bool = False           # 一击必杀
    show_debug: bool = False        # 显示实体数量/FPS 等调试信息
    focus_index: int = 0

    # 面板选项：(标签, 动作名)
    # 面板选项：(标签, 动作名)。分组排列，方便快速测试不同系统。
    ACTIONS: tuple[tuple[str, str], ...] = field(default=(
        # --- 生存/输出 ---
        ("无敌 开/关", "toggle_god"),
        ("一击必杀 开/关", "toggle_one_hit"),
        ("全武器满级锻造", "max_forge"),
        ("金币 +500", "add_gold"),
        ("生命回满 + 护盾 20", "heal_full"),
        # --- 掉落/进度 ---
        ("给 10 件随机道具", "random_items"),
        ("给 1 件史诗道具", "epic_item"),
        ("给全部材料", "all_materials"),
        ("给全部诅咒", "all_curses"),
        ("清空全部诅咒", "clear_curses"),
        ("立即升 3 级", "force_level"),
        ("等级 +1（含选卡）", "level_once"),
        # --- 房间/战斗 ---
        ("刷新这波敌人", "respawn_wave"),
        ("清除全部敌人", "clear_enemies"),
        ("立刻清场（开门）", "force_clear"),
        ("跳到下一房", "next_room"),
        ("跳到首领房", "goto_boss"),
        ("打开商人", "open_shop"),
        ("打开锻造台", "open_forge"),
        ("打开奖励四选一", "open_reward"),
        # --- 武器/构筑 ---
        ("获得全部武器（进背包）", "all_weapons"),
        ("四槽装满（各流派最强）", "fill_best_weapons"),
        # --- 流派/显示 ---
        ("四把武器设为近战", "flow_melee"),
        ("四把武器设为法术", "flow_spell"),
        ("四把武器设为远程", "flow_ranged"),
        ("四把武器设为召唤", "flow_summon"),
        ("显示/隐藏调试信息", "toggle_debug"),
        ("关闭开发者面板", "close"),
    ), repr=False)

    @property
    def count(self) -> int:
        return len(self.ACTIONS)