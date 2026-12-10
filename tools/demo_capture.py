"""演示用 GIF 录制：把游戏在无头模式下跑出来，逐帧截取再合成 GIF。

用途见 `demo/`：每段 GIF 只证明一件事，状态由脚本强制摆好（固定随机种子），
不加速、不剪辑、不拼贴 —— 播出来的每一帧都是游戏真实的渲染结果。

用法：
    .\\.venv-dev\\Scripts\\python.exe tools\\demo_capture.py core_loop

产物：
    demo/<scene>.gif     （480×270 → 2 倍最近邻放大，适合贴进 PPT）
    demo/<scene>/f000.png …（原始帧，便于复查或重剪）
"""

from __future__ import annotations

import math
import random
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((320, 180))

from riftcore.app import (  # noqa: E402
    ENEMY_WINDUP,
    HAZARD_AREA_THEMES,
    AutoWeapon,
    Enemy,
    GameApp,
    GameConfig,
)

ENEMY_WINDUP_CHARGER = ENEMY_WINDUP["charger"]
from riftcore.nav import NavCache  # noqa: E402
from riftcore.route import RoomKind  # noqa: E402

DEMO_DIR = ROOT / "demo"
# 每段 GIF 底部压一条字幕（PPT 里不用再解释，观众一眼知道这段在证明什么）
CAPTION_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)
CAPTURE_FPS = 60        # 录制帧率（游戏的固定步长）
FPS = CAPTURE_FPS
OUT_FPS = 25.0          # GIF 默认帧率：40ms/帧是 10ms 的整数倍，播放速度与游戏一致
SCALE = 2               # 480×270 → 960×540


class ScriptedKeys:
    """可编排的按键状态：片段里说「这一帧按住 D」，游戏就会真的往右走。"""

    def __init__(self) -> None:
        self.down: set[int] = set()

    def __getitem__(self, key: int) -> bool:
        return key in self.down


def boot_app(room_number: int = 3, area: int = 1,
             keep_spawner: bool = False,
             clear_obstacles: bool = True) -> tuple[GameApp, ScriptedKeys]:
    """起一个已经进到战斗房的实例（和测试里的 battle_app 同一套引导）。"""
    random.seed(20261110)
    keys = ScriptedKeys()
    pygame.key.get_pressed = lambda: keys  # type: ignore[assignment]
    save_dir = Path(tempfile.mkdtemp(prefix="riftcore-demo-"))
    app = GameApp(GameConfig(save_dir=save_dir))
    app.initialize()
    app._title_selection = 0
    app._confirm_title()
    index = next(i for i, node in enumerate(app._route.nodes) if node.kind is RoomKind.BATTLE)
    app._route.index = index
    app._route.current.area = area
    app._room_number = room_number
    # 必须走游戏正常的进房流程（建新布局 + 清空上一关的交互台 + 按区域换主题地砖 +
    # 把玩家放到安全出生点）。之前直接调 _prepare_battle_room，漏掉了这些：
    # 如果这局的第一个节点是奖励房，四个奖励台子就会残留在战斗房里
    # （试玩时被抓到的「图二用了奖励房的地图」就是这个）。
    app._prepare_current_route_room()
    app._close_room_panel()
    app._room_cleared = False
    if app._stations:
        raise SystemExit(f"演示房残留交互台：{[s['kind'] for s in app._stations]}")
    if keep_spawner:
        # 真实游玩：保留游戏自己的刷怪节奏（一波一波刷），不手动摆怪
        app._enemies = []
    else:
        app._enemies_to_spawn = 0    # 演示用：手动摆怪，清掉就是清场
        app._spawn_timer = 9999
        app._enemies = []
    # 演示房默认去掉随机障碍：脚本走位容易被墙角卡住，看着像人物僵硬。
    # 但「随机走位」的场景保留真实障碍（走位控制器自己会绕开），地图才像真在玩。
    if clear_obstacles:
        app._room.obstacles = ()
    return app, keys


def equip(app: GameApp, weapon_ids: list[str]) -> None:
    for slot, weapon_id in enumerate(weapon_ids[:4]):
        if weapon_id:
            app._install_weapon(slot, weapon_id)


def grow_enemy(app: GameApp, kind: str, offset: tuple[float, float],
               health: float = 40.0) -> Enemy:
    enemy = Enemy(x=app._player.x + offset[0], y=app._player.y + offset[1],
                  health=health, radius=8, speed=40.0, kind=kind)
    app._enemies.append(enemy)
    return enemy


def capture(app: GameApp, keys: ScriptedKeys, script: list[tuple[int, set[int]]],
            out_dir: Path, every: int = 4,
            watch: dict[str, Any] | None = None,
            before_frame: Any = None,
            controller: Any = None,
            max_frames: int | None = None,
            stop_when: Any = None,
            warmup: int = 0,
            overlay: Any = None,
            after_frame: Any = None) -> tuple[list[Path], dict[str, int]]:
    """按脚本跑帧并截图。script 是 [(持续帧数, 这一段的按键集合), …]。

    watch 是 {名字: 判定函数}：某个条件第一次成立时，把它落在「第几个保存帧」
    记进 marks，字幕就能用真实事件时间点，而不是我拍脑袋写的帧号。
    """
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: list[Path] = []
    marks: dict[str, int] = {}
    watchers = dict(watch or {})
    frame_index = 0
    saved = 0
    # 预热：进房后游戏有「安静一小段才开刷」的保护期，直接录开头就是空房间。
    # 这里先空跑若干帧（照常喂按键、照常渲染），让画面从「怪已经压上来」开始。
    for _ in range(max(0, warmup)):
        if controller is not None:
            # 预热帧用 -1 喊一声：控制器本身照常走位，但统计（同屏数/轨迹）从这里开始不算
            keys.down = set(controller(-1))
        if before_frame is not None:
            before_frame()
        app._update(1 / FPS)
        app._render()
        frame_index += 1
    if controller is not None:
        script = [(max_frames or 600, set())]
    for duration, held in script:
        keys.down = set(held)
        for _ in range(duration):
            if controller is not None:
                keys.down = set(controller(frame_index - warmup))
            if before_frame is not None:
                before_frame()
            app._update(1 / FPS)
            app._render()
            if after_frame is not None:
                after_frame()
            if overlay is not None:
                # 讲解用叠加层（速度箭头 / 预判点 / 锁定线）：画在游戏画布上，
                # 属于「讲课时画的辅助线」，不是游戏内 HUD，PPT 上会注明。
                overlay(app._canvas, app)
            if frame_index % every == 0:
                path = out_dir / f"f{saved:03d}.png"
                pygame.image.save(app._canvas, path)
                frames.append(path)
                for name, predicate in list(watchers.items()):
                    try:
                        fired = bool(predicate())
                    except Exception:      # noqa: BLE001 - 演示脚本不能因为探针崩掉
                        fired = False
                    if fired:
                        marks[name] = saved
                        del watchers[name]
                saved += 1
            frame_index += 1
            if stop_when is not None and stop_when():
                break
            if controller is not None and max_frames and frame_index >= max_frames:
                break
        if stop_when is not None and stop_when():
            break
        if controller is not None and max_frames and frame_index >= max_frames:
            break
    keys.down = set()
    return frames, marks


def _caption_font(size: int):
    from PIL import ImageFont

    for candidate in CAPTION_FONT_CANDIDATES:
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def to_gif(frames: list[Path], out_path: Path,
           captions: list[tuple[int, str]] | None = None,
           fps: float = OUT_FPS, colors: int = 48,
           source_fps: float = CAPTURE_FPS) -> tuple[int, int]:
    """合成 GIF：最近邻放大 + 按帧段切换字幕 + 调色板量化。

    captions 是 [(起始帧, 字幕文本), …]：同一段 GIF 里可以换字幕，
    比如先写「① 普通走位」再写「② 突然闪避」，观众才分得清两个动作。
    """
    from PIL import Image, ImageDraw

    caption_spans = captions or []

    def caption_at(index: int) -> str:
        text = ""
        for start, value in caption_spans:
            if index >= start:
                text = value
        return text

    # 逐帧 60fps 录制，按真实时间重采样到目标帧率。
    # GIF 的帧延迟只能是 10ms 的整数倍，30fps 存不下（33ms→会被压成 30ms，整段快 10%），
    # 所以默认输出 25fps（40ms 精确），播放速度与游戏完全一致。
    if abs(source_fps - fps) > 1e-6:
        step = source_fps / fps
        count = int(len(frames) / step)
        frames = [frames[min(len(frames) - 1, round(i * step))] for i in range(count)]

    images = []
    for frame_index, path in enumerate(frames):
        image = Image.open(path).convert("RGB")
        scaled = image.resize((image.width * SCALE, image.height * SCALE),
                             Image.NEAREST)
        caption = caption_at(frame_index)
        if caption:
            bar_height = 34
            canvas = Image.new("RGB", (scaled.width, scaled.height + bar_height),
                               (14, 18, 26))
            canvas.paste(scaled, (0, 0))
            draw = ImageDraw.Draw(canvas)
            draw.line([(0, scaled.height), (canvas.width, scaled.height)], (70, 90, 110))
            font = _caption_font(20)
            draw.text((14, scaled.height + 7), caption, fill=(226, 236, 248), font=font)
            scaled = canvas
        images.append(scaled)
    if not images:
        raise SystemExit("没有捕获到帧")
    # 统一调色板（全局单一 palette）：像素风本来就色少，用一张调色板 + 关掉抖动，
    # 既不掉画质又把体积压下来；每帧各自量化反而会变大（GIF 要为每帧存局部调色板）。
    reference = images[len(images) // 2].quantize(colors=colors, method=Image.MEDIANCUT,
                                                  dither=Image.NONE)
    palette_images = [image.quantize(palette=reference, dither=Image.NONE)
                      for image in images]
    first, rest = palette_images[0], palette_images[1:]
    first.save(out_path, save_all=True, append_images=rest,
               duration=round(1000 / fps), loop=0, optimize=True,
               disposal=2)
    # 同步导出一份动画 WebP：同样的画面，体积通常只有 GIF 的 1/3，播放更顺
    webp_path = out_path.with_suffix(".webp")
    try:
        images[0].save(webp_path, save_all=True, append_images=images[1:],
                       duration=round(1000 / fps), loop=0, quality=82, method=4)
    except OSError:
        pass
    return images[0].size


# ---------------------------------------------------------------- 走位控制器

class WanderController:
    """像真人在房里游走：随机换目标点、绕开障碍和敌人、偶尔随机方向闪避。

    用户口径：「角色不要只会固定转圈，走的随机一点」。所以目标点是每帧现算的，
    不是「每 14 帧换一个斜向」那种固定轨道：

    - 走到一个随机目标点就换下一个（目标点不会落在障碍里，也不会贴着敌人）；
    - 有敌人时一半概率往「离最近敌人远一点」的方向走，看起来像在拉距离；
    - 20 帧内几乎没位移就判定卡住，立刻换点，不会顶着墙抖；
    - 每 1.2–2.6 秒随机闪避一次，方向随机（不是永远往同一侧闪）；
    - 清场后先等传送门开完，再朝房间中央走过去进门。
    """

    DODGE_HOLD = 6          # 闪避连按几帧方向键（1 帧按 Space 触发）
    WAYPOINT_REACH = 10.0   # 距离目标点这么近就算到了
    KEY_STEP = 5.0          # 轴向死区：差这么点就不用按方向键

    def __init__(self, app: GameApp, seed: int = 7, keep_away: float = 46.0) -> None:
        self.app = app
        self.rng = random.Random(seed)
        self.keep_away = keep_away
        self.target: pygame.Vector2 | None = None
        self.detour: pygame.Vector2 | None = None
        self.dodge_left = 0
        self.dodge_cd = self.rng.randint(60, 130)
        self.dodge_keys: set[int] = set()
        self.stuck_check = pygame.Vector2(app._player.x, app._player.y)
        self.stuck_frames = 0

    # ---- 目标点 -------------------------------------------------------
    def _line_clear(self, start: pygame.Vector2, end: pygame.Vector2) -> bool:
        """走直线过去会不会撞墙：撞墙的目标点不要，否则人物会贴着障碍蹭（看着僵硬）。"""
        obstacles = self.app._room.obstacles
        if not obstacles:
            return True
        span = start.distance_to(end)
        steps = max(2, int(span / 6))
        for index in range(1, steps + 1):
            point = start.lerp(end, index / steps)
            if any(obstacle.inflate(10, 10).collidepoint(point) for obstacle in obstacles):
                return False
        return True

    def _pick_target(self) -> pygame.Vector2:
        bounds = self.app._room.bounds.inflate(-52, -52)
        obstacles = list(self.app._room.obstacles)
        player = pygame.Vector2(self.app._player.x, self.app._player.y)
        for _ in range(28):
            point = pygame.Vector2(self.rng.uniform(bounds.left, bounds.right),
                                   self.rng.uniform(bounds.top, bounds.bottom))
            if point.distance_to(player) < 40:
                continue
            if any(obstacle.inflate(16, 16).collidepoint(point) for obstacle in obstacles):
                continue
            if any(pygame.Vector2(enemy.x, enemy.y).distance_to(point) < self.keep_away
                   for enemy in self.app._enemies):
                continue
            if not self._line_clear(player, point):
                continue
            return point
        return pygame.Vector2(bounds.center)

    def _nav_keys(self, goal: pygame.Vector2) -> set[int]:
        """走向某个点：直线被障碍挡住就随机挑一个「两边都通」的绕行点。"""
        app = self.app
        player = pygame.Vector2(app._player.x, app._player.y)
        if self.detour is not None and player.distance_to(self.detour) > 8:
            return self._keys_toward(self.detour)
        self.detour = None
        if self._line_clear(player, goal):
            return self._keys_toward(goal)
        bounds = app._room.bounds.inflate(-40, -40)
        for _ in range(40):
            point = pygame.Vector2(self.rng.uniform(bounds.left, bounds.right),
                                   self.rng.uniform(bounds.top, bounds.bottom))
            if point.distance_to(player) < 24:
                continue
            if self._line_clear(player, point) and self._line_clear(point, goal):
                self.detour = point
                return self._keys_toward(point)
        return self._keys_toward(goal)

    def _keys_toward(self, point: pygame.Vector2) -> set[int]:
        player = pygame.Vector2(self.app._player.x, self.app._player.y)
        delta = point - player
        keys: set[int] = set()
        if delta.x < -self.KEY_STEP:
            keys.add(pygame.K_a)
        elif delta.x > self.KEY_STEP:
            keys.add(pygame.K_d)
        if delta.y < -self.KEY_STEP:
            keys.add(pygame.K_w)
        elif delta.y > self.KEY_STEP:
            keys.add(pygame.K_s)
        return keys

    # ---- 每帧决策 -----------------------------------------------------
    def __call__(self, frame: int) -> set[int]:
        app = self.app
        player = pygame.Vector2(app._player.x, app._player.y)
        if app._room_cleared:
            # 收尾：等开门动画走完，再走进房间中央的传送门（中间有柱子就绕一下）
            if app._portal_anim > 0:
                return set()
            return self._nav_keys(pygame.Vector2(app._room.exit_rect.center))

        # 卡住检测：20 帧几乎没动就换目标点（障碍拐角、墙角都会触发）
        self.stuck_frames += 1
        if self.stuck_frames >= 20:
            if self.stuck_check.distance_to(player) < 3.0:
                self.target = None
            self.stuck_check = pygame.Vector2(player)
            self.stuck_frames = 0

        # 闪避：到点就随机挑一个方向横向闪，闪的这几帧按住方向键
        if self.dodge_left > 0:
            self.dodge_left -= 1
            held = set(self.dodge_keys)
            if self.dodge_left == self.DODGE_HOLD - 1:
                held.add(pygame.K_SPACE)
            return held
        self.dodge_cd -= 1
        if self.dodge_cd <= 0 and app._enemies:
            self.dodge_left = self.DODGE_HOLD
            self.dodge_cd = self.rng.randint(70, 155)
            pair = self.rng.choice(((pygame.K_d, pygame.K_w), (pygame.K_w, pygame.K_a),
                                    (pygame.K_a, pygame.K_s), (pygame.K_s, pygame.K_d),
                                    (pygame.K_w, pygame.K_d), (pygame.K_s, pygame.K_a)))
            self.dodge_keys = set(pair)
            self.target = None            # 闪完重新挑目标
            return set(pair) | {pygame.K_SPACE}

        if self.target is None or player.distance_to(self.target) < self.WAYPOINT_REACH:
            self.target = self._pick_target()
        return self._keys_toward(self.target)


