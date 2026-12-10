"""随从与建筑（支撑「佣兵营地」事件房与召唤/建筑流派）。

策划案里召唤/建筑流派的核心是「部署单位替你打」，此前原型只是把子弹换个颜色。
本模块提供最小可用的随从实体：定时索敌、发射弹体、有生命值、可被敌人消耗。

范围限定：只做「跟随玩家的随从」这一种，够支撑佣兵营地与召唤流派的识别；
真正的炮台部署（放置型建筑）仍属后续内容，不要把它算作已完成。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

import pygame


# §9 友方召唤实体通用色：脚下投影与青绿外描边
FRIENDLY_SHADOW = (12, 16, 22, 120)
FRIENDLY_OUTLINE = (0x46, 0xE6, 0xD2)


@dataclass(slots=True)
class Follower:
    """一名随从：围绕玩家游走，按间隔向最近敌人开火。"""

    position: pygame.Vector2
    health: float = 24.0
    max_health: float = 24.0
    radius: int = 3
    attack_interval: float = 1.1
    attack_timer: float = 0.0
    range: float = 130.0
    damage: float = 6.0
    speed: float = 70.0
    expire_area: int = 0        # 到该区域首领战后失效；0 表示本局常驻
    hit_flash: float = 0.0
    # 变体：gunner 远程随从 / hound 影犬（扑击近战、优先低血目标）/
    #       bee 追火蜂（环绕飞行、针弹带元素）/ drone 采集无人机（环绕、不攻击，只负责吸金币）
    variant: str = "gunner"
    # 环绕半径与角度（bee / drone 绕玩家转，不是吊在侧面）
    orbit_radius: float = 26.0
    orbit_angle: float = 0.0
    orbit_speed: float = 1.6        # 弧度/秒
    # 自由游走：随从不再死跟着一个固定偏移点，而是自己在玩家周围找位置。
    # wander_angle/wander_timer 让它每隔一会儿换个落点，看起来像在「自己找地方」。
    wander_angle: float = 0.0
    wander_timer: float = 0.0
    wander_radius: float = 34.0
    # 动画相位：翅膀/推进器随它自己漂移，避免所有随从同步摆
    anim_time: float = 0.0
    # 无敌帧：死亡冷却后复活时短暂无敌，避免刚回来就被秒
    invuln_time: float = 0.0
    # 复活相关（由 GameApp 记录与结算）
    revive_timer: float = 0.0
    # 弹体元素（追火蜂继承玩家当前元素；空串表示无元素）
    element: str = ""

    def __post_init__(self) -> None:
        self.max_health = max(self.max_health, self.health)

    @property
    def alive(self) -> bool:
        return self.health > 0

    def update(self, dt: float, player_position: pygame.Vector2,
               enemies: list, room_bounds: pygame.Rect,
               ignore_lock: bool = False) -> list[tuple[pygame.Vector2, pygame.Vector2, float]]:
        """更新随从并把要发射的弹体交给调用方（位置、速度、伤害）。

        ignore_lock：§8.2 C17「失控蜂群」用。默认随从与玩家协同打「离玩家最近」的目标，
        失控时改打「离自己最近」的目标 —— 两者在敌人分散时确实会打不同的怪。
        """
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.invuln_time = max(0.0, self.invuln_time - dt)
        self.attack_timer = max(0.0, self.attack_timer - dt)
        if self.variant in ("bee", "drone"):
            # 环绕飞行：角度自转，位置直接贴着圆轨走（不追点，省得抖动）
            self.orbit_angle = (self.orbit_angle + self.orbit_speed * dt) % 6.2832
            desired = player_position + pygame.Vector2(self.orbit_radius, 0).rotate_rad(
                self.orbit_angle)
            offset = desired - self.position
            if offset.length_squared() > 0.25:
                step = offset.normalize() * min(self.speed * 2.2 * dt, offset.length())
                self.position += step
        else:
            # 自由游走：每隔 1.2–2.4 秒换一个落点（玩家周围的随机方位 + 随机半径），
            # 再朝落点飞过去 —— 以前是死贴着 (22, -14) 跟着走，像挂件。
            self.anim_time += dt
            self.wander_timer -= dt
            if self.wander_timer <= 0:
                self.wander_timer = 1.2 + (abs(math.sin(self.anim_time * 1.7)) * 1.2)
                self.wander_angle = (self.wander_angle
                                     + 1.9 + math.sin(self.anim_time * 0.9) * 1.2)
                self.wander_radius = 26.0 + (math.sin(self.anim_time * 2.3) * 0.5 + 0.5) * 26.0
            desired = player_position + pygame.Vector2(
                self.wander_radius, 0).rotate_rad(self.wander_angle)
            offset = desired - self.position
            if offset.length_squared() > 4:
                step = offset.normalize() * min(self.speed * dt * 1.6, offset.length())
                self.position += step
        self.position.x = max(room_bounds.left + self.radius,
                              min(room_bounds.right - self.radius, self.position.x))
        self.position.y = max(room_bounds.top + self.radius,
                              min(room_bounds.bottom - self.radius, self.position.y))

        shots: list[tuple[pygame.Vector2, pygame.Vector2, float]] = []
        if self.variant == "drone":
            # 采集无人机不输出伤害：它的作用是吸金币（由 app 用 magnet 半径实现）
            return shots
        if self.attack_timer > 0:
            return shots
        living = [enemy for enemy in enemies
                  if getattr(enemy, "health", 0) > 0
                  and enemy.position.distance_squared_to(self.position) <= self.range ** 2]
        if not living:
            return shots
        if self.variant == "hound":
            # 影犬：优先扑向「血最少」的敌人，直接贴脸咬（不发射弹体）
            target = min(living, key=lambda enemy: getattr(enemy, "health", 1e9))
            offset = target.position - self.position
            if offset.length_squared() > 1e-6:
                step = offset.normalize() * min(self.speed * 2.4 * dt, offset.length())
                self.position += step
            if self.position.distance_to(target.position) <= self.radius + getattr(target, "radius", 6) + 3:
                target.take_damage(self.damage)
                self.attack_timer = self.attack_interval
            return shots
        anchor = self.position if ignore_lock else player_position
        target = min(living, key=lambda enemy: enemy.position.distance_squared_to(anchor))
        if self.variant == "crow":
            # 破片乌鸦：不像随从那样吊在玩家侧面 —— 它自己扑到目标前方，
            # 切换目标时折返成锐角路线（直接朝当前目标直线加速，到位再打）。
            offset = target.position - self.position
            distance = offset.length()
            if distance > 68.0:
                step = offset.normalize() * min(self.speed * 2.0 * dt, distance - 60.0)
                self.position += step
                return shots
            if offset.length_squared() > 0:
                shots.append((self.position.copy(), offset.normalize() * 300.0, self.damage))
                self.attack_timer = self.attack_interval
            return shots
        direction = target.position - self.position
        if direction.length_squared() <= 0:
            return shots
        bullet_speed = 210.0 if self.variant == "bee" else 165.0
        shots.append((self.position.copy(), direction.normalize() * bullet_speed, self.damage))
        self.attack_timer = self.attack_interval
        return shots

    def take_damage(self, amount: float) -> None:
        if self.invuln_time > 0:
            return
        self.health = max(0.0, self.health - amount)
        self.hit_flash = 0.12

    def draw(self, surface: pygame.Surface,
             sprite: pygame.Surface | None = None) -> None:
        # §9：友方实体统一「脚下暗色椭圆投影 + 青绿外描边」，和敌人（红橙/金）区分
        center = (round(self.position.x), round(self.position.y))
        shadow = pygame.Rect(0, 0, self.radius * 3, max(3, self.radius * 2))
        shadow.center = (center[0], center[1] + self.radius + 1)
        pygame.draw.ellipse(surface, FRIENDLY_SHADOW, shadow)
        if sprite is not None:
            # 有贴图就用贴图（assets/sprites/summon_*.png）；受击时整体提亮
            target = sprite.get_rect(center=(center[0], center[1] - 1))
            if self.hit_flash > 0:
                tint = sprite.copy()
                tint.fill((120, 40, 40, 0), special_flags=pygame.BLEND_RGBA_ADD)
                surface.blit(tint, target)
            else:
                surface.blit(sprite, target)
        else:
            color = (255, 236, 200) if self.hit_flash > 0 else (196, 232, 255)
            pygame.draw.rect(surface, FRIENDLY_OUTLINE,
                             (center[0] - self.radius - 1, center[1] - self.radius - 1,
                              self.radius * 2 + 2, self.radius * 2 + 2))
            pygame.draw.rect(surface, color, (center[0] - self.radius, center[1] - self.radius,
                                             self.radius * 2, self.radius * 2))
        # 生命条
        ratio = 0.0 if self.max_health <= 0 else self.health / self.max_health
        pygame.draw.rect(surface, (60, 40, 50), (center[0] - 5, center[1] - 8, 10, 2))
        pygame.draw.rect(surface, (150, 226, 150),
                         (center[0] - 5, center[1] - 8, int(10 * ratio), 2))

@dataclass(slots=True)
class Turret:
    """放置型建筑：停在原地，按间隔向范围内最近的敌人开火，有耐久。"""

    position: pygame.Vector2
    health: float = 40.0
    max_health: float = 40.0
    radius: int = 4
    attack_interval: float = 0.9
    attack_timer: float = 0.0
    range: float = 140.0
    damage: float = 7.0
    life: float = 25.0          # 存在时间，到时自动消失
    hit_flash: float = 0.0
    # 炮口朝向（开火时更新，用来画可旋转的炮管）与后坐/枪口焰计时
    aim: pygame.Vector2 = field(default_factory=lambda: pygame.Vector2(0, -1))
    flash: float = 0.0
    recoil: float = 0.0
    # 变体：turret 普通炮台 / rune 符文塔（减速符圈）/ repair 维修站（给玩家护盾）
    variant: str = "turret"
    # 弹速：炮台弹要够快才打得到移动中的怪（玩家反馈「炮台根本打不到怪」）
    bullet_speed: float = 430.0
    # 双生塔基：两门炮口交替开火，这一发从左边还是右边出膛
    twin_side: int = 0

    def __post_init__(self) -> None:
        self.max_health = max(self.max_health, self.health)

    @property
    def alive(self) -> bool:
        return self.health > 0 and self.life > 0

    def update(self, dt: float, enemies: list) -> list[tuple[pygame.Vector2, pygame.Vector2, float]]:
        self.life -= dt
        self.hit_flash = max(0.0, self.hit_flash - dt)
        self.flash = max(0.0, self.flash - dt)
        self.recoil = max(0.0, self.recoil - dt * 6.0)
        self.attack_timer = max(0.0, self.attack_timer - dt)
        shots: list[tuple[pygame.Vector2, pygame.Vector2, float]] = []
        if self.attack_timer > 0 or not self.alive:
            return shots
        living = [enemy for enemy in enemies
                  if getattr(enemy, "health", 0) > 0
                  and enemy.position.distance_squared_to(self.position) <= self.range ** 2]
        if not living:
            return shots
        target = min(living, key=lambda enemy: enemy.position.distance_squared_to(self.position))
        direction = target.position - self.position
        if direction.length_squared() <= 0:
            return shots
        self.aim = direction.normalize()
        self.flash = 0.07
        self.recoil = 1.0
        if self.variant == "rune":
            # 符文塔：不打伤害，在目标脚下生成减速符圈（由 app 用 slow 场实现）
            target.slow_time = max(getattr(target, "slow_time", 0.0), 1.2)
            current_slow = getattr(target, "slow_factor", 1.0)
            if current_slow <= 0:
                current_slow = 1.0
            target.slow_factor = min(current_slow, 0.55)
            self.attack_timer = self.attack_interval
            return shots
        # 预判提前量：按子弹飞行时间内目标的位移修正瞄准点。
        # 原来直接朝「当前位置」打 150 速的子弹，飞到 200px 外要 1.3 秒，
        # 敌人早走出十几像素 —— 玩家反馈「炮台根本打不到怪」就是这个。
        flight = self.position.distance_to(target.position) / max(1.0, self.bullet_speed)
        moving = getattr(target, "facing", None)
        speed = float(getattr(target, "speed", 0.0))
        aim_point = pygame.Vector2(target.position)
        if moving is not None and speed > 0 and moving.length_squared() > 0:
            aim_point += moving.normalize() * speed * flight
        lead = aim_point - self.position
        if lead.length_squared() <= 0:
            lead = direction
        speed = self.bullet_speed * (0.85 if self.variant == "cannon" else 1.0)
        origin = self.position.copy()
        velocity = lead.normalize() * speed
        if self.variant == "twin":
            # 双生塔基：两门炮口交替开火 —— 这一发从左边出，下一发从右边出，
            # 弹道各自偏 6°，看得出是「两门」而不是一门连射。
            self.twin_side = 1 - self.twin_side
            side = -1.0 if self.twin_side else 1.0
            origin += self.aim.rotate(90.0 * side) * 3.0
            velocity = velocity.rotate(-6.0 * side)
        shots.append((origin, velocity, self.damage))
        self.attack_timer = self.attack_interval
        return shots

    def take_damage(self, amount: float) -> None:
        self.health = max(0.0, self.health - amount)
        self.hit_flash = 0.12

    def draw(self, surface: pygame.Surface,
             sprite: pygame.Surface | None = None) -> None:
        center = (round(self.position.x), round(self.position.y))
        shadow = pygame.Rect(0, 0, self.radius * 3, max(2, self.radius - 1))
        shadow.center = (center[0], center[1] + self.radius + 4)
        pygame.draw.ellipse(surface, (12, 16, 22, 90), shadow)
        if self.variant == "turret":
            # 可旋转炮管（先画，让底座压住根部）
            aim = self.aim if self.aim.length_squared() else pygame.Vector2(0, -1)
            aim = aim.normalize()
            barrel = 12 + (2 if self.hit_flash > 0 else 0)
            # 炮管从机体外缘伸出（不再从中心起画，避免盖住三脚架）
            base = pygame.Vector2(center) + aim * 4 - aim * self.recoil * 2
            tip = base + aim * barrel
            # 深色描边 + 亮金属，保证炮管在深色地板上也读得出
            pygame.draw.line(surface, (0x10, 0x15, 0x22), (round(base.x), round(base.y)),
                             (round(tip.x), round(tip.y)), 4)
            pygame.draw.line(surface, (0x8A, 0x98, 0xAA), (round(base.x), round(base.y)),
                             (round(tip.x), round(tip.y)), 2)
            pygame.draw.line(surface, (0xD8, 0xE4, 0xF0), (round(base.x), round(base.y)),
                             (round(base.x + aim.x * barrel * 0.5),
                              round(base.y + aim.y * barrel * 0.5)), 1)
            pygame.draw.rect(surface, (0x6E, 0xE2, 0xC8),
                             pygame.Rect(round(tip.x) - 1, round(tip.y) - 1, 2, 2))
            if self.flash > 0:
                muzzle = tip + aim * 2
                pygame.draw.circle(surface, (0xFF, 0xE8, 0x9C),
                                   (round(muzzle.x), round(muzzle.y)), 3)
                pygame.draw.circle(surface, (0xFF, 0xFF, 0xFF),
                                   (round(muzzle.x), round(muzzle.y)), 1)
        elif self.flash > 0:
            # 符文塔 / 维修站不发射弹体，用一圈放能环代替炮管（触发瞬间才出现）
            radius = 8 + int(8 * self.recoil)
            color = (0xB5, 0x8C, 0xFF) if self.variant == "rune" else (0x8A, 0xE0, 0xC0)
            pygame.draw.circle(surface, color, center, radius, 1)
        if sprite is not None:
            target = sprite.get_rect(center=center)
            if self.hit_flash > 0:
                tint = sprite.copy()
                tint.fill((120, 40, 40, 0), special_flags=pygame.BLEND_RGBA_ADD)
                surface.blit(tint, target)
            else:
                surface.blit(sprite, target)
        else:
            color = (255, 226, 190) if self.hit_flash > 0 else (186, 214, 160)
            pygame.draw.rect(surface, FRIENDLY_OUTLINE,
                             (center[0] - self.radius - 1, center[1] - self.radius - 1,
                              self.radius * 2 + 2, self.radius * 2 + 2), 1)
            pygame.draw.rect(surface, color, (center[0] - self.radius, center[1] - self.radius,
                                             self.radius * 2, self.radius * 2))
        ratio = 0.0 if self.max_health <= 0 else self.health / self.max_health
        bar_y = center[1] - 13
        pygame.draw.rect(surface, (30, 22, 26), (center[0] - 6, bar_y, 12, 2))
        pygame.draw.rect(surface, (150, 226, 150), (center[0] - 6, bar_y,
                                                    max(1, int(12 * ratio)), 2))


@dataclass(slots=True)
class Mine:
    """爬行地雷：沿地面追向最近敌人，触敌前先亮警告，再爆炸。

    设计口径（美术清单 §9 / 数值提案 §9）：警告时长固定 0.35 秒，
    **不受玩家移速或召唤攻速影响** —— 玩家必须能看懂「它要炸了」。
    """

    position: pygame.Vector2
    damage: float = 26.0
    radius: int = 5
    speed: float = 62.0
    blast_radius: float = 30.0
    trigger_distance: float = 15.0     # 敌人贴到这个距离就点火
    warn_time: float = 0.35
    life: float = 16.0                 # 追不到人也会自己消失，不无限积压
    warn: float = 0.0                  # >0 表示正在警告
    age: float = 0.0
    lit: bool = False                  # 已点火（警告中）

    @property
    def alive(self) -> bool:
        return self.life > 0 and not self.lit

    def update(self, dt: float, enemies: list, room_bounds: pygame.Rect) -> bool:
        """推进一帧；返回 True 表示本帧要爆炸（由调用方结算范围伤害）。"""
        self.life -= dt
        self.age += dt
        self.position.x = max(room_bounds.left + self.radius,
                              min(room_bounds.right - self.radius, self.position.x))
        self.position.y = max(room_bounds.top + self.radius,
                              min(room_bounds.bottom - self.radius, self.position.y))
        if self.lit:
            self.warn -= dt
            if self.warn <= 0:
                return True
            return False
        living = [enemy for enemy in enemies
                  if getattr(enemy, "health", 0) > 0]
        if not living:
            return False
        target = min(living, key=lambda enemy: enemy.position.distance_squared_to(self.position))
        distance = target.position.distance_to(self.position)
        if distance <= self.trigger_distance + getattr(target, "radius", 6):
            self.lit = True
            self.warn = self.warn_time
            return False
        if distance > 1e-6:
            step = (target.position - self.position).normalize() * min(
                self.speed * dt, distance)
            self.position += step
        return False

    def draw(self, surface: pygame.Surface,
             sprite: pygame.Surface | None = None) -> None:
        """贴图 + 警告态：点火后机身压低、传感器缩成十字并画出爆炸半径。"""
        center = (round(self.position.x), round(self.position.y))
        shadow = pygame.Rect(0, 0, self.radius * 3, max(2, self.radius))
        shadow.center = (center[0], center[1] + self.radius + 3)
        pygame.draw.ellipse(surface, FRIENDLY_SHADOW, shadow)
        if self.lit:
            # 警告：整圈爆炸范围 + 中心十字（读作「马上炸这里」）
            pygame.draw.circle(surface, (0xFF, 0x6A, 0x4A), center,
                               round(self.blast_radius), 1)
            pygame.draw.line(surface, (0xFF, 0xD2, 0x57),
                             (center[0] - 5, center[1]), (center[0] + 5, center[1]), 1)
            pygame.draw.line(surface, (0xFF, 0xD2, 0x57),
                             (center[0], center[1] - 5), (center[0], center[1] + 5), 1)
        if sprite is not None:
            target = sprite.get_rect(center=center)
            if self.lit:
                tint = sprite.copy()
                tint.fill((120, 60, 20, 0), special_flags=pygame.BLEND_RGBA_ADD)
                surface.blit(tint, target)
            else:
                surface.blit(sprite, target)
            return
        color = (0xFF, 0xD2, 0x57) if self.lit else (0xE0, 0x7A, 0x5A)
        pygame.draw.circle(surface, FRIENDLY_OUTLINE, center, self.radius + 1, 1)
        pygame.draw.circle(surface, color, center, self.radius)
