"""策划案 §14 定稿的 16 色核心调色板。

所有美术与 UI 都必须从这里取色，不要再各处硬编码 RGB。
"""

# 色名 → RGB
PALETTE: dict[str, tuple[int, int, int]] = {
    "deep_space":  (0x10, 0x15, 0x22),   # 深空底：菜单最深层
    "night_panel": (0x1B, 0x26, 0x38),   # 夜蓝面板：HUD/卡片底色
    "steel_line":  (0x40, 0x53, 0x6C),   # 钢蓝描边：卡片/障碍/次级分隔
    "cold_white":  (0xE7, 0xF2, 0xF2),   # 冷白文字：正文与主要数值
    "mist_grey":   (0x9B, 0xAE, 0xBB),   # 雾灰文字：次级说明/禁用
    "core_gold":   (0xFF, 0xC8, 0x57),   # 炉金：能量瞳/金币/焦点/稀有
    "hero_cyan":   (0x46, 0xE6, 0xD2),   # 主角青：外轮廓/护盾/闪避/友方
    "rift_magenta": (0xF4, 0x5B, 0xCE),  # 裂隙洋红：裂隙/奥术/危险/特殊材料
    "flame_orange": (0xFF, 0x68, 0x47),  # 火焰橙红：火元素/受击/低血
    "ice_blue":    (0x76, 0xCF, 0xFF),   # 冰晶蓝：冰元素/冻结/经验碎片
    "thunder_yellow": (0xFF, 0xE6, 0x6D),  # 雷光黄：雷元素/过载/强预警
    "toxin_green": (0x91, 0xE3, 0x6A),   # 毒素绿：毒元素/持续伤害
    "metal_silver": (0xC5, 0xD0, 0xDC),  # 金属银：金属化/机械外壳
    "arcane_purple": (0xB5, 0x8C, 0xFF),  # 奥术紫：奥术/史诗/法阵
    "life_green":  (0x65, 0xD9, 0x8B),   # 生命绿：HP 当前值
    "highlight":   (0xFF, 0xF1, 0xB8),   # 能量瞳高光（配 #FFC857 核心）
}

# 元素 → 语义色
ELEMENT_COLORS: dict[str, str] = {
    "fire": "flame_orange",
    "ice": "ice_blue",
    "lightning": "thunder_yellow",
    "poison": "toxin_green",
    "wet": "ice_blue",
    "arcane": "arcane_purple",
    "metal": "metal_silver",
}


def rgba(name: str, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = PALETTE[name]
    return (r, g, b, alpha)


def shade(name: str, factor: float, alpha: int = 255) -> tuple[int, int, int, int]:
    """按因子调明暗（用于 3 级明暗：主色 + 高光 + 阴影）。"""
    r, g, b = PALETTE[name]
    return (
        min(255, max(0, round(r * factor))),
        min(255, max(0, round(g * factor))),
        min(255, max(0, round(b * factor))),
        alpha,
    )