# ---------------------------------------------------------------- 场景脚本

def scene_core_loop() -> tuple[list[Path], int]:
    """① 核心循环：真实游玩 —— 游戏自己刷怪（多波次），玩家随机走位。

    用户口径：要「最真实的游玩场景」，所以
    - 用游戏自己的刷怪节奏（一波接一波）与真实房间布局（障碍保留），不手动摆怪；
    - 玩家走位**随机**（见 WanderController：随机目标点 + 随机方向闪避 + 卡住就换点），
      不是绕固定圈；
    - 打光这一房 → 传送门在房间中央开启 → 走过去自动进下一间。

    时长不是问题（讲的时候边讲边放），所以这里用第 6 间的真实刷怪参数
    （同屏上限 11，出生间隔 0.45s），只把总预算压到 18 只，别把讲稿拖太长。
    """
    app, keys = boot_app(room_number=6, keep_spawner=True, clear_obstacles=False)
    equip(app, ["ember_chain", "magstorm_sower", "delay_thunder_ring"])
    # 演示用「中后期成型的 build」：敌人血量按 0.32 折算，一房打得完但不会一枪一个
    app._enemy_health_scale = 0.32
    # 18 只、同屏上限沿用游戏真实值（11），刷怪间隔不变，中间自然分成几波
    app._total_enemies = 18
    app._enemies_to_spawn = 18
    state = {"cleared_at": -1, "frame": 0, "loot_at": -1}
    wander = WanderController(app, seed=11)

    def controller(frame: int) -> set[int]:
        if frame >= 0:
            # 统计口径：观众要看「多怪 + 多波次」，所以每帧记一次同屏数量与累计出场数
            state["peak"] = max(state.get("peak", 0), len(app._enemies))
            if frame % 30 == 0:
                state.setdefault("timeline", []).append((frame, len(app._enemies)))
            state["seen"] = max(state.get("seen", 0),
                                app._total_enemies - app._enemies_to_spawn)
            player = pygame.Vector2(app._player.x, app._player.y)
            state.setdefault("path", []).append((player.x, player.y))
        return wander(frame)

    def stop_when() -> bool:
        """收尾：进门后的「本关结算」面板出现 → 再停 0.67s 让观众看清，然后收工。

        静帧停留不会撑大 GIF：编码器会把连续相同的帧合并成一帧长延时。
        """
        state["frame"] += 1
        if app._room_cleared and state["cleared_at"] < 0:
            state["cleared_at"] = state["frame"]
        if app._loot_panel:
            if state.get("loot_at", -1) < 0:
                state["loot_at"] = state["frame"]
            return state["frame"] - state["loot_at"] > 40
        return state["frame"] >= 2400

    frames, marks = capture(
        app, keys, [], DEMO_DIR / "core_loop", every=1,
        watch={"cleared": lambda: app._room_cleared},
        controller=controller, max_frames=2400, stop_when=stop_when, warmup=120,
    )
    if not app._room_cleared:
        raise SystemExit(f"core_loop 没有清场（剩余 {len(app._enemies)} 只），请放宽 max_frames")
    clear_at = marks.get("cleared", len(frames) // 2)
    # 走位统计：证明「全程在走」不是摆拍（清场后等开门、进结算面板的静止段不算）
    path = state.get("path", [])
    speeds = [pygame.Vector2(a).distance_to(pygame.Vector2(b)) * 60
              for a, b in zip(path, path[1:])][:clear_at]
    still_ratio = (sum(1 for v in speeds if v < 6) / len(speeds)) if speeds else 1.0
    print(f"  core_loop：第 {clear_at} 帧清场（{clear_at / 60:.1f}s），共 {len(frames)} 帧；"
          f"累计出场 {state.get('seen', 0)} 只，同屏最多 {state.get('peak', 0)} 只；"
          f"战斗段平均移速 {sum(speeds) / max(1, len(speeds)):.0f} px/s，"
          f"几乎不动(<6px/s) 的帧占比 {still_ratio:.0%}")
    timeline = " ".join(f"{frame/60:.1f}→{count}"
                        for frame, count in state.get("timeline", []))
    print(f"  同屏怪数随时间（秒→只数，每 0.5s 采一次）：{timeline}")
    # 走位覆盖：把房间切成 6×6 格，看战斗段踩过几格（绕固定圈只会踩到一圈）
    bounds = app._room.bounds
    cells = {(int((x - bounds.left) / bounds.width * 6),
              int((y - bounds.top) / bounds.height * 6))
             for x, y in path[:clear_at]}
    print(f"  走位覆盖：36 格中踩过 {len(cells)} 格")
    return frames, clear_at


def scene_readability() -> tuple[list[Path], int]:
    """② 威胁可读性：普通走位 → 冲锋兵蓄力 → **侧向**闪避，让冲锋从身边穿过去。

    用户反馈全采纳：
    - 闪避往**侧面**躲（向上），不是往后退；
    - 冲锋兵被钉在正右方同一条水平线上，冲刺必须真的穿过玩家原位；
    - 逐帧录制 + 24fps 播放（2.5 倍慢动作）；
    - **不压任何字幕**，画面干净。
    节奏用帧计数器显式编排，避免「蓄力/闪避/冲刺」三件事互相抢时间。
    """
    app, keys = boot_app(room_number=6)
    equip(app, ["rune_sword", "repeater_crossbow"])
    home = (88.0, 0.0)
    charger = grow_enemy(app, "charger", home, health=1400)
    clock = {"frame": 0, "released": False}

    def stage() -> None:
        """前 36 帧钉住冲锋兵并压住它的冷却；第 36 帧放开，蓄力准时开始。"""
        clock["frame"] += 1
        if not clock["released"]:
            charger.x = app._player.x + home[0]
            charger.y = app._player.y
            charger.facing = pygame.Vector2(-1, 0)
            if clock["frame"] >= 36:
                charger.attack_cooldown = 0.0
                clock["released"] = True
            else:
                charger.attack_cooldown = 0.6
                charger.attack_windup = 0.0
                charger.dash_active = False

    script = [
        (16, {pygame.K_d}),                    # ① 向右普通走位（0.27s）
        (16, {pygame.K_a}),                    # ① 向左普通走位（0.27s）
        (16, set()),                           # 停下：冲锋兵开始蓄力（预警线亮起）
        (8, {pygame.K_SPACE, pygame.K_w}),     # ② 侧向闪避：爆发位移 + 残影 + 无敌帧
        (16, {pygame.K_w}),                    # 顺势再上移一点
        (40, set()),                           # 停下：看冲锋从原位穿过去
    ]
    frames, marks = capture(
        app, keys, script, DEMO_DIR / "readability", every=1,
        watch={"dash": lambda: charger.dash_active},
        before_frame=stage,
    )
    dash_at = marks.get("dash", len(frames) // 2)
    print(f"  readability：第 {dash_at} 帧开始冲刺，共 {len(frames)} 帧（逐帧录制）")
    return frames, dash_at


def scene_nav_detour() -> tuple[list[Path], int]:
    """③ 绕柱子：一堆柱子在中间挡路，怪物自己找路绕过来。

    这是新做的网格寻路（src/riftcore/nav.py）的第一段演示：
    - 玩家站着不动，中间是一道挡路的墙、只留一个缺口；
    - 怪物从左侧出发，先直线靠近，被墙挡住后沿 A* 路径绕到缺口再压过来；
    - 全程关掉玩家武器（_slot_weapon_ids 清空），画面里只有「走位」这一件事。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]      # 关掉自动开火：只展示寻路
    bounds = app._room.bounds
    wall_x = bounds.centerx - 40
    # 一整道竖墙，只在靠近顶部留一个 48px 的门洞：
    # 玩家和怪物几乎同高，所以怪物必须先爬到门洞、横穿、再压下来 —— 绕行一眼能看见。
    app._room.obstacles = (
        pygame.Rect(wall_x, bounds.top, 14, 24),
        pygame.Rect(wall_x, bounds.top + 72, 14, bounds.height - 80),
    )
    app._player.x = bounds.right - 56
    app._player.y = bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery + 26, health=99999, radius=7,
                  speed=62, kind="beetle")
    app._enemies = [enemy]
    start = pygame.Vector2(enemy.x, enemy.y)
    gap_top = bounds.top + 24                  # 门洞上下沿（墙的两段之间）
    gap_bottom = bounds.top + 72
    state = {"frames": 0, "reached": -1, "walk": 0.0,
             "last": pygame.Vector2(enemy.x, enemy.y),
             "cross_y": None, "max_dev": 0.0}

    def controller(frame: int) -> set[int]:
        here = pygame.Vector2(enemy.x, enemy.y)
        state["walk"] += state["last"].distance_to(here)
        state["last"] = here
        # 绕行证据①：穿过墙那一列时的 y，必须落在门洞里
        if state["cross_y"] is None and here.x >= wall_x + 14:
            state["cross_y"] = here.y
        # 绕行证据②：整段轨迹偏离「起点→玩家」这条直线的最大距离
        start_to_player = pygame.Vector2(app._player.x, app._player.y) - start
        if start_to_player.length_squared() > 1e-6:
            offset = here - start
            # 点到直线的垂距
            projection = start_to_player.normalize().dot(offset)
            perpendicular = offset - start_to_player.normalize() * projection
            state["max_dev"] = max(state["max_dev"], perpendicular.length())
        return set()                               # 玩家全程不动

    def stop_when() -> bool:
        state["frames"] += 1
        if state["reached"] < 0 and enemy.position.distance_to(
                pygame.Vector2(app._player.x, app._player.y)) < 18:
            state["reached"] = state["frames"]
        return state["reached"] > 0 and state["frames"] - state["reached"] > 60

    frames, _marks = capture(
        app, keys, [], DEMO_DIR / "nav_detour", every=1,
        controller=controller, max_frames=1200, stop_when=stop_when,
    )
    if state["reached"] < 0:
        raise SystemExit("nav_detour 没有绕过来（怪物没走到玩家身边），不出片")
    straight = start.distance_to(pygame.Vector2(app._player.x, app._player.y))
    cross_y = state["cross_y"]
    print(f"  nav_detour：第 {state['reached']} 帧（{state['reached'] / 60:.1f}s）贴到玩家，"
          f"共 {len(frames)} 帧；穿过墙时 y={cross_y:.0f}（门洞 {gap_top:.0f}–{gap_bottom:.0f}），"
          f"偏离直线最远 {state['max_dev']:.0f}px，实际走了 {state['walk']:.0f}px（直线 {straight:.0f}px）")
    if cross_y is None or not gap_top - 6 <= cross_y <= gap_bottom + 6:
        raise SystemExit(f"nav_detour 不是从门洞过去的（穿过墙时 y={cross_y}），说明寻路没生效，不出片")
    if state["max_dev"] < 45:
        raise SystemExit(f"nav_detour 绕行幅度太小（偏离直线只有 {state['max_dev']:.0f}px），不出片")
    return frames, state["reached"]


# ---------------------------------------------------------------- 讲解叠加层
#
# 这几段 demo 会在画面上叠一层「讲解用辅助线」：速度箭头、预判落点、锁定线。
# 它不是游戏内 HUD（游戏里没有这些），PPT 上会写明是讲课时画的；
# 游戏画面本身仍然逐帧真实渲染，没有一处是画上去冒充的。

OVERLAY_CYAN = (110, 226, 200)
OVERLAY_GOLD = (242, 193, 78)
OVERLAY_PINK = (244, 91, 206)
OVERLAY_DIM = (96, 116, 138)
OVERLAY_BLUE = (150, 200, 255)


def _arrow(surface, start, end, color, width: int = 2, head: int = 5) -> None:
    pygame.draw.line(surface, color, start, end, width)
    direction = pygame.Vector2(end) - pygame.Vector2(start)
    if direction.length_squared() <= 1e-6:
        return
    direction = direction.normalize()
    left = pygame.Vector2(end) - direction * head + direction.rotate(140) * head * 0.7
    right = pygame.Vector2(end) - direction * head + direction.rotate(-140) * head * 0.7
    pygame.draw.polygon(surface, color, [end, (left.x, left.y), (right.x, right.y)])


def _dashed_line(surface, start, end, color, width: int = 1, dash: int = 5) -> None:
    start = pygame.Vector2(start)
    end = pygame.Vector2(end)
    span = end - start
    length = span.length()
    if length < 1e-6:
        return
    direction = span.normalize()
    step = 0.0
    while step < length:
        head = start + direction * step
        tail = start + direction * min(length, step + dash)
        pygame.draw.line(surface, color, (head.x, head.y), (tail.x, tail.y), width)
        step += dash * 2


def _ring(surface, center, radius: int, color, width: int = 1) -> None:
    pygame.draw.circle(surface, color, (round(center[0]), round(center[1])), radius, width)


def _plate(surface, topleft, lines, width: int) -> None:
    """读数小面板：深色底 + 两行字，压在游戏画面上也看得清。"""
    font = _overlay_font()
    rect = pygame.Rect(topleft[0], topleft[1], width, 6 + 13 * len(lines))
    pygame.draw.rect(surface, (12, 16, 24), rect)
    pygame.draw.rect(surface, (58, 72, 92), rect, 1)
    for index, (text, colour) in enumerate(lines):
        surface.blit(font.render(text, True, colour), (rect.x + 5, rect.y + 2 + index * 13))


def _cross(surface, center, size: int, color) -> None:
    x, y = round(center[0]), round(center[1])
    pygame.draw.line(surface, color, (x - size, y), (x + size, y), 1)
    pygame.draw.line(surface, color, (x, y - size), (x, y + size), 1)


# ---------------------------------------------------------------- 场景：直线追击

def scene_chase_basic() -> tuple[list[Path], int]:
    """① 最简追击：一只怪朝站着的玩家直线走。

    叠加层只画两样：怪物当前的速度方向（箭头）+ 它与玩家的连线，
    用来讲「方向 = 目标位置 − 自己位置」这一行。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.right - 70, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery - 10, health=99999, radius=7,
                  speed=78, kind="beetle")
    app._enemies = [enemy]
    state = {"frames": 0, "close": -1}

    def overlay(surface, _app) -> None:
        player = pygame.Vector2(_app._player.x, _app._player.y)
        here = pygame.Vector2(enemy.x, enemy.y)
        _dashed_line(surface, (here.x, here.y), (player.x, player.y), OVERLAY_DIM)
        facing = player - here
        if facing.length_squared() > 1e-6:
            facing = facing.normalize()
            step = enemy.speed * 0.55
            _arrow(surface, (here.x, here.y),
                   (here.x + facing.x * step, here.y + facing.y * step), OVERLAY_CYAN)
        _ring(surface, (player.x, player.y), 12, OVERLAY_GOLD)

    def stop_when() -> bool:
        state["frames"] += 1
        distance = enemy.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
        if state["close"] < 0 and distance < 18:
            state["close"] = state["frames"]
        return state["close"] > 0 and state["frames"] - state["close"] > 30

    frames, _marks = capture(app, keys, [], DEMO_DIR / "chase_basic", every=1,
                             controller=lambda frame: set(), stop_when=stop_when,
                             max_frames=900, overlay=overlay)
    if state["close"] < 0:
        raise SystemExit("chase_basic 怪物没走到玩家身边，不出片")
    print(f"  chase_basic：第 {state['close']} 帧（{state['close'] / 60:.1f}s）贴上玩家，"
          f"共 {len(frames)} 帧")
    return frames, state["close"]


# ---------------------------------------------------------------- 场景：四把武器锁定

def _weapon_targets(app):
    """收集「每把已装武器正在锁谁」，给锁定线用。"""
    by_id = {id(enemy): enemy for enemy in app._enemies}
    pairs = []
    for slot, weapon in enumerate(app._slot_weapons):
        if not app._slot_weapon_ids[slot]:
            continue
        target = None
        for target_id in weapon.last_target_ids:
            enemy = by_id.get(target_id)
            if enemy is not None and enemy.health > 0:
                target = enemy
                break
        if target is not None:
            pairs.append((slot, weapon, target))
    return pairs


def scene_lock_targets() -> tuple[list[Path], int]:
    """⑤ 锁定：四把武器各锁不同目标。

    叠加层：每个槽位一种颜色的「枪口→目标」虚线 + 目标十字。
    武器只在真正开火的那一帧才写 last_target_ids，所以这里缓存「最近一次锁到的目标」，
    让连线一直连得住，看着才像「它正瞄着谁」。
    """
    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"])
    app._slot_weapon_ids = ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"]
    # 四把枪同步射速：这样它们在同一帧里一起选目标，才能真正看到
    # 「claimed 去重」的效果（否则各打各的，缓存下来会都指向最近那只）
    for weapon in app._slot_weapons:
        weapon.interval = 0.9
        weapon.cooldown = 0.0
        weapon.attack_timer = 0.0
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 40
    spots = [(-100, -70), (6, -88), (100, -64), (-122, 4), (120, 8)]
    app._enemies = [
        Enemy(app._player.x + dx, app._player.y + dy, health=999999, radius=8,
              speed=4, kind="beetle") for dx, dy in spots
    ]
    colors = {0: OVERLAY_CYAN, 1: OVERLAY_GOLD, 2: OVERLAY_PINK, 3: OVERLAY_BLUE}
    locked: dict[int, Any] = {}
    state = {"best": 0}

    def overlay(surface, _app) -> None:
        for slot, weapon, target in _weapon_targets(_app):
            locked[slot] = target
        state["best"] = max(state["best"], len({id(t) for t in locked.values()}))
        for slot, target in locked.items():
            weapon = _app._slot_weapons[slot]
            origin = weapon.muzzle_position
            if origin.length_squared() <= 1e-6 or target.health <= 0:
                continue
            color = colors.get(slot, OVERLAY_CYAN)
            _dashed_line(surface, (origin.x, origin.y), (target.x, target.y), color, dash=4)
            _cross(surface, (target.x, target.y), 5, color)

    frames, _marks = capture(app, keys, [(180, set())], DEMO_DIR / "lock_targets",
                             every=1, controller=lambda frame: set(), overlay=overlay,
                             max_frames=180)
    if len(locked) < 3 or state["best"] < 3:
        raise SystemExit(f"lock_targets 只锁到 {len(locked)} 把 / 最多 {state['best']} 个不同目标，不出片")
    print(f"  lock_targets：{len(locked)} 把武器同时上锁，最多同时锁 {state['best']} 个不同目标，"
          f"共 {len(frames)} 帧")
    return frames, 0


# ---------------------------------------------------------------- 场景：提前量对照

def _lead_run(lead_on: bool, out_name: str) -> tuple[list[Path], float, int]:
    """慢弹打横移靶：lead_on=False 时把提前量关掉（直接瞄当前位置）。"""
    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow"])
    # 只留一把枪：开局自带的另外两把槽位清掉，否则四把一起开火看不出差别
    app._slot_weapon_ids = ["repeater_crossbow", "", "", ""]
    weapon = app._slot_weapons[0]
    weapon.projectile_speed = 105.0      # 故意用慢弹，提前量的差别才看得见
    weapon.interval = 0.85
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery
    # 靶子绕玩家以 0.9 rad/s 横移 ⇒ 切向速度 ≈ 97 px/s；
    # 这里把 enemy.speed 设成同一个值，_lead_target() 才会真的去算提前量
    # （它按 enemy.speed 估速，speed=0 会直接跳过预判）。
    enemy = Enemy(app._player.x + 108, app._player.y, health=99999, radius=8,
                  speed=0.9 * 108, kind="beetle")
    app._enemies = [enemy]
    start_health = enemy.health
    hits = {"count": 0, "last": enemy.health}
    original = AutoWeapon._lead_target
    clock = {"frame": 0}

    def no_lead(self, origin, target_enemy):
        return target_enemy.position.copy()

    def before_frame() -> None:
        # 靶子绕玩家做圆周横移（脚本摆的靶：只为了制造「横向移动」这个条件）
        angle = 0.9 * (clock["frame"] / 60.0)
        enemy.x = app._player.x + math.cos(angle) * 108
        enemy.y = app._player.y + math.sin(angle) * 108
        clock["frame"] += 1
        if enemy.health < hits["last"] - 0.5:
            hits["count"] += 1
            hits["last"] = enemy.health

    def overlay(surface, _app) -> None:
        if not lead_on:
            return
        origin = weapon.muzzle_position
        if origin.length_squared() <= 1e-6:
            return
        aim = original(weapon, origin, enemy)
        _dashed_line(surface, (origin.x, origin.y), (enemy.x, enemy.y), OVERLAY_DIM, dash=4)
        _ring(surface, (aim.x, aim.y), 6, OVERLAY_GOLD, 2)
        _cross(surface, (enemy.x, enemy.y), 4, OVERLAY_CYAN)

    AutoWeapon._lead_target = original if lead_on else no_lead
    try:
        frames, _marks = capture(app, keys, [(250, set())], DEMO_DIR / out_name, every=1,
                                 before_frame=before_frame, controller=lambda frame: set(),
                                 overlay=overlay, max_frames=250)
    finally:
        AutoWeapon._lead_target = original
    return frames, start_health - enemy.health, hits["count"]


def _compose_side_by_side(left_dir: Path, right_dir: Path, out_dir: Path) -> list[Path]:
    """两段同长度录制左右拼成一张，中间留 2px 分隔线。"""
    from PIL import Image

    left = sorted(left_dir.glob("f*.png"))
    right = sorted(right_dir.glob("f*.png"))
    count = min(len(left), len(right))
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index in range(count):
        with Image.open(left[index]).convert("RGB") as a:
            with Image.open(right[index]).convert("RGB") as b:
                canvas = Image.new("RGB", (a.width * 2 + 2, a.height), (16, 20, 26))
                canvas.paste(a, (0, 0))
                canvas.paste(b, (a.width + 2, 0))
        path = out_dir / f"f{index:03d}.png"
        canvas.save(path)
        paths.append(path)
    return paths


def scene_lead_contrast() -> tuple[list[Path], int]:
    """④ 提前量对照：左「不预判」右「预判」，同一把慢弹枪、同一个横移靶。"""
    _off_frames, off_dealt, off_hits = _lead_run(False, "lead_off_tmp")
    _on_frames, on_dealt, on_hits = _lead_run(True, "lead_on_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "lead_off_tmp", DEMO_DIR / "lead_on_tmp",
                                  DEMO_DIR / "lead_contrast")
    print(f"  lead_contrast：关提前量 {off_hits} 中 / {off_dealt:.0f} 伤害；"
          f"开提前量 {on_hits} 中 / {on_dealt:.0f} 伤害；共 {len(frames)} 帧")
    if on_hits <= off_hits:
        raise SystemExit("lead_contrast 对照不成立（开提前量没有更准），不出片")
    for temp in ("lead_off_tmp", "lead_on_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    return frames, 0


# ---------------------------------------------------------------- 场景：场地危害

def scene_hazard_bite() -> tuple[list[Path], int]:
    """⑩ 场地危害：站在岩浆裂池里不动 → 亮起 → 掉血。"""
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    spot = pygame.Vector2(bounds.centerx + 24, bounds.centery + 10)
    name, color = HAZARD_AREA_THEMES[1]
    app._terrain_hazards = [{
        "name": name, "color": color, "position": spot,
        "rect": app._hazard_tile_rect(spot),
        "phase": "idle", "timer": 0.35, "hit_cooldown": 0.0, "cycle": 0, "age": 0.0,
    }]
    app._player.x, app._player.y = spot.x, spot.y
    health_before = app._player.health
    state = {"frames": 0, "hurt": -1}

    def stop_when() -> bool:
        state["frames"] += 1
        if state["hurt"] < 0 and app._player.health < health_before - 0.01:
            state["hurt"] = state["frames"]
        return state["hurt"] > 0 and state["frames"] - state["hurt"] > 90

    frames, _marks = capture(app, keys, [], DEMO_DIR / "hazard_bite", every=1,
                             controller=lambda frame: set(), stop_when=stop_when,
                             max_frames=900)
    lost = health_before - app._player.health
    if lost <= 0:
        raise SystemExit("hazard_bite 玩家没掉血，说明危害没生效，不出片")
    print(f"  hazard_bite：第 {state['hurt']} 帧开始掉血，累计掉 {lost:.1f} 血，"
          f"共 {len(frames)} 帧")
    return frames, state["hurt"]


# ---------------------------------------------------------------- 场景：会动的目标

def scene_chase_moving() -> tuple[list[Path], int]:
    """② 目标在动：玩家一直走，怪跟着；冲锋兵照样「出手瞬间锁一次方向」。

    叠加层：每只追兵的速度箭头（青色）；冲锋出手时在它锁定的位置画金圈 ——
    玩家已经走开了，圈留在原地，这就是「锁的是当时的位置」。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    centre = pygame.Vector2(bounds.centerx, bounds.centery)
    app._player.x, app._player.y = centre.x, centre.y + 70
    followers = [
        Enemy(centre.x - 170, centre.y - 70, health=99999, radius=7, speed=58, kind="beetle"),
        Enemy(centre.x + 170, centre.y - 50, health=99999, radius=7, speed=54, kind="beetle"),
        Enemy(centre.x - 40, centre.y - 118, health=99999, radius=8, speed=60, kind="spider"),
    ]
    # 冲锋兵站在玩家圆周轨迹的圆心附近：它的冲刺方向 ≈ 半径方向，
    # 而玩家一直在切向走 —— 出手瞬间锁的位置很快就「不在那条线上了」。
    charger = Enemy(centre.x, centre.y + 18, health=99999, radius=8, speed=52,
                    kind="charger")
    charger.attack_cooldown = 2.0
    app._enemies = followers + [charger]
    state = {"frames": 0, "locked": None, "dash": -1, "from": pygame.Vector2()}

    def controller(frame: int) -> set[int]:
        # 玩家一直沿圆周走：半径 62、角速度 1.0 rad/s ⇒ 切向 ≈62px/s
        angle = 1.15 * (frame / 60.0)
        target = pygame.Vector2(centre.x + math.cos(angle) * 70,
                                centre.y + math.sin(angle) * 70)
        delta = target - pygame.Vector2(app._player.x, app._player.y)
        held: set[int] = set()
        if delta.x < -3:
            held.add(pygame.K_a)
        elif delta.x > 3:
            held.add(pygame.K_d)
        if delta.y < -3:
            held.add(pygame.K_w)
        elif delta.y > 3:
            held.add(pygame.K_s)
        return held

    def before_frame() -> None:
        state["frames"] += 1
        if state["dash"] < 0 and charger.dash_active:
            state["dash"] = state["frames"]
            state["locked"] = pygame.Vector2(app._player.x, app._player.y)
            state["from"] = pygame.Vector2(charger.x, charger.y)

    def overlay(surface, _app) -> None:
        player = pygame.Vector2(_app._player.x, _app._player.y)
        for enemy in followers:
            here = pygame.Vector2(enemy.x, enemy.y)
            facing = player - here
            if facing.length_squared() > 1e-6 and enemy.health > 0:
                facing = facing.normalize()
                _arrow(surface, (here.x, here.y),
                       (here.x + facing.x * enemy.speed * 0.5,
                        here.y + facing.y * enemy.speed * 0.5), OVERLAY_CYAN)
        _ring(surface, (player.x, player.y), 12, OVERLAY_GOLD)
        if state["locked"] is not None:
            point = state["locked"]
            _ring(surface, (point.x, point.y), 9, OVERLAY_GOLD, 2)
            _cross(surface, (point.x, point.y), 5, OVERLAY_GOLD)

    def stop_when() -> bool:
        if state["dash"] < 0:
            return False
        return state["frames"] - state["dash"] > 42

    frames, _marks = capture(app, keys, [], DEMO_DIR / "chase_moving", every=1,
                             before_frame=before_frame, controller=controller,
                             overlay=overlay, stop_when=stop_when, max_frames=900)
    if state["locked"] is None:
        raise SystemExit("chase_moving 冲锋兵没有发动冲刺，不出片")
    player_now = pygame.Vector2(app._player.x, app._player.y)
    offset = state["locked"].distance_to(player_now)
    # 几何证据：冲锋线（出手点 → 锁定点）到玩家此刻位置的垂距，就是「冲空了多少」
    line_dir = state["locked"] - state["from"]
    perpendicular = (abs((player_now - state["from"]).cross(line_dir))
                     / max(1e-6, line_dir.length()))
    if perpendicular < 14:
        raise SystemExit(f"chase_moving 冲锋没有明显冲空（垂距只有 {perpendicular:.1f}px），不出片")
    print(f"  chase_moving：第 {state['dash']} 帧出手，锁定点与玩家现位差 {offset:.0f}px，"
          f"冲锋线到玩家的垂距 {perpendicular:.0f}px（半径和 ≈14px），共 {len(frames)} 帧")
    return frames, state["dash"]


# ---------------------------------------------------------------- 场景：视线优先

def scene_los_switch() -> tuple[list[Path], int]:
    """视线优先：看得见就直线追，被柱子挡住才走 A*；一看见立刻切回来。

    叠加层：玩家到怪物的连线（通 = 青色虚线，被挡 = 暗红虚线），怪物身上标当前状态。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    pillar = pygame.Rect(bounds.centerx - 12, bounds.centery - 46, 24, 92)
    app._room.obstacles = (pillar,)
    app._player.x, app._player.y = bounds.centerx + 96, bounds.centery + 46
    enemy = Enemy(bounds.left + 34, bounds.centery + 46, health=999999, radius=7,
                  speed=54, kind="beetle")
    app._enemies = [enemy]
    state = {"frames": 0, "blocked_frames": 0, "clear_frames": 0, "switch_at": -1}
    # 第 90 帧起玩家走到柱子正下方：视线重新打开，怪物应当立刻改回直线追
    moved = {"done": False}

    def before_frame() -> None:
        state["frames"] += 1
        if not moved["done"] and state["frames"] >= 120:
            app._player.y = bounds.bottom - 34
            app._player.x = bounds.centerx + 20
            moved["done"] = True
        grid = app._nav.grid(7)
        blocked = not grid.has_line(enemy.position,
                                    pygame.Vector2(app._player.x, app._player.y))
        if blocked:
            state["blocked_frames"] += 1
        elif moved["done"]:
            state["clear_frames"] += 1
            if state["switch_at"] < 0:
                state["switch_at"] = state["frames"]

    def overlay(surface, _app) -> None:
        player = pygame.Vector2(_app._player.x, _app._player.y)
        here = pygame.Vector2(enemy.x, enemy.y)
        grid = _app._nav.grid(7)
        clear = grid.has_line(here, player)
        _dashed_line(surface, (here.x, here.y), (player.x, player.y),
                     OVERLAY_CYAN if clear else (150, 70, 80), dash=4)
        _ring(surface, (player.x, player.y), 11, OVERLAY_GOLD)
        if not clear and enemy.nav_path:
            _cross(surface, enemy.nav_path[0], 5, OVERLAY_CYAN)

    def stop_when() -> bool:
        return state["switch_at"] > 0 and state["frames"] - state["switch_at"] > 45

    frames, _marks = capture(app, keys, [], DEMO_DIR / "los_switch", every=1,
                             before_frame=before_frame, controller=lambda frame: set(),
                             overlay=overlay, stop_when=stop_when, max_frames=60 * 12)
    if state["switch_at"] < 0:
        raise SystemExit("los_switch 视线一直没打开，不出片")
    if state["blocked_frames"] < 60:
        raise SystemExit(f"los_switch 视线被挡的帧太少（{state['blocked_frames']}），不出片")
    print(f"  los_switch：前 {state['blocked_frames']} 帧视线被挡（走 A*），"
          f"第 {state['switch_at']} 帧视线打开后改回直线追，共 {len(frames)} 帧")
    return frames, state["switch_at"]


# ---------------------------------------------------------------- 场景：视线换目标

def scene_lock_los() -> tuple[list[Path], int]:
    """四把武器不只挑「最近」：柱子后面的先不打，改打看得见的那只。

    叠加层：绿线 = 当前锁定的目标；暗红线 = 被柱子挡住、更近但不打的怪。
    """
    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow"])
    app._slot_weapon_ids = ["repeater_crossbow", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx - 40, bounds.centery
    pillar = pygame.Rect(bounds.centerx + 26, bounds.centery - 40, 22, 80)
    app._room.obstacles = (pillar,)
    hidden = Enemy(bounds.centerx + 96, bounds.centery, health=999999, radius=8,
                   speed=0, kind="beetle")          # 藏在柱子后面（更近）
    visible = Enemy(bounds.centerx - 6, bounds.top + 46, health=999999, radius=8,
                    speed=0, kind="beetle")        # 看得见（更远）
    app._enemies = [hidden, visible]
    weapon = app._slot_weapons[0]
    state = {"frames": 0, "locked_visible": 0, "locked_hidden": 0, "targets": {}}

    def before_frame() -> None:
        state["frames"] += 1
        for slot, weapon_now, target in _weapon_targets(app):
            state["targets"][slot] = target
            if target is visible:
                state["locked_visible"] += 1
            elif target is hidden:
                state["locked_hidden"] += 1

    def overlay(surface, _app) -> None:
        player = pygame.Vector2(_app._player.x, _app._player.y)
        # 被柱子挡住、更近但不打的那只：红线 + 叉
        _dashed_line(surface, (player.x, player.y), (hidden.x, hidden.y), (150, 70, 80), dash=4)
        _cross(surface, (hidden.x, hidden.y), 7, (190, 90, 100))
        for slot, target in state["targets"].items():
            origin = _app._slot_weapons[slot].muzzle_position
            if origin.length_squared() <= 1e-6:
                continue
            color = OVERLAY_CYAN if target is visible else (150, 70, 80)
            _dashed_line(surface, (origin.x, origin.y), (target.x, target.y), color, dash=4)
            _cross(surface, (target.x, target.y), 6, color)

    frames, _marks = capture(app, keys, [(180, set())], DEMO_DIR / "lock_los", every=1,
                             before_frame=before_frame, controller=lambda frame: set(),
                             overlay=overlay, max_frames=180)
    if state["locked_visible"] <= state["locked_hidden"]:
        raise SystemExit(f"lock_los 没有体现「视线优先」（锁定可见 {state['locked_visible']} 帧 / "
                         f"锁定被挡 {state['locked_hidden']} 帧），不出片")
    print(f"  lock_los：锁定看得见的目标 {state['locked_visible']} 帧 / "
          f"锁定被柱子挡住的 {state['locked_hidden']} 帧，共 {len(frames)} 帧")
    return frames, 0


# ---------------------------------------------------------------- 场景：贴脸出膛点

# ---------------------------------------------------------------- 场景：导电连锁

def scene_chain_lightning() -> tuple[list[Path], int]:
    """⑧ 导电连锁：一发命中后电流跳到最近的邻居，伤害每跳递减。

    怪摆成一条松散的链（首尾相隔 200px 左右），一次命中能看到 2–3 跳；
    放两轮，观众才看得清「谁来电、跳给谁」。
    """
    app, keys = boot_app(room_number=6)
    equip(app, ["coil_cannon"])
    app._slot_weapon_ids = ["coil_cannon", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.left + 46, bounds.centery
    cluster_x, cluster_y = app._player.x + 120, app._player.y
    offsets = [(0, 0), (36, -18), (34, 22), (-4, 40), (70, 6),
               (104, -14), (100, 26), (140, 4)]
    app._enemies = [
        Enemy(cluster_x + dx, cluster_y + dy, health=999999, radius=8, speed=0, kind="beetle")
        for dx, dy in offsets
    ]
    app._item_effects["chain_hit"] = 1
    app._effect_cooldowns["chain_hit"] = 0.0
    # 让连锁更容易连着触发：命中后立刻刷新冷却（这是演示用的加速，正常是 0.8s 一次）
    state = {"frames": 0, "rounds": 0, "links": [], "first": -1, "last_round": -999}
    previous = {id(enemy): enemy.health for enemy in app._enemies}

    def before_frame() -> None:
        state["frames"] += 1
        app._effect_cooldowns["chain_hit"] = 0.0
        hurt = []
        for enemy in app._enemies:
            key = id(enemy)
            if enemy.health < previous.get(key, enemy.health) - 0.5:
                hurt.append(enemy)
            previous[key] = enemy.health
        if len(hurt) >= 2:
            if state["first"] < 0:
                state["first"] = state["frames"]
            # 一轮连锁 = 一串同一帧掉血的怪，按掉血顺序连成折线
            if state["frames"] - state["last_round"] > 6:
                state["rounds"] += 1
                state["links"].append([(enemy.x, enemy.y) for enemy in hurt])
                state["last_round"] = state["frames"]
                if len(state["links"]) > 2:
                    del state["links"][:-2]
            else:
                state["links"][-1] = [(enemy.x, enemy.y) for enemy in hurt]

    def overlay(surface, _app) -> None:
        for chain in state["links"]:
            for index in range(len(chain) - 1):
                _dashed_line(surface, chain[index], chain[index + 1], OVERLAY_CYAN, dash=3)

    def stop_when() -> bool:
        if state["rounds"] < 3:
            return False
        return state["frames"] - state["last_round"] > 50

    frames, _marks = capture(app, keys, [], DEMO_DIR / "chain_lightning", every=1,
                             before_frame=before_frame, controller=lambda frame: set(),
                             overlay=overlay, stop_when=stop_when, max_frames=8 * 60)
    if state["rounds"] < 3:
        raise SystemExit(f"chain_lightning 只触发了 {state['rounds']} 轮连锁，不出片")
    if len(state["links"][0]) < 2:
        raise SystemExit("chain_lightning 电弧链上不足 2 个目标，不出片")
    print(f"  chain_lightning：{state['rounds']} 轮连锁，共 {len(state['links'])} 条电弧链，"
          f"共 {len(frames)} 帧")
    return frames, state["first"]


# ---------------------------------------------------------------- 场景：元素地面换相

def scene_element_swap() -> tuple[list[Path], int]:
    """⑨ 元素地面：弹体穿过雷元素地面 → 改属性 → 打出去的伤害换色。"""
    from riftcore.app import ElementalGround

    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow"])
    app._slot_weapon_ids = ["repeater_crossbow", "", "", ""]
    app._slot_weapons[0].cooldown = 1.0     # 先让观众看清地面，再开第一枪
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx - 110, bounds.centery
    target = Enemy(app._player.x + 190, app._player.y, health=99999, radius=9,
                   speed=0, kind="beetle")
    app._enemies = [target]
    ground = ElementalGround(position=pygame.Vector2(app._player.x + 96, app._player.y),
                             element="lightning", time_left=60.0)
    ground.radius = 26
    app._elemental_grounds = [ground]
    # 换相是道具触发的（提案 §13.8.2）：carve_rune = 任何弹都换，void_lens = 只换法术弹。
    # 这里给 carve_rune（element_swap_generic），所以物理弹也会换相。
    app._item_effects["element_swap_generic"] = 1
    state = {"frames": 0, "swap": -1}

    def before_frame() -> None:
        state["frames"] += 1
        ground.time_left = 60.0          # 这段要一直看得见地面
        if state["swap"] < 0 and any(getattr(p, "element_swapped", False)
                                     for p in app._projectiles):
            state["swap"] = state["frames"]

    def overlay(surface, _app) -> None:
        _ring(surface, (ground.position.x, ground.position.y), 30, OVERLAY_CYAN)
        if state["swap"] > 0:
            _cross(surface, (ground.position.x, ground.position.y), 7, OVERLAY_GOLD)

    def stop_when() -> bool:
        return state["swap"] > 0 and state["frames"] - state["swap"] > 85

    frames, _marks = capture(app, keys, [], DEMO_DIR / "element_swap", every=1,
                             before_frame=before_frame, controller=lambda frame: set(),
                             overlay=overlay, stop_when=stop_when, max_frames=600)
    if state["swap"] < 0:
        raise SystemExit("element_swap 弹体没有换相（没穿过元素地面），不出片")
    print(f"  element_swap：第 {state['swap']} 帧弹体换相，共 {len(frames)} 帧")
    return frames, state["swap"]


# ---------------------------------------------------------------- 场景：镜面反射

def scene_mirror_reflect() -> tuple[list[Path], int]:
    """⑪ 镜面反射：敌弹撞镜墙 → 原路弹回去打敌人自己。"""
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 60
    panel = pygame.Rect(0, 0, 40, 8)
    panel.center = (bounds.centerx, bounds.centery)
    app._mirror_bastion_panels = [{"rect": panel, "flash": 0.0}]
    shooter = Enemy(bounds.centerx, bounds.centery - 96, health=99999, radius=8,
                    speed=0, kind="pyromancer")
    app._enemies = [shooter]
    state = {"frames": 0, "reflect": -1}

    def before_frame() -> None:
        state["frames"] += 1
        if state["reflect"] < 0 and any(float(p.get("flash", 0.0)) > 0
                                       for p in app._mirror_bastion_panels):
            state["reflect"] = state["frames"]

    def stop_when() -> bool:
        return state["reflect"] > 0 and state["frames"] - state["reflect"] > 75

    frames, _marks = capture(app, keys, [], DEMO_DIR / "mirror_reflect", every=1,
                             before_frame=before_frame, controller=lambda frame: set(),
                             stop_when=stop_when, max_frames=900)
    if state["reflect"] < 0:
        raise SystemExit("mirror_reflect 镜墙没有被敌弹打中，不出片")
    print(f"  mirror_reflect：第 {state['reflect']} 帧镜墙反弹，共 {len(frames)} 帧")
    return frames, state["reflect"]


# ---------------------------------------------------------------- 场景：首领三阶段

def scene_boss_phases() -> tuple[list[Path], int]:
    """⑫ 首领三阶段：血量压过 66% / 33% 两道线，机制依次亮起。"""
    from riftcore.route import RoomKind

    app, keys = boot_app(room_number=12)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.bottom - 46
    boss = Enemy(bounds.centerx, bounds.top + 60, health=3800.0, radius=14, speed=44,
                 kind="brute", is_boss=True,
                 boss_sprite=app._pick_boss_sprite(RoomKind.FINAL_BOSS))
    app._enemies = [boss]
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    total = boss.max_health
    state = {"frames": 0, "phases": set(), "sector": False, "node": False}

    def before_frame() -> None:
        state["frames"] += 1
        # 按时间压血线：3s → 62%，6.5s → 28%（不靠玩家输出，节奏固定）
        seconds = state["frames"] / 60.0
        ratio = 0.28 if seconds >= 6.5 else (0.62 if seconds >= 3.0 else 1.0)
        boss.health = total * ratio
        state["phases"].add(boss.boss_phase)
        if boss.safe_sector_timer > 0:
            state["sector"] = True
        if boss.element_node_timer > 0:
            state["node"] = True

    frames, _marks = capture(app, keys, [(9 * 60, set())], DEMO_DIR / "boss_phases",
                             every=1, before_frame=before_frame,
                             controller=lambda frame: set(), max_frames=9 * 60)
    if len(state["phases"]) < 3:
        raise SystemExit(f"boss_phases 只走到阶段 {sorted(state['phases'])}，不出片")
    print(f"  boss_phases：三个阶段都出现（{sorted(state['phases'])}），"
          f"安全扇区 {state['sector']} / 元素节点 {state['node']}，共 {len(frames)} 帧")
    return frames, 0


# ---------------------------------------------------------------- 场景：首领整场

def scene_boss_fight() -> tuple[list[Path], int]:
    """⑮ 首领整场：满血打到零血，三段机制全走一遍（不剪辑）。

    要点（上一版被指出的问题，逐条修）：
    - 玩家不能站角落，否则首领被顶到边界卡住 → 玩家用 WanderController 在场上游走；
    - 首领血条只在「首领房」显示 → 把当前节点改成 FINAL_BOSS；
    - 阶段切换现在有冲击环 + 震屏 + 提示条（app.py 新增 PHASE_FLASH_TIME 过场）；
    - 时长拉到 20 秒左右，三个阶段各留出足够时间。
    """
    from riftcore.route import RoomKind

    app, keys = boot_app(room_number=12)
    app._route.current.kind = RoomKind.FINAL_BOSS      # 血条按房型显示
    equip(app, ["ember_chain", "magstorm_sower", "delay_thunder_ring", "coil_cannon"])
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 20
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    boss = Enemy(bounds.centerx, bounds.top + 70, health=3800.0, radius=14, speed=44,
                 kind="brute", is_boss=True,
                 boss_sprite=app._pick_boss_sprite(RoomKind.FINAL_BOSS))
    app._enemies = [boss]
    boss.health = boss.max_health = boss.health * 0.30   # 演示用：一场 15–18 秒
    wander = WanderController(app, seed=23)
    state = {"frames": 0, "phases": set(), "dead": -1, "flashes": 0,
             "last_phase": boss.boss_phase}

    def before_frame() -> None:
        state["frames"] += 1
        state["phases"].add(boss.boss_phase)
        if boss.boss_phase != state["last_phase"]:
            state["flashes"] += 1
            state["last_phase"] = boss.boss_phase
        if state["dead"] < 0 and (boss.health <= 0 or boss not in app._enemies):
            state["dead"] = state["frames"]

    def stop_when() -> bool:
        return state["dead"] > 0 and state["frames"] - state["dead"] > 50

    frames, _marks = capture(app, keys, [], DEMO_DIR / "boss_fight", every=1,
                             before_frame=before_frame,
                             controller=lambda frame: wander(frame),
                             stop_when=stop_when, max_frames=60 * 45)
    if state["dead"] < 0:
        raise SystemExit("boss_fight 没打死首领，不出片")
    if len(state["phases"]) < 3:
        raise SystemExit(f"boss_fight 只走到阶段 {sorted(state['phases'])}，不出片")
    if state["flashes"] < 2:
        raise SystemExit(f"boss_fight 阶段过场只触发了 {state['flashes']} 次，不出片")
    print(f"  boss_fight：第 {state['dead']} 帧（{state['dead'] / 60:.1f}s）击杀，"
          f"走过阶段 {sorted(state['phases'])}，阶段过场 {state['flashes']} 次，"
          f"共 {len(frames)} 帧")
    return frames, state["dead"]


# ---------------------------------------------------------------- 场景：首领战（含小怪与神装）

def scene_boss_battle() -> tuple[list[Path], int]:
    """⑯ 演出用首领战：首领 + 小怪潮 + 神装 + 场地危害 + 一堆道具同时在场。

    这一段不讲道理，只负责「把战斗里的东西全摆出来」：
    - 首领：血量拉高、出手间隔压到最短（并让它保持高攻速的节奏），三阶段全走；
    - 小怪：刷怪器开满，同屏上限 12；
    - 场地：三块岩浆裂池在场上轮流开合，玩家踩进去会掉血；
    - 道具：导电连锁 / 命中爆炸 / 炮台 / 镜墙 / 盾菇孢子 全部挂上，画面里能看见它们的产物；
    - 神装：苍穹裁决（远程）自动发动。
    """
    from riftcore.route import RoomKind

    app, keys = boot_app(room_number=12, keep_spawner=True)
    app._route.current.kind = RoomKind.FINAL_BOSS      # 首领血条按房型显示
    equip(app, ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"])
    # 小怪潮：预算 40、同屏 12（真实房型预算是 39 / 14，这里略收一点）
    app._total_enemies = 40
    app._enemies_to_spawn = 40
    app._alive_limit = 7
    # 道具：把「有产物可见」的几件全挂上，然后让游戏自己部署召唤物
    for key in ("chain_hit", "explode_on_hit", "burn_on_hit", "slow_on_hit",
                "room_turret", "twin_tower", "rune_tower", "stationary_sentry",
                "mirror_bastion", "shield_spore", "heal_spore", "orbit_shard",
                "crawling_mine", "decoy"):
        app._item_effects[key] = 1
    app._deploy_room_summons()
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 20
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    # 场地危害：三块岩浆池铺在玩家会经过的环带上
    name, color = HAZARD_AREA_THEMES[1]
    app._terrain_hazards = []
    for offset in ((-96, 34), (96, 34)):
        spot = pygame.Vector2(bounds.centerx + offset[0], bounds.centery + offset[1])
        app._terrain_hazards.append({
            "name": name, "color": color, "position": spot,
            "rect": app._hazard_tile_rect(spot),
            "phase": "idle", "timer": 0.4, "hit_cooldown": 0.0, "cycle": 0, "age": 0.0,
        })
    boss = Enemy(bounds.centerx, bounds.top + 70, health=3800.0, radius=14, speed=52,
                 kind="brute", is_boss=True,
                 boss_sprite=app._pick_boss_sprite(RoomKind.FINAL_BOSS))
    app._enemies = [boss]
    boss.health = boss.max_health = boss.health * 0.40   # 演出用：一场 22 秒左右
    # 神装：苍穹裁决（远程流派）——材料给齐，让它自己组装
    special_name = "苍穹裁决"
    for material in app._special_specs[special_name].materials:
        app._special_materials.add(material)
    app._special_equipment[special_name]["assembled"] = True
    app._special_equipment[special_name]["cooldown"] = 1.0
    # 元素地面：场上铺两块（火 / 雷），弹体穿过会换相，敌人踩上去会附着
    from riftcore.app import ElementalGround
    app._elemental_grounds = [
        ElementalGround(position=pygame.Vector2(bounds.centerx, bounds.centery - 96),
                        element="lightning", time_left=999.0),
    ]
    for ground in app._elemental_grounds:
        ground.radius = 24
    wander = WanderController(app, seed=31)
    state = {"frames": 0, "phases": set(), "casts": 0, "cooldown": 1.0,
             "max_mobs": 0, "attacks": 0, "last_state": boss.boss_state,
             "terrain_hits": 0, "hurt_frames": 0,
             "previous_health": app._player.health}

    def before_frame() -> None:
        state["frames"] += 1
        state["phases"].add(boss.boss_phase)
        mobs_now = len([e for e in app._enemies if not e.is_boss])
        state["max_mobs"] = max(state["max_mobs"], mobs_now)
        # 三个阶段都要有小怪：预算吃空就补，并把每阶段的同屏峰值记下来
        if app._enemies_to_spawn < 5:
            app._enemies_to_spawn = 5
            app._total_enemies = max(app._total_enemies, app._enemies_to_spawn)
        for ground in app._elemental_grounds:
            ground.time_left = 999.0
        state.setdefault("mobs_by_phase", {})
        state["mobs_by_phase"][boss.boss_phase] = max(
            state["mobs_by_phase"].get(boss.boss_phase, 0), mobs_now)
        # 弹幕不要糊屏：1.25 倍足够看出「一直在打」
        app._enemy_attack_rate = 1.25
        for enemy in app._enemies:
            enemy.attack_rate = 1.25
        cooldown = float(app._special_equipment[special_name]["cooldown"])
        if cooldown > state["cooldown"] + 10:
            state["casts"] += 1
        state["cooldown"] = cooldown
        if cooldown > 14.0:                     # 演出用：神装约 14 秒一次（正常 84 秒）
            app._special_equipment[special_name]["cooldown"] = 14.0
            state["cooldown"] = 14.0
        # 首领出招节奏：把两次出手之间的等待压短，让它一直在出手
        # 出手更密，但保留「走位 → 蓄力 → 出手」的节奏，不要把它钉在原地
        if boss.boss_state == "stalk" and boss.boss_timer > 0.40:
            boss.boss_timer = 0.40
        if boss.boss_state == "recover" and boss.boss_windup > 0.18:
            boss.boss_windup = 0.18
        if boss.boss_state == "windup" and boss.boss_windup > 0.34:
            boss.boss_windup = 0.34
        if boss.boss_state != state["last_state"]:
            if boss.boss_state == "windup":
                state["attacks"] += 1
            state["last_state"] = boss.boss_state
        # 场地危害真的打到人了没
        for hazard in app._terrain_hazards:
            if str(hazard["phase"]) == "active" and hazard["rect"].collidepoint(
                    app._player.x, app._player.y):
                state["hurt_frames"] += 1
        if app._player.health < state["previous_health"] - 0.2:
            state["terrain_hits"] += 1
        state["previous_health"] = app._player.health
        if boss.health <= 0 or boss not in app._enemies:
            state.setdefault("dead", state["frames"])

    def stop_when() -> bool:
        dead = state.get("dead", -1)
        return dead > 0 and state["frames"] - dead > 50

    frames, _marks = capture(app, keys, [], DEMO_DIR / "boss_battle", every=1,
                             before_frame=before_frame,
                             controller=lambda frame: wander(frame),
                             stop_when=stop_when, max_frames=60 * 45)
    if state.get("dead", -1) < 0:
        raise SystemExit("boss_battle 没打死首领，不出片")
    if state["dead"] < 60 * 15:
        raise SystemExit(f"boss_battle 只打了 {state['dead'] / 60:.1f}s（要求 ≥15s），太短，不出片")
    by_phase = state.get("mobs_by_phase", {})
    thin = [phase for phase, count in by_phase.items() if count < 4]
    if thin:
        raise SystemExit(f"boss_battle 阶段 {thin} 小怪不足 4 只（各阶段最多：{by_phase}），不出片")
    if state["max_mobs"] < 6:
        raise SystemExit(f"boss_battle 小怪最多只有 {state['max_mobs']} 只（要求 ≥6），压迫感不够，不出片")
    if state["attacks"] < 6:
        raise SystemExit(f"boss_battle 首领只出手 {state['attacks']} 次，太僵硬，不出片")
    if state["casts"] < 1:
        raise SystemExit("boss_battle 神装一次都没放出来，不出片")
    if state["casts"] > 3:
        raise SystemExit(f"boss_battle 神装放了 {state['casts']} 次，画面太乱，不出片")
    if state["terrain_hits"] < 1:
        raise SystemExit("boss_battle 场地危害没打到玩家，不出片")
    print(f"  boss_battle：第 {state['dead']} 帧（{state['dead'] / 60:.1f}s）击杀，"
          f"阶段 {sorted(state['phases'])}，小怪同屏最多 {state['max_mobs']} 只，"
          f"首领出手 {state['attacks']} 次，神装 {state['casts']} 次，"
          f"场地伤害命中 {state['terrain_hits']} 次，各阶段小怪上限 {by_phase}，"
          f"共 {len(frames)} 帧")
    return frames, state["dead"]


# ---------------------------------------------------------------- 改进前 / 改进后 对照
#
# 每一步演化都给「改之前」和「改之后」两段画面，左右并排成一条 GIF：
# 左 = 当时的问题，右 = 改完之后的效果。同一个场景、同一段时长，只有那一行代码不同。

def _orbit_keys(app, centre, radius: float, omega: float, frame: int) -> set[int]:
    """让玩家沿圆周一直走：半径 radius、角速度 omega（弧度/秒）。"""
    angle = omega * (frame / 60.0)
    target = pygame.Vector2(centre.x + math.cos(angle) * radius,
                            centre.y + math.sin(angle) * radius)
    delta = target - pygame.Vector2(app._player.x, app._player.y)
    held: set[int] = set()
    if delta.x < -3:
        held.add(pygame.K_a)
    elif delta.x > 3:
        held.add(pygame.K_d)
    if delta.y < -3:
        held.add(pygame.K_w)
    elif delta.y > 3:
        held.add(pygame.K_s)
    return held


def _chase_run(improved: bool, out_name: str) -> tuple[list[Path], float]:
    """演化 ①：目标会动了。

    改之前：只会朝「当前帧的位置」直线走，移速 40 < 玩家的 90 → 玩家一跑就永远追不上。
    改之后：换成冲刺型——出手瞬间锁方向、冲刺速度 320，一次就能压上来。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 46
    if improved:
        enemy = Enemy(bounds.centerx - 120, bounds.centery + 46, health=999999, radius=8,
                      speed=52, kind="charger")
        enemy.attack_cooldown = 0.7
    else:
        enemy = Enemy(bounds.centerx - 120, bounds.centery + 46, health=999999, radius=7,
                      speed=40, kind="beetle")
    app._enemies = [enemy]
    state = {"frames": 0, "closest": 9999.0, "distance": 9999.0,
             "waypoint": 0}
    # 玩家绕着房间跑一圈（矩形回路），一直不停：旧敌人 40px/s 追不上 90px/s 的玩家
    inset = 52
    circuit = [pygame.Vector2(bounds.left + inset, bounds.top + inset),
               pygame.Vector2(bounds.right - inset, bounds.top + inset),
               pygame.Vector2(bounds.right - inset, bounds.bottom - inset),
               pygame.Vector2(bounds.left + inset, bounds.bottom - inset)]

    def controller(frame: int) -> set[int]:
        target = circuit[state["waypoint"] % len(circuit)]
        delta = target - pygame.Vector2(app._player.x, app._player.y)
        if delta.length() < 12:
            state["waypoint"] += 1
            target = circuit[state["waypoint"] % len(circuit)]
            delta = target - pygame.Vector2(app._player.x, app._player.y)
        held: set[int] = set()
        if delta.x < -4:
            held.add(pygame.K_a)
        elif delta.x > 4:
            held.add(pygame.K_d)
        if delta.y < -4:
            held.add(pygame.K_w)
        elif delta.y > 4:
            held.add(pygame.K_s)
        return held

    def before_frame() -> None:
        state["frames"] += 1
        current = enemy.position.distance_to(pygame.Vector2(app._player.x, app._player.y))
        state["closest"] = min(state["closest"], current)
        state["distance"] = current

    def overlay(surface, _app) -> None:
        here = pygame.Vector2(enemy.x, enemy.y)
        player = pygame.Vector2(_app._player.x, _app._player.y)
        facing = player - here
        if facing.length_squared() > 1e-6:
            facing = facing.normalize()
            _arrow(surface, (here.x, here.y),
                   (here.x + facing.x * enemy.speed * 0.5,
                    here.y + facing.y * enemy.speed * 0.5), OVERLAY_CYAN)
        _ring(surface, (player.x, player.y), 11, OVERLAY_GOLD)

    frames, _marks = capture(app, keys, [], DEMO_DIR / out_name, every=1,
                             before_frame=before_frame, controller=controller,
                             overlay=overlay, max_frames=240)
    return frames, state["distance"]


def scene_chase_pair() -> tuple[list[Path], int]:
    _old_frames, old_close = _chase_run(False, "chase_old_tmp")
    _new_frames, new_close = _chase_run(True, "chase_new_tmp")
    # 量的是「4 秒结束时还差多远」：玩家一直在跑，旧敌人被越拉越开
    frames = _compose_side_by_side(DEMO_DIR / "chase_old_tmp", DEMO_DIR / "chase_new_tmp",
                                   DEMO_DIR / "chase_pair")
    for temp in ("chase_old_tmp", "chase_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  chase_pair：4 秒后旧做法还差 {old_close:.0f}px；改完只差 {new_close:.0f}px；"
          f"共 {len(frames)} 帧")
    if new_close >= old_close - 25:
        raise SystemExit("chase_pair 对照不成立（改完没有明显更近），不出片")
    return frames, 0


def _pillar_run(improved: bool, out_name: str) -> tuple[list[Path], float]:
    """演化 ②：柱子挡路。左：关掉寻路（只有滑行 + 卡住侧移）；右：开 A*。"""
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    pillar = pygame.Rect(bounds.centerx - 11, bounds.top + 56, 22, 120)
    app._room.obstacles = (pillar,)
    app._player.x, app._player.y = bounds.right - 58, bounds.centery
    enemy = Enemy(bounds.left + 44, bounds.centery, health=999999, radius=7, speed=54,
                  kind="beetle")
    app._enemies = [enemy]
    original = Enemy._nav_direction
    if not improved:
        Enemy._nav_direction = lambda self, room, player, fallback, dt: fallback
    state = {"closest": 9999.0}

    def before_frame() -> None:
        state["closest"] = min(state["closest"], enemy.position.distance_to(
            pygame.Vector2(app._player.x, app._player.y)))

    try:
        frames, _marks = capture(app, keys, [], DEMO_DIR / out_name, every=1,
                                 before_frame=before_frame,
                                 controller=lambda frame: set(), max_frames=360)
    finally:
        Enemy._nav_direction = original
    return frames, state["closest"]


def scene_pillar_pair() -> tuple[list[Path], int]:
    _old_frames, old_close = _pillar_run(False, "pillar_old_tmp")
    _new_frames, new_close = _pillar_run(True, "pillar_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "pillar_old_tmp", DEMO_DIR / "pillar_new_tmp",
                                   DEMO_DIR / "pillar_pair")
    for temp in ("pillar_old_tmp", "pillar_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  pillar_pair：旧做法 6 秒内最近 {old_close:.0f}px（贴在柱子上）；"
          f"改完 {new_close:.0f}px；共 {len(frames)} 帧")
    if new_close > old_close - 30:
        raise SystemExit("pillar_pair 对照不成立（改完没有绕过柱子），不出片")
    return frames, 0


def _lock_run(improved: bool, out_name: str) -> tuple[list[Path], int]:
    """演化 ⑤：四把武器要不要避让。左：不避让（抢最近那只）；右：claimed 去重。"""
    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"])
    app._slot_weapon_ids = ["repeater_crossbow", "coil_cannon", "rail_needle", "zero_ice_nail"]
    for weapon in app._slot_weapons:
        weapon.interval = 0.9
        weapon.cooldown = 0.0
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 40
    spots = [(-100, -70), (6, -88), (100, -64), (-122, 4), (120, 8)]
    app._enemies = [Enemy(app._player.x + dx, app._player.y + dy, health=999999, radius=8,
                          speed=4, kind="beetle") for dx, dy in spots]
    colors = {0: OVERLAY_CYAN, 1: OVERLAY_GOLD, 2: OVERLAY_PINK, 3: OVERLAY_BLUE}
    locked: dict[int, Any] = {}
    state = {"best": 0}
    original_update = AutoWeapon.update

    if not improved:
        def no_claimed(self, dt, player, enemies, projectiles, on_hit=None, claimed=None):
            return original_update(self, dt, player, enemies, projectiles, on_hit, claimed=set())

        AutoWeapon.update = no_claimed

    def overlay(surface, _app) -> None:
        for slot, weapon, target in _weapon_targets(_app):
            locked[slot] = target
        state["best"] = max(state["best"], len({id(t) for t in locked.values()}))
        for slot, target in locked.items():
            weapon = _app._slot_weapons[slot]
            origin = weapon.muzzle_position
            if origin.length_squared() <= 1e-6:
                continue
            color = colors.get(slot, OVERLAY_CYAN)
            _dashed_line(surface, (origin.x, origin.y), (target.x, target.y), color, dash=4)
            _cross(surface, (target.x, target.y), 5, color)

    try:
        frames, _marks = capture(app, keys, [(180, set())], DEMO_DIR / out_name, every=1,
                                 controller=lambda frame: set(), overlay=overlay,
                                 max_frames=180)
    finally:
        AutoWeapon.update = original_update
    return frames, state["best"]


def scene_lock_pair() -> tuple[list[Path], int]:
    _old_frames, old_best = _lock_run(False, "lock_old_tmp")
    _new_frames, new_best = _lock_run(True, "lock_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "lock_old_tmp", DEMO_DIR / "lock_new_tmp",
                                   DEMO_DIR / "lock_pair")
    for temp in ("lock_old_tmp", "lock_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  lock_pair：不避让时最多锁 {old_best} 个不同目标；避让后 {new_best} 个；"
          f"共 {len(frames)} 帧")
    if new_best <= old_best:
        raise SystemExit("lock_pair 对照不成立（去重没有分散火力），不出片")
    return frames, 0


def _los_target_run(improved: bool, out_name: str) -> tuple[list[Path], int]:
    """演化 ⑥：最近的怪躲在柱子后面。左：只按距离；右：先挑打得到的。"""
    app, keys = boot_app(room_number=6)
    equip(app, ["repeater_crossbow"])
    app._slot_weapon_ids = ["repeater_crossbow", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx - 70, bounds.centery
    # 柱子正好挡在玩家与「最近的那只」之间
    pillar = pygame.Rect(bounds.centerx - 30, bounds.centery - 44, 22, 88)
    app._room.obstacles = (pillar,)
    hidden = Enemy(bounds.centerx, bounds.centery, health=999999, radius=8,
                   speed=0, kind="beetle")           # 更近，但被柱子挡住
    # 看得见的那只放在玩家正上方：连线不经过柱子
    visible = Enemy(bounds.centerx - 70, bounds.top + 40, health=999999, radius=8,
                    speed=0, kind="beetle")
    app._enemies = [hidden, visible]
    state = {"visible": 0, "hidden": 0}
    original = AutoWeapon._prefer_clear_line
    if not improved:
        # 改之前：只按距离挑，完全不看视线（这个方法在 AutoWeapon 上）
        AutoWeapon._prefer_clear_line = lambda self, pool, player_position: pool

    def before_frame() -> None:
        for _slot, _weapon, target in _weapon_targets(app):
            if target is visible:
                state["visible"] += 1
            elif target is hidden:
                state["hidden"] += 1

    def overlay(surface, _app) -> None:
        player = pygame.Vector2(_app._player.x, _app._player.y)
        _dashed_line(surface, (player.x, player.y), (hidden.x, hidden.y), (150, 70, 80), dash=4)
        _cross(surface, (hidden.x, hidden.y), 7, (190, 90, 100))
        for _slot, weapon, target in _weapon_targets(_app):
            origin = weapon.muzzle_position
            if origin.length_squared() <= 1e-6:
                continue
            _dashed_line(surface, (origin.x, origin.y), (target.x, target.y),
                         OVERLAY_CYAN, dash=4)
            _cross(surface, (target.x, target.y), 6, OVERLAY_CYAN)

    try:
        frames, _marks = capture(app, keys, [(180, set())], DEMO_DIR / out_name, every=1,
                                 before_frame=before_frame,
                                 controller=lambda frame: set(), overlay=overlay,
                                 max_frames=180)
    finally:
        AutoWeapon._prefer_clear_line = original
    return frames, state["visible"] - state["hidden"]


def scene_los_pair() -> tuple[list[Path], int]:
    _old_frames, old_margin = _los_target_run(False, "lostgt_old_tmp")
    _new_frames, new_margin = _los_target_run(True, "lostgt_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "lostgt_old_tmp", DEMO_DIR / "lostgt_new_tmp",
                                   DEMO_DIR / "los_pair")
    for temp in ("lostgt_old_tmp", "lostgt_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  los_pair：只按距离时「可见−被挡」锁定差 {old_margin} 帧；"
          f"先挑视线后 {new_margin} 帧；共 {len(frames)} 帧")
    if new_margin <= old_margin:
        raise SystemExit("los_pair 对照不成立（视线优先没有改变选择），不出片")
    return frames, 0

# ---------------------------------------------------------------- 场景：特殊怪各自的寻路

def scene_specials() -> tuple[list[Path], int]:
    """冲刺兵 / 远程炮兵 / 跳跃兵：同一套寻路骨架上的三种"特殊走法"。

    - 冲刺兵：蓄力后按「出手瞬间」的位置锁向冲过来（和子弹的预判是同一个思路）；
    - 远程炮兵：主动保持距离，太近就后撤，远远地砸；
    - 跳跃兵：先预锁落点再跳劈。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._player.x, app._player.y = bounds.centerx, bounds.centery
    charger = Enemy(bounds.left + 40, bounds.centery - 40, health=999999, radius=8,
                    speed=52, kind="charger")
    artillery = Enemy(bounds.right - 46, bounds.centery - 30, health=999999, radius=8,
                      speed=44, kind="artillery")
    leaper = Enemy(bounds.centerx - 10, bounds.top + 34, health=999999, radius=7,
                   speed=58, kind="leaper")
    app._enemies = [charger, artillery, leaper]
    app._player.max_health = 9999.0
    app._player.health = 9999.0
    state = {"frames": 0, "dashes": 0, "jumps": 0, "min_artillery": 9999.0,
             "artillery_start": artillery.position.distance_to(
                 pygame.Vector2(app._player.x, app._player.y)),
             "last_dash": False, "last_jump": False}

    def before_frame() -> None:
        state["frames"] += 1
        player = pygame.Vector2(app._player.x, app._player.y)
        state["min_artillery"] = min(state["min_artillery"],
                                     artillery.position.distance_to(player))
        if charger.dash_active and not state["last_dash"]:
            state["dashes"] += 1
        state["last_dash"] = charger.dash_active
        if leaper.dash_active and not state["last_jump"]:
            state["jumps"] += 1
        state["last_jump"] = leaper.dash_active

    # 玩家一直在走：不然「远程保持距离」「冲刺兵预判」都看不出来
    centre = pygame.Vector2(app._player.x, app._player.y)
    frames, _marks = capture(app, keys, [], DEMO_DIR / "specials", every=1,
                             before_frame=before_frame,
                             controller=lambda f: _orbit_keys(app, centre, 56, 0.9, f),
                             max_frames=60 * 9)
    if state["dashes"] < 1 or state["jumps"] < 1:
        raise SystemExit(f"specials 特殊招式没出现（冲刺 {state['dashes']} / 跳跃 {state['jumps']}），不出片")
    if state["min_artillery"] < 100:
        raise SystemExit(f"specials 炮兵贴得太近（最近 {state['min_artillery']:.0f}px），没体现「保持距离」")
    print(f"  specials：冲刺 {state['dashes']} 次、跳跃 {state['jumps']} 次、"
          f"炮兵最近 {state['min_artillery']:.0f}px，共 {len(frames)} 帧")
    return frames, 0




# ---------------------------------------------------------------- 场景：寻路该不该每帧算

_OVERLAY_FONT = None


def _overlay_font():
    """叠加层用的数字字体（只要阿拉伯数字，默认字体就够）。"""
    global _OVERLAY_FONT
    if _OVERLAY_FONT is None:
        _OVERLAY_FONT = pygame.font.Font(None, 15)
    return _OVERLAY_FONT


_TINY_FONT = None


def _tiny_font():
    """细网格上的标注字体（比叠加层再小一号，4px 的格子才放得下）。"""
    global _TINY_FONT
    if _TINY_FONT is None:
        _TINY_FONT = pygame.font.Font(None, 12)
    return _TINY_FONT


def _path_count_run(improved: bool, out_name: str) -> tuple[list[Path], int, int]:
    """演化 ③ 的对照：左「每帧给每只怪重算路径」，右「视线优先 + 每帧 2 条预算」。

    叠加层把每条 A* 路径画出来，并在左上角用竖条显示「这一秒算了多少次」——
    左边满屏路径、竖条顶格；右边只有看不见玩家的那几只才有路径。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    # 柱子横在中间：左半边 4 只被挡住（需要走 A*），右半边 4 只看得见玩家
    pillar = pygame.Rect(bounds.centerx - 10, bounds.top + 40, 20, 150)
    app._room.obstacles = (pillar,)
    app._player.x, app._player.y = bounds.centerx + 120, bounds.centery
    spots = [(-150, -70), (-150, 10), (-150, 80), (-176, 44),
             (40, -78), (40, 78), (70, -30), (70, 30)]
    app._enemies = [Enemy(bounds.centerx + dx, bounds.centery + dy, health=999999,
                          radius=7, speed=26, kind="beetle") for dx, dy in spots]
    counts = {"total": 0, "frames": 0}
    original_spend = NavCache.spend
    original_nav = Enemy._nav_direction

    if improved:
        # 正常路径：预算每次真正重算都会调 spend()，这里只加计数
        def counted_spend(self):
            granted = original_spend(self)
            if granted:
                counts["total"] += 1
            return granted

        NavCache.spend = counted_spend
    else:
        # 改之前：每帧都给每只怪重算（不看视线、也不管预算）
        def always_spend(self):
            counts["total"] += 1
            return True

        def always_path(self, room, player, fallback, dt):
            cache = getattr(room, "nav", None)
            if cache is None or not room.obstacles:
                return fallback
            goal = pygame.Vector2(player.x, player.y)
            counts["total"] += 1          # 每帧每只怪都算一次
            path = cache.grid(self.radius).path(self.position, goal)
            self.nav_path = path or []
            while self.nav_path and self.position.distance_to(self.nav_path[0]) < self.radius + 6:
                self.nav_path.pop(0)
            if not self.nav_path:
                return fallback
            step = self.nav_path[0] - self.position
            return step.normalize() if step.length_squared() > 1e-6 else fallback

        NavCache.spend = always_spend
        Enemy._nav_direction = always_path

    def overlay(surface, _app) -> None:
        counts["frames"] += 1
        for enemy in _app._enemies:
            path = getattr(enemy, "nav_path", [])
            if not path:
                continue
            points = [(enemy.x, enemy.y)] + [(p.x, p.y) for p in path]
            pygame.draw.lines(surface, OVERLAY_PINK, False, points, 1)
        rate = counts["total"] / max(1.0, counts["frames"] / 60.0)
        # 左上角：竖条 = 每秒重算次数（满格 500 次/秒），旁边直接把数字写出来
        bar_h = min(60, int(rate * 60 / 500))
        pygame.draw.rect(surface, (30, 42, 54), (6, 18, 9, 60))
        pygame.draw.rect(surface, OVERLAY_GOLD, (6, 18 + (60 - bar_h), 9, bar_h))
        pygame.draw.rect(surface, OVERLAY_CYAN, (6, 18, 9, 60), 1)
        font = _overlay_font()
        label = font.render(f"{rate:.0f}/s", True, OVERLAY_CYAN)
        surface.blit(label, (18, 20))

    def controller(frame: int) -> set[int]:
        # 玩家在柱子右侧上下走：一会儿被挡住（该走 A*）、一会儿露出来（直接冲）
        span = 76
        phase = (frame // 85) % 2
        target_y = bounds.centery + (span if phase == 0 else -span)
        delta = target_y - app._player.y
        held: set[int] = set()
        if delta > 4:
            held.add(pygame.K_s)
        elif delta < -4:
            held.add(pygame.K_w)
        return held

    try:
        frames, _marks = capture(app, keys, [(300, set())], DEMO_DIR / out_name, every=1,
                                 controller=controller, overlay=overlay, max_frames=300)
    finally:
        NavCache.spend = original_spend
        Enemy._nav_direction = original_nav
    rate = int(counts["total"] / max(1.0, counts["frames"] / 60.0))
    return frames, rate, counts["total"]


def scene_recompute_pair() -> tuple[list[Path], int]:
    _old_frames, old_rate, _old_total = _path_count_run(False, "recompute_old_tmp")
    _new_frames, new_rate, _new_total = _path_count_run(True, "recompute_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "recompute_old_tmp",
                                   DEMO_DIR / "recompute_new_tmp",
                                   DEMO_DIR / "recompute_pair")
    for temp in ("recompute_old_tmp", "recompute_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  recompute_pair：每帧全算 ≈{old_rate} 次/秒；视线优先+预算 ≈{new_rate} 次/秒；"
          f"共 {len(frames)} 帧")
    if new_rate * 3 > old_rate:
        raise SystemExit(f"recompute_pair 对照不成立（{old_rate} vs {new_rate} 次/秒），不出片")
    if new_rate <= 0:
        raise SystemExit("recompute_pair 优化侧一次都没算，说明视线一直通，看不出「该算时还算」")
    return frames, 0

# ---------------------------------------------------------------- 场景：网格与搜索过程

def _draw_grid_debug(surface, grid, path, visited, *, skip_blocked: bool = False) -> None:
    """把寻路过程画出来：障碍格 / 扩展过的格子（按 g 值深浅）/ 最终路径。"""
    cell = grid.cell
    left, top = grid.bounds.left, grid.bounds.top
    if not skip_blocked:
        for row in range(grid.rows):
            for col in range(grid.cols):
                if grid.walkable(col, row):
                    continue
                pygame.draw.rect(surface, (120, 44, 56),
                                 (left + col * cell, top + row * cell, cell - 1, cell - 1))
    if visited:
        limit = max(1.0, max(cost for _c, _r, cost in visited))
        for col, row, cost in visited:
            shade = int(40 + 150 * (1.0 - min(1.0, cost / limit)))
            pygame.draw.rect(surface, (shade // 3, shade // 2, shade),
                             (left + col * cell + 2, top + row * cell + 2,
                              cell - 5, cell - 5))
    if path:
        points = [(round(p.x), round(p.y)) for p in path]
        if len(points) >= 2:
            pygame.draw.lines(surface, OVERLAY_CYAN, False, points, 2)
        for point in points:
            pygame.draw.circle(surface, OVERLAY_CYAN, point, 2)


def scene_grid_path() -> tuple[list[Path], int]:
    """寻路讲解：网格化 + 每格 g 权重 + **逐帧展开的搜索过程** + 玩家移动时路径更新。

    关键是「慢慢展开」：每帧只揭示一部分扩展过的格子（按 A* 真实扩展顺序），
    展完再画最终路径并停留一小会儿，然后从起点重新开始——
    这样观众能看见它是一圈圈涨过去的，而不是满图瞬间铺满。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    app._room.obstacles = (
        pygame.Rect(bounds.centerx - 96, bounds.top + 30, 22, 110),
        pygame.Rect(bounds.centerx - 22, bounds.centery - 20, 22, 120),
        pygame.Rect(bounds.centerx + 62, bounds.top + 70, 22, 110),
    )
    app._player.x, app._player.y = bounds.centerx, bounds.centery + 70
    # 怪钉在左上角不动、玩家在下面来回走：这样每轮搜索都要跨半个房间，
    # 扩展过程才看得见（如果让怪一直追，跑到玩家身边后搜索就只有两格了）
    enemy = Enemy(bounds.left + 36, bounds.top + 36, health=999999, radius=7, speed=0,
                  kind="beetle")
    app._enemies = [enemy]
    state = {"frames": 0, "reveal": 0, "hold": 0, "visited": [], "path": [],
             "cycles": 0, "max_visited": 0, "max_path": 0}
    STEP_PER_FRAME = 26          # 每帧揭示多少个扩展格（太快看不清、太慢拖时长）

    def overlay(surface, _app) -> None:
        state["frames"] += 1
        grid = _app._nav.grid(7)
        goal = pygame.Vector2(_app._player.x, _app._player.y)
        if not state["visited"]:
            visited: list = []
            # 讲解用：强制走完整搜索（否则视线一通就直接返回终点，看不到扩展过程）
            path = grid.path(enemy.position, goal, visit_log=visited,
                             ignore_line_of_sight=True)
            state["visited"] = visited
            state["path"] = path
            state["max_visited"] = max(state["max_visited"], len(visited))
            state["max_path"] = max(state["max_path"], len(path))
            state["reveal"] = 0
            state["hold"] = 0
        # 逐帧揭示：先铺 障碍 → 再按扩展顺序露出格子 → 最后画路径
        _draw_grid_debug(surface, grid, None, None)
        visible = state["visited"][:state["reveal"]]
        _draw_grid_debug(surface, grid, None, visible, skip_blocked=True)
        if state["reveal"] >= len(state["visited"]):
            if state["hold"] == 0:
                state["cycles"] += 1
            state["hold"] += 1
            _draw_grid_debug(surface, grid, state["path"], None, skip_blocked=True)
            if state["hold"] > 26:            # 停留 0.4 秒后重新搜一次
                state["visited"] = []
        else:
            state["reveal"] += STEP_PER_FRAME
        _ring(surface, (goal.x, goal.y), 9, OVERLAY_GOLD)
        _ring(surface, (enemy.x, enemy.y), 6, OVERLAY_CYAN)

    def controller(frame: int) -> set[int]:
        span = 78
        phase = (frame // 110) % 2
        target_x = bounds.centerx + (span if phase == 0 else -span)
        delta = target_x - app._player.x
        held: set[int] = set()
        if delta > 4:
            held.add(pygame.K_d)
        elif delta < -4:
            held.add(pygame.K_a)
        return held

    frames, _marks = capture(app, keys, [], DEMO_DIR / "grid_path", every=1,
                             controller=controller, overlay=overlay, max_frames=540)
    if state["cycles"] < 3:
        raise SystemExit(f"grid_path 只演了 {state['cycles']} 轮搜索，不出片")
    print(f"  grid_path：{len(frames)} 帧，演了 {state['cycles']} 轮搜索，"
          f"最多扩展 {state['max_visited']} 格、路径 {state['max_path']} 个路点")
    return frames, 0


# ---------------------------------------------------------------- 场景：什么时候该算 A*

def _los_choice_run(always_path: bool, out_name: str) -> tuple[list[Path], float]:
    """左：不管看不看得见，一律走 A*；右：看得见就直接冲（视线优先）。"""
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    bounds = app._room.bounds
    pillar = pygame.Rect(bounds.centerx - 11, bounds.centery - 60, 22, 120)
    app._room.obstacles = (pillar,)
    app._player.x, app._player.y = bounds.centerx + 110, bounds.centery
    enemy = Enemy(bounds.left + 40, bounds.centery, health=999999, radius=7, speed=52,
                  kind="beetle")
    app._enemies = [enemy]
    original = Enemy._nav_direction

    if always_path:
        def force_path(self, room, player, fallback, dt):
            cache = getattr(room, "nav", None)
            if cache is None or not room.obstacles:
                return fallback
            goal = pygame.Vector2(player.x, player.y)
            self.nav_timer = max(0.0, self.nav_timer - dt)
            if self.nav_timer <= 0.0 or not self.nav_path:
                self.nav_path = cache.grid(self.radius).path(self.position, goal) or []
                self.nav_timer = 0.25
            while self.nav_path and self.position.distance_to(self.nav_path[0]) < self.radius + 6:
                self.nav_path.pop(0)
            if not self.nav_path:
                return fallback
            step = self.nav_path[0] - self.position
            return step.normalize() if step.length_squared() > 1e-6 else fallback

        Enemy._nav_direction = force_path

    state = {"distance": 0.0, "last": pygame.Vector2(enemy.x, enemy.y)}

    def before_frame() -> None:
        here = pygame.Vector2(enemy.x, enemy.y)
        state["distance"] += state["last"].distance_to(here)
        state["last"] = here

    def overlay(surface, _app) -> None:
        here = pygame.Vector2(enemy.x, enemy.y)
        player = pygame.Vector2(_app._player.x, _app._player.y)
        grid = _app._nav.grid(7)
        clear = grid.has_line(here, player)
        _dashed_line(surface, (here.x, here.y), (player.x, player.y),
                     OVERLAY_CYAN if clear else (150, 70, 80), dash=4)
        if enemy.nav_path:
            points = [(here.x, here.y)] + [(p.x, p.y) for p in enemy.nav_path]
            pygame.draw.lines(surface, OVERLAY_PINK, False, points, 1)
        _ring(surface, (player.x, player.y), 9, OVERLAY_GOLD)

    def controller(frame: int) -> set[int]:
        # 玩家在柱子右侧上下走：一会儿被挡住、一会儿露出来
        span = 70
        phase = (frame // 80) % 2
        target_y = bounds.centery + (span if phase == 0 else -span)
        delta = target_y - app._player.y
        held: set[int] = set()
        if delta > 4:
            held.add(pygame.K_s)
        elif delta < -4:
            held.add(pygame.K_w)
        return held

    try:
        frames, _marks = capture(app, keys, [], DEMO_DIR / out_name, every=1,
                                 before_frame=before_frame, controller=controller,
                                 overlay=overlay, max_frames=360)
    finally:
        Enemy._nav_direction = original
    return frames, state["distance"]


def scene_los_choice() -> tuple[list[Path], int]:
    """什么时候该算 A*：左「一律走路径」右「看得见就直接冲」。"""
    _old_frames, old_distance = _los_choice_run(True, "loschoice_old_tmp")
    _new_frames, new_distance = _los_choice_run(False, "loschoice_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "loschoice_old_tmp",
                                   DEMO_DIR / "loschoice_new_tmp",
                                   DEMO_DIR / "los_choice")
    for temp in ("loschoice_old_tmp", "loschoice_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    print(f"  los_choice：一律走路径的怪多走了 {old_distance - new_distance:.0f}px；"
          f"共 {len(frames)} 帧")
    if old_distance - new_distance < 40:
        raise SystemExit("los_choice 对照不成立（两种走法路程差不多），不出片")
    return frames, 0

# ---------------------------------------------------------------- 场景：网格 + 权重 + 搜索波纹

_STEPS = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
          (1, 1, 1.4142135), (1, -1, 1.4142135), (-1, 1, 1.4142135), (-1, -1, 1.4142135))


def _cost_field(grid, start) -> dict:
    """从 start 把整张网格涨一遍，得到「每格到 start 要走多少」。

    规则跟 NavGrid.path 里一模一样：8 邻接、直走 1、斜走 √2、禁止贴角斜穿。
    区别只是这里不设终点、不提前收手——所以整张网格每格都有权重。
    """
    import heapq

    start_cell = grid.nearest_walkable(start)
    if start_cell is None:
        return {}
    cols, rows, blocked = grid.cols, grid.rows, grid.blocked
    total = cols * rows
    dist = [float("inf")] * total
    begin = start_cell[1] * cols + start_cell[0]
    dist[begin] = 0.0
    heap = [(0.0, begin)]
    while heap:
        current, index = heapq.heappop(heap)
        if current > dist[index] + 1e-9:
            continue
        col, row = index % cols, index // cols
        for dcol, drow, step in _STEPS:
            ncol, nrow = col + dcol, row + drow
            if ncol < 0 or nrow < 0 or ncol >= cols or nrow >= rows:
                continue
            nindex = nrow * cols + ncol
            if blocked[nindex]:
                continue
            if dcol and drow and (blocked[row * cols + ncol] or blocked[nrow * cols + col]):
                continue
            candidate = current + step
            if candidate < dist[nindex] - 1e-9:
                dist[nindex] = candidate
                heapq.heappush(heap, (candidate, nindex))
    return {(index % cols, index // cols): dist[index]
            for index in range(total) if dist[index] < float("inf")}


def _cell_rect(grid, col: int, row: int) -> pygame.Rect:
    """格子在画布上的矩形（留 1px 缝，小格子也能看出格线）。"""
    cell = grid.cell
    return pygame.Rect(grid.bounds.left + col * cell, grid.bounds.top + row * cell,
                       max(1, cell - 1), max(1, cell - 1))


def _draw_field_cell(surface, grid, col, row, cost, limit: float, hot: bool) -> None:
    """一格权重：底色按代价深浅；被这一轮搜索取出过的格子刷亮一档。"""
    rect = _cell_rect(grid, col, row)
    shade = int(40 + 66 * (1.0 - min(1.0, cost / max(1.0, limit))))
    colour = (shade // 3, shade // 2, shade)
    pygame.draw.rect(surface, colour, rect)
    if hot:
        # 波纹扫过：同样的格子，亮一档 + 一圈边，看得出「这一格已经被取出来了」
        warm = int(150 + 100 * (1.0 - min(1.0, cost / max(1.0, limit))))
        pygame.draw.rect(surface, (warm // 3, warm // 2, warm), rect)
    if col % 8 == 0 and row % 8 == 0:
        label = _tiny_font().render(f"{cost:.1f}", True, (226, 236, 248))
        surface.blit(label, (rect.x, rect.y - 2))


def _draw_inf_cell(surface, grid, col, row, body: bool) -> None:
    """不可通行的格子。body=True：连身体都放不进去（权重 ∞）；否则只是 A* 留的余量。"""
    rect = _cell_rect(grid, col, row)
    if not body:
        pygame.draw.rect(surface, (58, 32, 38), rect)
        return
    pygame.draw.rect(surface, (104, 30, 40), rect)
    if col % 4 or row % 4:
        return
    centre_x, centre_y = rect.centerx, rect.centery
    for offset in (-3, 3):
        pygame.draw.circle(surface, (255, 206, 210), (centre_x + offset, centre_y), 2, 1)


def _block_maps(grid, rects, radius: int) -> tuple[set, set]:
    """两份不可通行格子：一份是「身体也放不下」的（半径撑开），一份是 A* 额外留的余量。"""
    body: set = set()
    clearance: set = set()
    pad_nav = max(1, int(round(grid.inflate)))
    for rect in rects:
        for target, pad in ((body, radius), (clearance, pad_nav)):
            inflated = rect.inflate(pad * 2, pad * 2)
            col0 = max(0, grid.col(inflated.left))
            col1 = min(grid.cols - 1, grid.col(inflated.right))
            row0 = max(0, grid.row(inflated.top))
            row1 = min(grid.rows - 1, grid.row(inflated.bottom))
            for row in range(row0, row1 + 1):
                for col in range(col0, col1 + 1):
                    centre = grid.center(col, row)
                    if inflated.collidepoint(centre.x, centre.y):
                        target.add((col, row))
    return body, clearance - body


def scene_grid_search() -> tuple[list[Path], int]:
    """网格寻路：整张网格每格都有权重，怪物一路追到角色附近。

    画面元素（同一套画法：8px 一格，格子里一个值）：
    - 蓝阶格 + 数字 = 这一格到怪物脚下要走多少（8 邻接、直走 1、斜走 √2），每帧重算；
    - 青色亮边 = 这一轮 A* 真正从堆里取出来的格子（按取出的顺序逐格亮，涨到角色就停）；
    - ∞ = 连身体都放不进去的格子（障碍按怪物半径 7px 撑开）；
    - 暗红格 = A* 额外留的 8px 余量：身体过得去，但路径不从这儿穿；
    - 金色折线 = 当前路径，每帧按怪物与角色的最新位置重算，一直画着、不闪。
    """
    # 为了看清「每格都有权重」，这一段把网格从 8px 调细到 4px（游戏里是 8px，
    # 算法、代价、膨胀规则一模一样，只是每格更小、权重分得更细）。录完还原。
    from riftcore import nav as nav_module

    original_cell = nav_module.NAV_CELL
    nav_module.NAV_CELL = 4
    try:
        return _grid_search_body(original_cell)
    finally:
        nav_module.NAV_CELL = original_cell


def _grid_search_body(original_cell: int) -> tuple[list[Path], int]:
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    app._player.health = 9999.0
    bounds = app._room.bounds
    # 两堵错开的墙：怪物在左上、角色在右下，直线被挡死，得先下、再右、再上绕过去
    pillars = (
        pygame.Rect(bounds.centerx - 70, bounds.top, 24, 120),
        pygame.Rect(bounds.centerx + 40, bounds.centery - 30, 24, 140),
    )
    app._room.obstacles = pillars
    # 伤害地形也进同一张网格：岩浆池正好卡在怪物与角色之间
    hazard_spot = pygame.Vector2(bounds.centerx - 40, bounds.centery + 44)
    name, color = HAZARD_AREA_THEMES[1]
    hazard_rect = app._hazard_tile_rect(hazard_spot)
    app._terrain_hazards = [{
        "name": name, "color": color, "position": hazard_spot, "rect": hazard_rect,
        # 直接放在「活跃」相位并给很长的计时：整段都是岩浆，路径都得绕开它
        "phase": "active", "timer": 999.0, "hit_cooldown": 0.0, "cycle": 0, "age": 0.0,
    }]
    # 角色在右边缘上下走；怪物从左上角一路绕过两堵墙追过来，追到附近就结束
    app._player.x, app._player.y = bounds.right - 34, bounds.top + 32
    hunter = Enemy(bounds.left + 32, bounds.top + 32, health=999999, radius=7, speed=60,
                   kind="beetle")
    app._enemies = [hunter]
    solid_rects = tuple(pillars) + (hazard_rect,)
    state = {"field": {}, "visited": [], "path": [], "reveal": 0, "cooldown": 0,
             "tick": 0, "maps": None, "closest": 9999.0, "cycles": 0, "blank": 0,
             "sizes": [], "shape": (0, 0, 0)}

    def keep_hazard_alive() -> None:
        """让岩浆池一直在「活跃」相位（演示只需要它一直挡路）。"""
        hazard = app._terrain_hazards[0]
        hazard["phase"] = "active"
        hazard["timer"] = 999.0

    def overlay(surface, _app) -> None:
        keep_hazard_alive()
        grid = _app._nav.grid(7)
        if state["maps"] is None:
            state["maps"] = _block_maps(grid, solid_rects, hunter.radius)
            state["shape"] = (grid.cell, grid.cols, grid.rows)
        body, clearance = state["maps"]
        goal = pygame.Vector2(_app._player.x, _app._player.y)
        here = pygame.Vector2(hunter.x, hunter.y)
        # 整张网格的权重：每三帧重算一次（人一直在动，但没必要每帧都算）
        state["tick"] += 1
        if not state["field"] or state["tick"] % 6 == 0:
            state["field"] = _cost_field(grid, here)
        # 路径：按「这一刻」的位置重算，每帧都画
        state["path"] = grid.path(here, goal, ignore_line_of_sight=True)
        if not state["path"]:
            state["blank"] += 1
        # 这一轮 A* 真正取出的格子（按取出顺序逐格亮）
        if state["reveal"] >= len(state["visited"]) and state["cooldown"] <= 0:
            visited: list = []
            grid.path(here, goal, visit_log=visited, ignore_line_of_sight=True)
            state["visited"] = visited
            state["reveal"] = len(visited) // 3 if state["cycles"] == 0 else 0
            state["cooldown"] = 22
            if visited:
                state["cycles"] += 1
                state["sizes"].append(len(visited))
        if state["cooldown"] > 0:
            state["cooldown"] -= 1
        limit = max(1.0, max(state["field"].values() or [1.0]))
        hot = set((col, row) for col, row, _cost in state["visited"][:state["reveal"]])
        for (col, row), cost in state["field"].items():
            _draw_field_cell(surface, grid, col, row, cost, limit, (col, row) in hot)
        for col, row in clearance:
            _draw_inf_cell(surface, grid, col, row, body=False)
        for col, row in body:
            _draw_inf_cell(surface, grid, col, row, body=True)
        if state["reveal"] < len(state["visited"]):
            state["reveal"] += 24
        if state["path"]:
            points = [(here.x, here.y)] + [(p.x, p.y) for p in state["path"]]
            pygame.draw.lines(surface, OVERLAY_GOLD, False, points, 2)
        _ring(surface, (here.x, here.y), 7, OVERLAY_GOLD, 2)
        _ring(surface, (goal.x, goal.y), 9, OVERLAY_GOLD, 2)
        state["closest"] = min(state["closest"], here.distance_to(goal))

    def controller(frame: int) -> set[int]:
        """角色在右边缘上下走：路径每帧跟着变，墙一直夹在两者之间。"""
        if frame < 0:
            return set()
        lane_x = bounds.right - 34
        if abs(app._player.x - lane_x) > 3:
            return {pygame.K_d if app._player.x < lane_x else pygame.K_a}
        top_y = bounds.top + 32
        bottom_y = bounds.bottom - 32
        target_y = bottom_y if (frame // 96) % 2 == 0 else top_y
        delta = target_y - app._player.y
        if delta > 3:
            return {pygame.K_s}
        if delta < -3:
            return {pygame.K_w}
        return set()

    arrived = {"count": 0}

    def stop_when() -> bool:
        """怪物追到角色附近就收：后面围着挤的那几秒不算内容。"""
        gap = pygame.Vector2(hunter.x, hunter.y).distance_to(
            pygame.Vector2(app._player.x, app._player.y))
        if gap <= 104:
            arrived["count"] += 1
        return arrived["count"] > 12

    frames, _marks = capture(app, keys, [], DEMO_DIR / "grid_search", every=1,
                             controller=controller, overlay=overlay, stop_when=stop_when,
                             max_frames=60 * 14)
    if state["cycles"] < 6:
        raise SystemExit(f"grid_search 只演了 {state['cycles']} 轮搜索，不出片")
    if state["blank"] > len(frames) // 100:
        raise SystemExit(f"grid_search 有 {state['blank']} 帧路径是空的（会闪），不出片")
    if state["closest"] > 130:
        raise SystemExit(f"grid_search 怪物没追到角色附近（最近 {state['closest']:.0f}px），不出片")
    if len(state["field"]) < 4000:
        raise SystemExit(f"grid_search 权重格子只画了 {len(state['field'])} 格，整张网格没铺满，不出片")
    ranked = sorted(state["sizes"])
    print(f"  grid_search：网格 {state['shape'][0]}px 一格 → "
          f"{state['shape'][1]}×{state['shape'][2]}；"
          f"{len(frames)} 帧、{state['cycles']} 轮 A* 搜索（最小 "
          f"{ranked[0]} / 中位 {ranked[len(ranked) // 2]} 格）、整图 {len(state['field'])} 格"
          f"带权重、路径每帧重算、怪物最近贴到 {state['closest']:.0f}px")
    return frames, 0


# ---------------------------------------------------------------- 场景：A* 还是直接视野

OVERLAY_RED = (255, 96, 96)
OVERLAY_RED_DIM = (150, 66, 70)


def _mark_enemy(surface, enemy, goal, grid, ink_path: bool) -> None:
    """红色折线 = 正在用 A*；青色箭头 = 看得见、直接冲。样式就是「现在用哪个算法」。"""
    here = pygame.Vector2(enemy.x, enemy.y)
    clear = grid.has_line(here, goal)
    if ink_path:
        if enemy.nav_path:
            points = [(here.x, here.y)] + [(p.x, p.y) for p in enemy.nav_path]
            pygame.draw.lines(surface, OVERLAY_RED, False, points, 1)
            for point in enemy.nav_path:
                pygame.draw.rect(surface, OVERLAY_RED,
                                 (int(point.x) - 1, int(point.y) - 1, 2, 2))
    elif clear:
        _arrow(surface, (here.x, here.y), (goal.x, goal.y), OVERLAY_CYAN, width=1, head=4)
    elif enemy.nav_path:
        # 看得见之外还得等预算：先留着上一轮的 A*（暗红），轮到了再重算
        points = [(here.x, here.y)] + [(p.x, p.y) for p in enemy.nav_path]
        pygame.draw.lines(surface, OVERLAY_RED_DIM, False, points, 1)


def _los_vs_astar_run(always_path: bool, out_name: str) -> tuple[list[Path], int, dict]:
    """always_path=True：不管看不看得见全都走 A*（左边）；False：视线优先（右边）。

    布局：一根从天花板垂下来的墙，角色站在墙后不动，六只怪在墙的另一边。
    开局六条视线全被墙挡住 —— 两边都只能算路径；怪一路绕下来，绕过墙尾的那一只
    先看见角色，右侧的画法就从红色折线变成青色箭头，然后越换越多，直到全部贴着角色。
    """
    app, keys = boot_app(room_number=6)
    app._slot_weapon_ids = ["", "", "", ""]
    app._player.health = 9999.0
    bounds = app._room.bounds
    # 墙从天花板垂下来，把房间左半边挡住；角色站在房间最右边的空地上不动
    wall = pygame.Rect(bounds.centerx - 96, bounds.top, 24, 150)
    app._room.obstacles = (wall,)
    app._player.x, app._player.y = bounds.right - 36, bounds.centery + 12
    spots = [(-190, -94), (-154, -52), (-190, -10), (-154, 32),
             (-190, -52), (-154, -94)]
    app._enemies = [Enemy(bounds.centerx + dx, bounds.centery + dy, health=999999,
                          radius=7, speed=75, kind="beetle") for dx, dy in spots]
    original_nav = Enemy._nav_direction
    original_spend = NavCache.spend
    counts = {"solve": 0, "frames": 0, "window": 0, "frame_start": 0, "first_seen": -1}
    states: list[set] = [set() for _ in app._enemies]
    closest = {"gap": 9999.0}

    def counted_spend(self):
        granted = original_spend(self)
        if granted:
            counts["solve"] += 1
        return granted

    NavCache.spend = counted_spend
    if always_path:
        def force_path(self, room, player, fallback, dt):
            cache = getattr(room, "nav", None)
            if cache is None or not room.obstacles:
                return fallback
            goal = pygame.Vector2(player.x, player.y)
            # 左边这一版：每帧、每只怪都重算（不计代价的写法）
            counts["solve"] += 1
            self.nav_path = cache.grid(self.radius).path(self.position, goal) or []
            self.nav_timer = 0.0
            while self.nav_path and self.position.distance_to(self.nav_path[0]) < self.radius + 6:
                self.nav_path.pop(0)
            if not self.nav_path:
                return fallback
            step = self.nav_path[0] - self.position
            return step.normalize() if step.length_squared() > 1e-6 else fallback

        Enemy._nav_direction = force_path

    def before_frame() -> None:
        # 只统计「这一帧」发生的求解：预热帧攒出来的那批不算进读数
        counts["frame_start"] = counts["solve"]

    def overlay(surface, _app) -> None:
        counts["window"] += counts["solve"] - counts["frame_start"]
        counts["frames"] += 1
        grid = _app._nav.grid(7)
        goal = pygame.Vector2(_app._player.x, _app._player.y)
        visible = 0
        for index, enemy in enumerate(_app._enemies):
            _mark_enemy(surface, enemy, goal, grid, ink_path=always_path)
            if grid.has_line(pygame.Vector2(enemy.x, enemy.y), goal):
                visible += 1
                states[index].add("los")
            else:
                states[index].add("path")
            closest["gap"] = min(closest["gap"], pygame.Vector2(enemy.x, enemy.y)
                                 .distance_to(goal))
        if counts["first_seen"] < 0:
            counts["first_seen"] = visible
        per_second = counts["window"] / max(1.0, counts["frames"] / 60.0)
        cost_ms = per_second * 1.05 / 60.0          # 实测单次求解 ≈1.05ms
        font = _overlay_font()
        total = len(_app._enemies)
        # 左上角读数：现在走的是哪个算法 + 每秒重算次数
        if always_path:
            head = (f"A* {total}/{total}", OVERLAY_RED)
        else:
            head = (f"LOS {visible}/{total}",
                    OVERLAY_CYAN if visible == total else OVERLAY_RED)
        _plate(surface, (4, 42), [head, (f"solve {per_second:.0f}/s", (222, 232, 244))], 100)
        # 左下角读数：把「每帧寻路耗时」画成对标尺（整条 = 60 帧预算 16.6ms）
        budget = 16.6
        bar_w = 146
        plate_top = surface.get_height() - 72
        pygame.draw.rect(surface, (12, 16, 24), (4, plate_top, 158, 34))
        pygame.draw.rect(surface, (58, 72, 92), (4, plate_top, 158, 34), 1)
        surface.blit(font.render(f"{cost_ms:.1f} / {budget:.1f} ms per frame", True,
                                 (232, 240, 250)), (8, plate_top + 4))
        bar_x, bar_y = 8, plate_top + 19
        pygame.draw.rect(surface, (28, 34, 44), (bar_x, bar_y, bar_w, 8))
        used_w = int(bar_w * max(0.0, min(1.0, cost_ms / budget)))
        pygame.draw.rect(surface, (90, 220, 190) if cost_ms < budget * 0.25 else (255, 120, 96),
                         (bar_x, bar_y, used_w, 8))
        pygame.draw.rect(surface, (70, 84, 100), (bar_x, bar_y, bar_w, 8), 1)
        pygame.draw.line(surface, (255, 236, 176), (bar_x + bar_w, bar_y - 2),
                         (bar_x + bar_w, bar_y + 10), 1)
        _ring(surface, (goal.x, goal.y), 9, OVERLAY_GOLD)

    def controller(frame: int) -> set[int]:
        return set()                               # 角色站着不动，全靠怪自己绕过来

    arrived = {"count": 0}

    def stop_when() -> bool:
        """六只全看见角色、并且已经贴到身上，再录半秒就收——后面围着挤不算内容。"""
        grid = app._nav.grid(7)
        goal = pygame.Vector2(app._player.x, app._player.y)
        seen = sum(1 for enemy in app._enemies
                   if grid.has_line(pygame.Vector2(enemy.x, enemy.y), goal))
        gap = min(pygame.Vector2(enemy.x, enemy.y).distance_to(goal)
                  for enemy in app._enemies)
        if seen == len(app._enemies) and gap <= 16:
            arrived["count"] += 1
        return arrived["count"] > 24

    try:
        frames, _marks = capture(app, keys, [], DEMO_DIR / out_name, every=1,
                                 controller=controller, overlay=overlay, warmup=10,
                                 before_frame=before_frame, stop_when=stop_when,
                                 max_frames=460)
    finally:
        Enemy._nav_direction = original_nav
        NavCache.spend = original_spend
    rate = int(counts["window"] / max(1.0, counts["frames"] / 60.0))
    total = len(app._enemies)
    return frames, rate, {"states": [sorted(s) for s in states], "total": total,
                          "closest": closest["gap"], "first_seen": counts["first_seen"]}


def scene_los_vs_astar() -> tuple[list[Path], int]:
    """左：全部走 A*（红色折线）；右：看得见就用箭头直冲、被挡才走 A*。"""
    _old_frames, old_rate, _old_stats = _los_vs_astar_run(True, "losastar_old_tmp")
    _new_frames, new_rate, new_stats = _los_vs_astar_run(False, "losastar_new_tmp")
    frames = _compose_side_by_side(DEMO_DIR / "losastar_old_tmp",
                                   DEMO_DIR / "losastar_new_tmp",
                                   DEMO_DIR / "los_vs_astar")
    for temp in ("losastar_old_tmp", "losastar_new_tmp"):
        shutil.rmtree(DEMO_DIR / temp, ignore_errors=True)
    switched = sum(1 for s in new_stats["states"] if s == ["los", "path"])
    print(f"  los_vs_astar：一律 A* ≈{old_rate} 次/秒；视线优先 ≈{new_rate} 次/秒；"
          f"共 {len(frames)} 帧、{switched}/{new_stats['total']} 只怪从 A* 切到视线、"
          f"最近贴到 {new_stats['closest']:.0f}px")
    if new_rate * 3 > old_rate:
        raise SystemExit(f"los_vs_astar 对照不成立（{old_rate} vs {new_rate} 次/秒），不出片")
    if new_stats["first_seen"] != 0:
        raise SystemExit(f"los_vs_astar 开局就有 {new_stats['first_seen']} 只怪看见角色，不出片")
    if switched < new_stats["total"]:
        raise SystemExit(f"los_vs_astar 只有 {switched}/{new_stats['total']} 只怪换了算法，不出片")
    if new_stats["closest"] > 24:
        raise SystemExit(f"los_vs_astar 怪没走到角色身边（最近 {new_stats['closest']:.0f}px），不出片")
    return frames, 0

# 每段 GIF 的播放帧率。GIF 的帧延迟单位是 10ms，所以只能用 25fps（40ms）、
# 20fps（50ms）这类整十毫秒帧率；60fps 逐帧录 → 按真实时间重采样，不做慢放。
SCENE_FPS = {"core_loop": 25.0, "readability": 25.0, "nav_detour": 25.0,
             "chase_basic": 25.0, "lock_targets": 25.0, "lead_contrast": 25.0,
             "hazard_bite": 25.0, "chase_moving": 25.0,
             "chain_lightning": 25.0, "element_swap": 25.0, "mirror_reflect": 25.0,
             "boss_phases": 25.0, "boss_fight": 20.0, "boss_battle": 20.0,
             "los_switch": 25.0, "lock_los": 25.0, "chase_pair": 20.0,
             "pillar_pair": 20.0, "lock_pair": 20.0, "los_pair": 20.0,
             "lead_contrast": 20.0, "specials": 20.0, "recompute_pair": 20.0,
             "grid_path": 25.0, "los_choice": 20.0,
             "grid_search": 25.0, "los_vs_astar": 20.0}
# 左右分屏的片段像素翻倍，调色板收窄一档压体积
SCENE_COLORS = {"lead_contrast": 40, "boss_battle": 32}

SCENES = {"core_loop": scene_core_loop, "readability": scene_readability,
          "nav_detour": scene_nav_detour, "chase_basic": scene_chase_basic,
          "lock_targets": scene_lock_targets, "lead_contrast": scene_lead_contrast,
          "hazard_bite": scene_hazard_bite, "chase_moving": scene_chase_moving,
          "chain_lightning": scene_chain_lightning,
          "element_swap": scene_element_swap, "mirror_reflect": scene_mirror_reflect,
          "boss_phases": scene_boss_phases, "boss_fight": scene_boss_fight,
          "boss_battle": scene_boss_battle, "los_switch": scene_los_switch,
          "lock_los": scene_lock_los, "chase_pair": scene_chase_pair,
          "pillar_pair": scene_pillar_pair, "lock_pair": scene_lock_pair,
          "los_pair": scene_los_pair, "specials": scene_specials,
          "recompute_pair": scene_recompute_pair, "grid_path": scene_grid_path,
          "los_choice": scene_los_choice, "grid_search": scene_grid_search,
          "los_vs_astar": scene_los_vs_astar}


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else "core_loop"
    if name not in SCENES:
        print(f"未知场景：{name}（可选：{', '.join(SCENES)}）")
        return 2
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    # --reencode：不重跑游戏，直接拿上次录好的 PNG 重新合成（调色板/帧率反复试的时候用）
    if "--reencode" in argv:
        frame_dir = DEMO_DIR / name
        frames = sorted(frame_dir.glob("f*.png"))
        if not frames:
            print(f"没有可复用的帧：{frame_dir}")
            return 2
    else:
        frames, _mark = SCENES[name]()
    gif_path = DEMO_DIR / f"{name}.gif"
    colors = 48
    for item in argv:
        if item.startswith("--colors="):
            colors = int(item.split("=", 1)[1])
    colors = SCENE_COLORS.get(name, colors)
    size = to_gif(frames, gif_path, fps=SCENE_FPS[name], colors=colors)
    megabytes = gif_path.stat().st_size / 1024 / 1024
    print(f"{name}: {len(frames)} 帧 → {gif_path.name} {size[0]}×{size[1]} "
          f"{megabytes:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
