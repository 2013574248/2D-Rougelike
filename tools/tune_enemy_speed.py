"""把怪物速度统一调到「大部分与玩家持平（90），快怪更快，慢怪只留给重型/阵地」。

§7 扩充名录之后，敌种速度的唯一来源是 app.py 里的 ENEMY_PROFILE 表
（每行：(基础生命, 生命成长, 半径, 速度, 刷怪权重, 区域下限)）。
本脚本只改第 4 个字段，其余不动，并在写回前做括号平衡与语法自检。
"""
from __future__ import annotations

import io
import re

P = "src/riftcore/app.py"
REF = 90.0

# 倍率表：1.0 = 与玩家持平；>1.0 = 快于玩家；<1.0 = 重型/阵地/支援型偏慢
RATIOS: dict[str, float] = {
    # ---- 快于玩家：骚扰、突进、自爆 ----
    "batswarm": 1.40,
    "sparker": 1.30,
    "parasite": 1.30,
    "bomber": 1.20,
    "mantis": 1.20,
    "drone": 1.15,
    "spider": 1.15,
    "charger": 1.10,
    "leaper": 1.10,
    "lantern": 1.00,
    # ---- 与玩家持平：绝大多数普通怪 ----
    "swarm": 1.00,
    "brute": 1.00,
    "ranged": 1.00,
    "spawner": 1.00,
    "leech": 1.00,
    "mirror": 1.00,
    "shielder": 1.00,
    "tripler": 1.00,
    "burrower": 1.00,
    "shade": 1.00,
    "banner": 1.00,
    "healer": 1.00,
    "pyromancer": 1.00,
    # ---- 略慢：要打出「追不上但很硬 / 站位型」的定位 ----
    "knight": 1.00,
    "drill": 1.00,
    "weaver": 1.00,
    "nun": 1.00,
    "summoner": 0.85,
    "hedgehog": 0.80,
    "beetle": 0.80,
    "warden": 0.80,
    "bulwark": 0.75,
    "artillery": 0.75,
    "snail": 0.60,
    # ---- 完全不动：断电哨机是固定炮台 ----
    "sentry": 0.00,
}

PATTERN = re.compile(
    r'(?P<head>^    "(?P<kind>[a-z]+)":\s*\(\s*[\d.]+, *[\d.]+, *\d+, *)(?P<v>[\d.]+)(?P<tail>,)',
    re.MULTILINE,
)


def rewrite(match: re.Match[str]) -> str:
    kind = match.group("kind")
    ratio = RATIOS.get(kind)
    if ratio is None:
        return match.group(0)
    speed = round(REF * ratio, 1)
    return f"{match.group('head')}{speed}{match.group('tail')}"


def main() -> None:
    source = io.open(P, encoding="utf-8").read()
    before_parens = (source.count("("), source.count(")"))
    updated, changes = PATTERN.subn(rewrite, source)
    after_parens = (updated.count("("), updated.count(")"))
    assert before_parens == after_parens, f"括号数变了！{before_parens} → {after_parens}"
    compile(updated, P, "exec")
    io.open(P, "w", encoding="utf-8", newline="\n").write(updated)
    matched = {m.group("kind") for m in PATTERN.finditer(updated)}
    unknown = sorted(set(RATIOS) - matched)
    if unknown:
        print(f"注意：以下敌种在 ENEMY_PROFILE 里没找到对应行：{unknown}")
    print(f"替换 {changes} 处，括号数保持 {after_parens}，语法通过")


if __name__ == "__main__":
    main()
