"""生成「3 分钟短版」路演 PPT。

叙事（按最后一轮反馈）：
    游戏是什么/有什么/怎么跑 → 一段演出（首领战） → A* 基础 →
    演进 ①–⑥（每一版都是「上一步暴露的问题 → 改动 → 效果 + AI 建议」） → 结尾

用法：
    ./.venv-dev/Scripts/python.exe tools/make_pitch_short.py
产物：
    demo/裂界炉心_路演_短版.pptx
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

import make_pitch_deck as base

MARGIN = base.MARGIN
CONTENT_W = base.CONTENT_W
SLIDE_W = base.SLIDE_W
SLIDE_H = base.SLIDE_H
DEMO_W = base.DEMO_W
LEFT_COL_W = base.LEFT_COL_W
CYAN, GOLD, TEXT, MUTED, DIM = base.CYAN, base.GOLD, base.TEXT, base.MUTED, base.DIM
CODE_BG = base.CODE_BG
DEMO_MEDIA = {
    # 短版自己的编号 → 片段文件（不要复用加长版的 ①–⑮，否则页面会拿错片子）
    "②": "demo/grid_search.gif",
    "③": "demo/los_vs_astar.gif",
    "④": "demo/lead_contrast.gif",
    "⑤": "demo/lock_pair.gif",
    "⑥": "demo/los_pair.gif",
    "⑦": "demo/specials.gif",
    "⑮": "demo/boss_battle.gif",
}

OUT_NAME = "裂界炉心_路演_短版.pptx"
_state = {"index": 0, "total": 0}
_issues: list[str] = []


def add_slide(prs, backgrounds, kind="body"):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(str(backgrounds[kind]), 0, 0,
                             width=Inches(SLIDE_W), height=Inches(SLIDE_H))
    _state["index"] += 1
    return slide


def notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def footer(slide, evidence: str) -> None:
    base._state["index"] = _state["index"]
    base._state["total"] = _state["total"]
    base.footer(slide, evidence)


def demo(slide, x, y, label, claim, note="", media=None):
    base.demo_slot(slide, x, y, label, claim, note=note,
                   media=media or DEMO_MEDIA.get(label.replace("DEMO", "").strip()))


def ai_note(slide, x, y, w, head: str, body: str) -> None:
    """底部一条「AI 当时提的建议」，用来体现 AI 真的参与在开发里。"""
    base.panel(slide, x, y, w, 0.68, fill=CODE_BG)
    box = base.textbox(slide, x + 0.24, y + 0.11, w - 0.48, 0.50)
    base.paragraph(box.text_frame, [(head, GOLD, True), (body, MUTED, False)],
                   size=10, first=True, space_after=0, line=1.12)


# ---------------------------------------------------------------- 页面

def p_cover(prs, bg):
    slide = add_slide(prs, bg, "cover")
    box = base.textbox(slide, MARGIN, 1.50, 9.2, 0.30)
    base.paragraph(box.text_frame, [("2026 · 独立开发 · 3 分钟版", CYAN, True)], size=11.5,
                   first=True, space_after=0, line=1.0)
    box = base.textbox(slide, MARGIN, 1.96, 10.0, 1.24, anchor=MSO_ANCHOR.MIDDLE)
    base.paragraph(box.text_frame, [("裂界炉心", TEXT, True)], size=60, first=True,
                   space_after=0, line=1.0)
    box = base.textbox(slide, MARGIN, 3.30, 10.0, 0.32)
    base.paragraph(box.text_frame, [("R I F T C O R E", GOLD, True)], size=13, first=True,
                   space_after=0, line=1.0)
    box = base.textbox(slide, MARGIN, 3.80, 10.6, 1.05)
    frame = box.text_frame
    base.paragraph(frame, [("俯视角自动攻击 Roguelike", TEXT, True)], size=20, first=True,
                   space_after=8, line=1.15)
    base.paragraph(frame, [("Python 3.13 + pygame · 480×270 · 60Hz 固定步长 · 免安装 exe",
                            MUTED, False)], size=12, space_after=0, line=1.2)
    box = base.textbox(slide, MARGIN, 5.02, 10.6, 0.90)
    frame = box.text_frame
    base.paragraph(frame, [("三分钟讲三件事", GOLD, True),
                           ("：这游戏是什么 → 一段首领战 → 寻路算法怎么一步步演化到今天。",
                            MUTED, False)], size=12, first=True, space_after=0, line=1.2)
    footer(slide, "全部素材由脚本生成（美术脚本 + 逐帧录制），没有一个像素是手画的")
    notes(slide, "（约 10 秒）开场：俯视角自动攻击 Roguelike，叫《裂界炉心》。"
                 "三分钟：这游戏是什么、看一场首领战、然后讲寻路算法怎么演化到今天。")


def p_what(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "01 / 游戏是什么", "一局 10 分钟：清房间、拿构筑、打首领",
                           subtitle="不用搓招：攻击自动触发，玩家只做走位、选构筑、读预警。")
    base.bullet_list(slide, MARGIN, top + 0.06, 7.35, 2.55, [
        ("它长什么样", "480×270 的像素画布，俯视角单屏房间；敌人从四角刷进来，"
                   "打光才开出房间中央的传送门。"),
        ("有什么", "33 把武器（近战 / 远程 / 法术，各带独立攻击表现）、234 条道具、"
                 "36 种敌人、3 个区域主题、3 件神装、最终首领三段机制。"),
        ("怎么跑起来", "一局 = 一串随机排布的房间：战斗 / 精英 / 商店 / 锻造 / 事件 / 休息 / 奖励。"
                   "房间之间用传送门串起来，打光 → 开门 → 结算 → 下一间。"),
        ("难度怎么涨", "不按时间涨，按「拿过几次变强机会」涨：升级三选一、锻造、商人、奖励都算一次。"),
    ], size=11.5, gap=11)
    base.panel(slide, SLIDE_W - MARGIN - 4.50, top + 0.06, 4.50, 2.55, fill=CODE_BG)
    box = base.textbox(slide, SLIDE_W - MARGIN - 4.20, top + 0.22, 3.90, 2.20)
    frame = box.text_frame
    base.paragraph(frame, [("一局的运行逻辑", GOLD, True)], size=12, first=True,
                   space_after=8, line=1.0)
    for index, line in enumerate([
        "① 生成路线（七类房按权重排）",
        "② 进房 → 按房型摆敌人与场地",
        "③ 自动开火，玩家只走位躲预警",
        "④ 清场 → 传送门开启 → 走进结算",
        "⑤ 结算给经验/金币/道具 → 下一间",
        "⑥ 路线走到底 → 最终首领 → 通关",
    ]):
        base.paragraph(frame, [(line, TEXT, False)], size=10.5, space_after=7, line=1.05)
    base.stat_row(slide, MARGIN, top + 2.80, CONTENT_W, [
        ("33", "把武器"), ("234", "条道具"), ("36", "种敌人"),
        ("3", "个区域主题"), ("7", "类房间"), ("3", "件神装"),
    ], size=15)
    base.bullet_list(slide, MARGIN, top + 3.82, CONTENT_W, 0.60, [
        ("能玩到哪一步", "从第 1 间打到最终首领；26 个测试文件 612 条用例全绿，打包自带 --selftest。"),
    ], size=10.5, gap=2)
    footer(slide, "数据：data/items.json（234）、weapons.json（33）、enemies.json（36）；房间类型见 route.py 的 RoomKind")
    notes(slide, "（约 30 秒）先讲这游戏是什么：像素风俯视角，攻击自动触发，玩家只走位和选构筑。"
                 "一局十分钟，由七类房间随机串起来，打光开门、结算再进下一间；难度不按时间涨，"
                 "按你拿过几次变强机会涨。内容量是 33 把武器、234 条道具、36 种敌人、3 件神装。")


def p_showcase(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "02 / 演出", "最终首领：小怪潮 + 神装 + 场地危害")
    demo(slide, MARGIN, top + 0.02, "DEMO ⑮",
         "首领、小怪潮、神装、场地危害同时在场")
    box_x = MARGIN + DEMO_W + 0.28
    box_w = SLIDE_W - MARGIN - box_x
    base.bullet_list(slide, box_x, top + 0.04, box_w, 2.85, [
        ("首领", "血条两道刻度，过线换题：亮点 / 安全扇区 / 元素节点；切阶段有冲击环 + 震屏。"),
        ("小怪潮", "三个阶段都在刷（各阶段同屏峰值 9 / 9 / 10 只）；二阶段还会放场景造物。"),
        ("神装 · 苍穹裁决", "三件材料集齐自动发动，落弹锁定目标砸下来（一场 3 次）。"),
        ("道具", "导电连锁、命中爆炸、燃烧/减速、炮台、镜墙、盾菇孢子、轨道碎片、地雷全部在场。"),
        ("场地", "三块岩浆裂池轮流开合，踩进去就掉血。"),
    ], size=10, gap=8)
    base.panel(slide, box_x, top + 2.96, box_w, 0.66, fill=CODE_BG)
    box = base.textbox(slide, box_x + 0.22, top + 3.06, box_w - 0.44, 0.48)
    base.paragraph(box.text_frame, [("演示声明：", GOLD, True),
                                    ("为演示效果调高了首领血量、压短了神装冷却、加密了小怪与道具，"
                                     "不代表游戏内真实数值与密度。", MUTED, False)],
                   size=9.5, first=True, space_after=0, line=1.1)
    footer(slide, "画面口径：960×540、20fps 原速；首领出手 20 次、场地命中 16 次；其余系统均为真实逻辑")
    notes(slide, "（约 30 秒）先看一场首领战。血条两道刻度，过线换题；小怪三个阶段都在刷，同屏最多 13 只；"
                 "神装「苍穹裁决」自己发动；地上三块岩浆池轮流开合，踩进去掉血；"
                 "连锁、爆炸、炮台、镜墙、碎片这些道具产物都在画面里。"
                 "注意：这段为了好看，首领血量、神装冷却和小怪密度都调过，不是游戏内真实数值。")


def p_astar(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "03 / 我们用的算法",
                           "8 邻接网格 A*：这就是怪找人走的那条路")
    panel_w = (CONTENT_W - 0.24) / 2
    base.code_panel(slide, MARGIN, top + 0.14, panel_w, 2.55, [
        "# 1) 世界 → 网格：房间切成 8px 格，障碍按「半径 + 8px」膨胀",
        "start_cell = self.nearest_walkable(start)",
        "goal_cell = self.nearest_walkable(goal)",
        "",
        "# 2) 开表：按 f = g + h 出队（g: 已走代价，h: 到终点的估计）",
        "heap = [(_octile(goal_col - start_col,",
        "                     goal_row - start_row), start_index)]",
        "cost = [inf] * total;  cost[start_index] = 0.0",
        "while heap:",
        "    _, current = heapq.heappop(heap)",
        "    if current == goal_index:",
        "        break",
        "    cx, cy = current % cols, current // cols",
    ], title="开表与出队", size=8.6)
    base.code_panel(slide, MARGIN + panel_w + 0.24, top + 0.14, panel_w, 2.55, [
        "    for dcol, drow, step in _NEIGHBORS:   # 8 邻接：直走 1、斜走 √2",
        "        nindex = (cy + drow) * cols + (cx + dcol)",
        "        if blocked[nindex]:",
        "            continue",
        "        if dcol and drow and (blocked[左邻] or blocked[上邻]):",
        "            continue                          # 禁止贴着柱子斜穿",
        "        if cost[current] + step < cost[nindex]:",
        "            cost[nindex] = cost[current] + step      # 松弛",
        "            came_from[nindex] = current",
        "            heapq.heappush(heap, (cost[nindex] + _octile(...), nindex))",
        "",
        "# 3) 回溯成格路径 → 视线采样跳点，把锯齿拉直",
        "return self.simplify(start, points)",
    ], title="扩展、松弛与回溯", size=8.6)
    base.bullet_list(slide, MARGIN, top + 2.82, CONTENT_W, 1.45, [
        ("状态与代价", "每个格子记两个值：cost（从起点走到这里的真实代价 g）和 came_from（从哪来）。"
                  "优先队列按 f = g + h 取最小的那个扩。"),
        ("两个细节决定手感", "① 斜走算 √2 而不是 2（否则路径会歪）；② 禁止贴着柱子斜穿（否则怪会卡在墙角）。"),
        ("收尾", "回溯出格子路径后再用视线采样跳点，把 8px 的锯齿拉成直线。单次求解 ≈1ms。"),
    ], size=9.5, gap=6)
    footer(slide, "文件：src/riftcore/nav.py（NavGrid.path / simplify）；NAV_CELL 8、NAV_CLEARANCE 8")
    notes(slide, "（约 25 秒）先说我用的是哪个算法：8 邻接网格 A*。左边是开表与出队，右边是扩展、松弛和回溯。"
                 "每个格子记 g 值和父节点，优先队列每次取 f=g+h 最小的扩；最后回溯、视线跳点拉直。"
                 "单次 1 毫秒——这个数字后面还要用到。")


def p_why(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "04 / 为什么是 A*",
                           "同样「朝目标走」，四种做法的账不一样")
    rows = [
        ("做法", "能不能绕障碍", "是不是最短", "每次开销", "问题出在哪"),
        ("直线 + 撞墙滑行", "只有凸起的柱子能绕", "—", "≈0", "长墙、凹角、门洞：一直顶着墙走"),
        ("贪心：每步朝目标最近的格", "能绕", "不能", "很低", "遇到凹形撞死胡同、走回头路"),
        ("BFS / Dijkstra 全图扩散", "能绕", "能", "高", "把大半张图扩一遍，十几只怪算不动"),
        ("A*（本作）", "能绕", "能", "≈1ms", "要求启发式不高估：八方向真实距离"),
    ]
    base.data_table(slide, MARGIN, top + 0.06, CONTENT_W, 2.00, rows,
                    widths=(2.35, 2.45, 1.45, 1.45, 4.30), size=9.5)
    base.bullet_list(slide, MARGIN, top + 2.20, CONTENT_W, 2.10, [
        ("A* 比 BFS 快在哪", "BFS 只按 g（已走代价）扩，像水波一样四面八方摊开；"
                       "A* 多了一个 h（还差多远），所以只往终点那边扩。h 不高估时，找到的仍是最短路径。"),
        ("h 只能是「八方向真实距离」", "_octile = dx + dy + (√2 − 2) × min(dx, dy)。"
                              "换成曼哈顿（dx+dy）会高估斜走的代价，A* 就不再保证最短。"),
        ("为什么贪心不行", "贪心只看 h、不看 g：身边有条长墙时它会先撞上去，回头再绕，"
                    "走路就是一会儿贴墙一会儿回头——玩家看得见这种「呆」。"),
    ], size=9.5, gap=7)
    footer(slide, "实测（tools/measure_nav.py）：单次求解中位 0.84ms；同一张图上 A* 出队 306 格、Dijkstra 出队 1134 格（3.7 倍）")
    notes(slide, "（约 25 秒）为什么选 A*？四种做法摆一起看：直线加滑行绕不过墙；贪心会撞墙回头；"
                 "BFS 能绕也最短，但四面八方摊开，一格一格扩得多；A* 多的那个 h 让它只往终点方向扩，"
                 "h 不高估时还是最短。实测同一张图上，A* 出队 306 格，Dijkstra 要出队 1134 格，"
                 "三点七倍。所以选 A*，h 用八方向真实距离。")


def p_evo2(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "05 / 走一遍搜索过程",
                           "网格 4px 一格；整张网每格都有权重，∞ 是身体都进不去的格子")
    demo(slide, MARGIN, top + 0.02, "DEMO ②", "")
    box_x = MARGIN + DEMO_W + 0.28
    box_w = SLIDE_W - MARGIN - box_x
    base.bullet_list(slide, box_x, top + 0.04, box_w, 1.92, [
        ("整图都是权重", "每格都写着「从这格走到怪物脚下要多少」：直走 1、斜走 √2，111×56 一格不落，角色一动就重算。"),
        ("∞", "连身体都放不进去的格子（障碍按怪物半径 7px 撑开）：权重无穷大，路径必定绕开。"),
        ("暗红格", "A* 额外留的 8px 余量：身体过得去，但路径不从这儿穿——所以看着离墙有点远。"),
        ("青波纹 + 金线", "波纹＝这一轮 A* 取出的格子（按顺序亮）；金线＝路径，每帧重算不闪。"),
    ], size=10, gap=7)
    base.code_panel(slide, box_x, top + 2.26, box_w, 1.02, [
        "# 路径：每帧重算一次，跟着人走",
        "path = grid.path(monster.position, player.position)",
        "# 波纹：同一趟搜索的 visit_log，按扩展顺序逐格亮出来",
    ], title="这一帧算的东西", size=8.0)
    footer(slide, "演示为看清把格子调到 4px（111×56，游戏里是 8px / 55×28）；visit_log / ignore_line_of_sight 只在这里用")
    notes(slide, "（约 30 秒）这张图把网格本身和搜索过程都画出来了。为了看清楚，这一段把格子从 8 像素"
                 "调到 4 像素（111×56 格），代价规则和游戏里完全一样。第一层是整张网的权重："
                 "每一格都写着「从这格走到怪物脚下要多少」——直走代价 1、斜走 √2，"
                 "怪物一动就重算，所以整片数字是活的。第二层是 ∞：只有连身体都放不进去的格子才是 ∞"
                 "（障碍按怪物半径 7 像素撑开）；旁边那圈暗红是 A* 额外留的 8 像素余量，"
                 "身体过得去、但路径不从这儿穿，所以看着离墙有点远。第三层是青色波纹："
                 "这一轮 A* 真正从堆里取出来的格子，按取出的顺序逐格亮，涨到角色就停。"
                 "金色那条线是每一帧按最新位置重算的路径，一直在画、不闪。"
                 "怪物从左上角一路绕过两堵墙追过来，追到角色附近这段就结束。")


def evolution_page(prs, bg, kicker: str, title: str, problem: str, code: list[str],
                   effect: str, ai: str, demo_label: str, demo_claim: str,
                   demo_note: str, page_notes: str):
    """一页演化：上「问题」、左「改动代码 + 效果」、右「demo」、底「AI 建议」。"""
    slide = add_slide(prs, bg)
    top = base.title_block(slide, kicker, title, subtitle=problem)
    code_top = top + 0.14
    base.code_panel(slide, MARGIN, code_top, LEFT_COL_W, 2.42, code, size=8.6)
    base.bullet_list(slide, MARGIN, code_top + 2.52, LEFT_COL_W, 1.10, [
        ("效果", effect),
    ], size=10, gap=4)
    demo(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.02, demo_label, demo_claim)
    ai_note(slide, MARGIN, 5.72, CONTENT_W, "AI 当时的建议：", ai)
    footer(slide, "文件：src/riftcore/nav.py / app.py 的 Enemy.update、WeaponSlot.update、_lead_target")
    notes(slide, page_notes)


def p_evo3(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "06 / 什么时候才该算",
                           "左：全部 A*　右：视线优先 —— 绕出墙尾那一刻当场换样式")
    demo(slide, MARGIN, top + 0.02, "DEMO ③", "")
    box_x = MARGIN + DEMO_W + 0.28
    box_w = SLIDE_W - MARGIN - box_x
    base.bullet_list(slide, box_x, top + 0.02, box_w, 1.86, [
        ("图例", "红折线=正在用 A*，青箭头=看得见、直接冲；左上读数=几只怪看得见你，左下=每帧耗时。"),
        ("左：全部 A*", "6 只怪每帧各算一次：360 次/秒 → 6.3ms/帧，标尺吃掉三分之一预算。"),
        ("右：视线 + A*", "墙后 6 只全看不见、只能算 A*；绕出墙尾那只一看见就换箭头：7 次/秒 → 0.1ms/帧。"),
        ("算式", "6 只 × 60 帧 × 1.05ms ≈ 6.3ms；右边每帧最多 2 条 × 1.05ms ≈ 0.1ms —— 差 50 倍。"),
    ], size=10, gap=6)
    base.code_panel(slide, box_x, top + 2.22, box_w, 1.44, [
        "# 视线算法：沿线段每半格采样，撞到不可走格就算被挡",
        "def has_line(self, start, end):",
        "    for point in sample_line(start, end, step=self.cell * 0.5):",
        "        if self.blocked_at(point):",
        "            return False",
        "    return True",
        "",
        "# 用它的地方：看得见直接冲，看不见才进 A*",
    ], title="视线（line of sight）", size=8.4)
    footer(slide, "常量：NAV_REPLAN_TOKENS 2 / NAV_REPLAN_INTERVAL 0.40s；耗时按实测 1.05ms/次换算")
    notes(slide, "（约 25 秒）角色站在墙后不动，六只怪在墙的另一边，开局六条视线全被挡住。"
                 "两边都只能算 A*：左边永远算、每帧每一只都算（360 次/秒、6.3 毫秒）；"
                 "右边只在看不见的时候算。怪一路绕下来，绕过墙尾的第一只先看见角色，"
                 "它的画法立刻从红色折线变成青色箭头，接着第二只、第三只 —— 左上角的 LOS 0/6 一路涨到 6/6，"
                 "重算次数掉到 7 次/秒、0.1 毫秒，差 50 倍。最后六只全部贴到角色身上。"
                 "视线算法就是沿线段每半格采样，撞到不可走格就算被挡。")


def p_evo4(prs, bg):
    evolution_page(
        prs, bg, "07 / 子弹也要预判", "怪能追上了，子弹却打不准",
        "怪已经能贴到脸上了，可玩家这边的子弹打不中横移的怪——弹速一慢就全落空。",
        [
            "# 提前量：用位置差分估目标速度，再迭代解飞行时间",
            "velocity = (enemy.position - previous).normalize() * enemy.speed",
            "flight = distance / projectile_speed",
            "for _ in range(2):      # 迭代两次就收敛",
            "    aim = enemy.position + velocity * flight",
            "    flight = (aim - origin).length() / projectile_speed",
            "",
            "# 注意：方向必须从「枪口」算起，不是从玩家中心",
        ],
        "同一把慢弹枪 2.5 秒内：关提前量 0 命中，开提前量 2 命中（左半 / 右半对照）。",
        "「弹速慢的时候瞄准当前位置一定打空」——建议用位置差分估速度、迭代两次解飞行时间；"
        "另外提醒弹体要从武器模块的枪口起算，否则近距离会整体横移一个轨道半径。",
        "DEMO ④", "左：关提前量（0 命中）　右：开提前量（2 命中）",
        "金色圈 = 预判落点",
        "（约 20 秒）第四步：追得到之后要打得准。左边关掉提前量一发不中，右边开了预判 2.5 秒命中两次。"
                 "关键是迭代解飞行时间，而且方向要从枪口算起。")


def p_evo5(prs, bg):
    evolution_page(
        prs, bg, "08 / 多武器怎么分目标", "四把武器会抢同一个目标",
        "武器都能自动索敌了，但四把枪会一起砸最近那只，剩下三只在旁边白打你。",
        [
            "candidates = [e for e in enemies if 在射程内]",
            "free = [e for e in candidates if id(e) not in claimed]",
            "pool = free or candidates        # 别的槽已锁的先排除",
            "if preferred_target_id >= 0:",
            "    pool = 标记目标优先",
            "enemy = min(pool, key=到玩家距离平方)",
            "aim_point = self._lead_target(muzzle, enemy)",
        ],
        "四个槽位在同一帧里各锁一个不同目标（图里四种颜色的枪口→目标虚线）。",
        "「让武器自己避让」——建议加一个 claimed 集合：每个槽锁定后把目标 id 记进去，"
        "后面的槽优先挑没被占的；玩家手动标记的目标永远最高优先级。",
        "DEMO ⑤", "左：不避让（3 个目标）　右：去重（4 个目标）",
        "每个槽位一种颜色的枪口→目标虚线",
        "（约 15 秒）第五步：四把枪抢同一个目标。加一个 claimed 集合，锁过的目标后面的槽就不碰了，"
                 "所以四个槽能同时打四只。")


def p_evo6(prs, bg):
    evolution_page(
        prs, bg, "09 / 演化 ⑥", "第六步：最近的怪躲在柱子后面",
        "去重之后又出新问题：武器专挑最近的那只，可它正躲在柱子后面，子弹全打在柱子上。",
        [
            "# 视线优先：先挑「打得到」的，再挑最近的",
            "pool = self._prefer_clear_line(pool, player_position)",
            "enemy = min(pool, key=到玩家距离平方)",
            "",
            "# _prefer_clear_line：有直线通畅的目标就只在这些里挑",
            "clear = [e for e in pool if 到 e 的直线不被障碍挡住]",
            "return clear or pool",
        ],
        "被柱子挡住的怪更近（红线 + 叉），武器却锁了看得见的那只（青线）——不再白射。",
        "「加一层『视线优先』的过滤」——建议在按距离排序之前，先把「直线被障碍挡住」的目标剔除；"
        "只有全部都被挡住时才回退到原列表，避免一只怪都打不到。",
        "DEMO ⑥", "左：只按距离（锁被挡的）　右：视线优先（锁看得见的）",
        "武器宁可打远一点的那只，也不把子弹喂给柱子",
        "（约 15 秒）第六步：最近的怪躲在柱子后面。加了一层视线过滤：先挑打得到的，再挑最近的。"
                 "画面里红线那只更近，但子弹会喂给柱子，所以武器锁了青色那只。")


def p_evo7(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "09 / 特殊怪", "特殊怪有自己的走法",
                           subtitle="同一套「朝哪走 + 什么时候出手」的骨架，不同职责的怪换参数就长出不同威胁。")
    base.code_panel(slide, MARGIN, top + 0.14, LEFT_COL_W, 1.95, [
        "# 冲刺兵：出手瞬间锁方向（和子弹的预判同一个思路）",
        "aim = player.position - self.position",
        "self.dash_velocity = aim.normalize() * CHARGER_DASH_SPEED",
        "",
        "# 远程类：太近就往后撤，保持标注射程",
        "if self.kind in KITER_KINDS and distance < KITER_PREFERRED_RANGE:",
        "    direction = -direction",
        "",
        "# 跳跃兵：先预锁落点，再跳劈过去",
        "self.dash_velocity = direction.normalize() * 112",
    ], title="同样的骨架，不同的走法", size=9.0)
    base.bullet_list(slide, MARGIN, top + 2.14, LEFT_COL_W, 1.55, [
        ("远战不贴脸", "远程类保持 118px，退到射程边缘开火；以前它们贴在玩家身上放预警，读不出来。"),
        ("近战靠冲刺", "蓄力 0.30s → 按出手瞬间的位置冲 145px，冲刺期间只吃 25% 击退，冲完 3 秒恢复。"),
        ("跳跃兵预锁落点", "跳之前把落点画在地上，玩家能提前走开——「可躲」比「跳得快」重要。"),
    ], size=10, gap=6)
    demo(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.02, "DEMO ⑦",
         "冲刺兵 / 远程炮兵 / 跳跃兵 三种走法同屏",
         media="demo/specials.gif")
    ai_note(slide, MARGIN, 5.74, CONTENT_W, "AI 当时的建议：",
            "「远程怪不该和近战一样贴脸」——建议给远程类加一条『太近就后撤』的规则，"
            "距离阈值直接取它自己的射击射程；冲刺兵则复用子弹那套『出手瞬间采样一次』的思路。")
    footer(slide, '常量：KITER_PREFERRED_RANGE 118 / CHARGER_DASH_SPEED 320 / ENEMY_WINDUP[charger] 0.30')
    notes(slide, "（约 20 秒）最后一步：特殊怪有自己的走法。远程类太近会往后撤，保持 118 像素；"
                 "冲刺兵在出手瞬间锁方向；跳跃兵先定落点再跳。同一套骨架，换参数就是新的威胁。")


def p_end(prs, bg):
    slide = add_slide(prs, bg)
    top = base.title_block(slide, "10 / 结尾", "走到哪一步了")
    base.bullet_list(slide, MARGIN, top + 0.10, CONTENT_W, 2.20, [
        ("现在能玩", "第 1 间打到最终首领，七类房间、三件神装、三段首领机制。"),
        ("这条演化线", "追击 → 会动的目标 → 绕柱 A* → 视线优先与预算 → 预判 → 目标选择，"
                  "每一步都有 demo 与用例（tests/test_nav.py 13 条）。"),
        ("下一步", "内容量（敌人招式组合与房间事件）、手感（逐把武器调）、高难房的信息密度。"),
    ], size=13, gap=15)
    base.panel(slide, MARGIN, top + 2.45, CONTENT_W, 0.86, fill=CODE_BG)
    box = base.textbox(slide, MARGIN + 0.26, top + 2.60, CONTENT_W - 0.52, 0.60)
    base.paragraph(box.text_frame, [("一句话：", GOLD, True),
                                    ("这不是原型——完整局内循环、可复现的资产与演示管线、"
                                     "和能证明它没坏的测试。", TEXT, False)],
                   size=13, first=True, space_after=0, line=1.2)
    footer(slide, "附加材料：加长版 28 页（每个系统一页 + 代码 + demo）与 16 段演示片段")
    notes(slide, "（约 10 秒）收尾：能完整玩一局，寻路这条线从直线追击一路演化到今天；"
                 "下一步是内容量、手感、可读性。")


PAGES = [p_cover, p_what, p_showcase, p_astar, p_why, p_evo2, p_evo3,
         p_evo4, p_evo5, p_evo7, p_end]


def _check_media(prs) -> list[str]:
    """防止「页面拿到别的页面该用的片子」：每段内嵌 GIF 必须来自本文件的 DEMO_MEDIA。"""
    import hashlib
    from pathlib import Path as _Path

    allowed = set()
    for path in DEMO_MEDIA.values():
        file = _Path(path)
        if file.is_file():
            allowed.add(hashlib.md5(file.read_bytes()).hexdigest())
    problems = []
    for index, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if shape.shape_type != 13:
                continue
            if shape.image.content_type != "image/gif":
                continue
            digest = hashlib.md5(shape.image.blob).hexdigest()
            if digest not in allowed:
                problems.append(f"第 {index} 页的内嵌 GIF 不在 DEMO_MEDIA 里（很可能是别的页面该用的片子）")
    return problems


def build() -> Path:
    backgrounds = base.build_backgrounds()
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    _state["total"] = len(PAGES)
    for builder in PAGES:
        builder(prs, backgrounds)
    base._state["total"] = _state["total"]
    _issues.extend(base.audit(prs))
    _issues.extend(_check_media(prs))
    out_dir = base.OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / OUT_NAME
    try:
        prs.save(path)
    except PermissionError:
        alt = path.with_name(path.stem + "_new" + path.suffix)
        prs.save(alt)
        print(f"（原文件被占用，已改存到 {alt.name}）")
        return alt
    return path


def main() -> int:
    path = build()
    size = path.stat().st_size / 1024 / 1024
    print(f"已生成：{path}（{size:.2f} MB，{_state['total']} 页）")
    if _issues:
        print(f"版面检查：{len(_issues)} 条")
        for item in _issues:
            print("  -", item)
        return 1
    print("版面检查：通过（无溢出、无重叠、不压页脚）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
