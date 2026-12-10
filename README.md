# 裂界炉心 · Riftcore

俯视角自动攻击 Roguelike。Python 3.13 + pygame 2.6.1，480×270 像素画布，60Hz 固定步长，
打包成免安装 Windows exe。

不用搓招：攻击全自动触发，玩家只做走位、选构筑、读预警。一局约 10 分钟，由七类房间随机串起来，
打光开门、结算再进下一间，最后打三阶段首领。

![战斗](docs/images/battle.png)
![首领](docs/images/boss.png)

> 截图由 `tools/make_readme_shots.py` 跑真实主循环生成，不是手画的。

---

## 内容量

| 项 | 数量 | 数据文件 |
| --- | --- | --- |
| 武器（近战 / 远程 / 法术） | 33 | `data/weapons.json` |
| 道具 | 234（147 在池里 + 87 已退役保留） | `data/items.json` |
| 敌人种类 | 36 | `data/enemies.json` |
| 区域主题 | 3 | `src/riftcore/app.py` 的主题表 |
| 神装（自动组装的终极装备） | 3：万刃巡天 / 天象元素仪 / 苍穹裁决 | `src/riftcore/special_art.py` |
| 最终首领 | 1 个，三阶段（66% / 33% 换阶段） | `src/riftcore/app.py` |

武器只分近战、远程、法术三类；四个武器槽主标签完全相同时激活对应专精。召唤、炮台、建筑、宠物
由道具生成，不占武器槽。

## 操作

| 键 | 作用 |
| --- | --- |
| WASD / 方向键 | 移动 |
| SPACE | 闪避 |
| Tab | 切换武器槽 |
| F2 / F3 | 循环当前槽流派 / 切换元素 |
| E | 房间清空后进下一间（站在传送门上） |
| F1 / F4 | 暂停 / 伤害统计面板 |
| ESC | 退出 |

## 快速开始

**方式一：免安装（推荐给玩家）**

双击 `启动游戏.bat`，或直接双击 `dist/裂界炉心/裂界炉心.exe`。不需要装 Python。
（`dist/` 不在仓库里，用下面「打包成 exe」一条命令生成。）

**方式二：源码运行**

```powershell
python -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
python main.py
```

要求 Python ≥ 3.13、pygame 2.6.1。`启动游戏.bat` 在没有 `dist/` 时会自动回退到源码 / 本地虚拟环境。

> **关于美术资源**：仓库里只跟踪 `assets.zip`（近 4000 个小文件直接上传 GitHub 会被文件数拖死）。
> 首次取资源时会自动解到 `assets/`（`src/riftcore/paths.py` 的 `ensure_assets`），不需要手动操作；
> 改了美术之后用 `python tools/pack_assets.py` 重新打包。

## 打包成 exe

```powershell
# 打包 + 打包后自检（自检会真的开一局打 300 帧并截图）
python tools/build_exe.py --verify
```

产物是 `dist/裂界炉心/` 整个目录（约 36 MB）：

```
dist/裂界炉心/
  裂界炉心.exe        ← 双击即玩
  _internal/          ← 运行时与资源，别删
  saves/              ← 存档与局外档案，首次运行自动创建
```

用 PyInstaller 的 **onedir** 而不是 onefile：资源 20MB+，onefile 每次启动都要解压到临时目录，
会慢好几秒；onedir 直接读 exe 旁边的 `_internal`，秒开，也方便玩家换贴图。

自检（无显示器、无声卡也能跑，退出码 0 = 通过）：

```powershell
.\dist\裂界炉心\裂界炉心.exe --selftest
```

自检会检查资源根目录、贴图 / 数据 / 音频是否齐全、中文字体来源，跑 120 帧开始界面，然后真的开一局
打 300 帧并写 `selftest_report.txt` / `selftest_battle.png`。

## 测试

27 个测试文件、614 条 plain-assert 用例，全部无窗口，退出码即结论：

```powershell
$env:PYTHONIOENCODING = "utf-8"
python tests/test_rules.py          # 规则回归
python tests/test_route.py          # 路线状态机：1000 条种子校验硬性规则
python tests/test_nav.py            # A* 网格寻路：绕行、贴角、膨胀、重算预算
python tests/test_shop.py           # 商店：6 格混合货架、刷新涨价、卖回收
python tests/test_profile_save.py   # 局外成长 + 存档（版本、校验和、原子写入）
python tests/render_smoke.py        # 渲染冒烟 + 像素校验，产物在 .render_check/
python tests/simulate_room.py --seconds 120 --flow melee   # 整局模拟，也可换 spell / summon
```

其余 `tests/test_*.py` 同理逐个跑，全部 exit 0 才算绿。这些检查能证明「规则正确、不崩溃、
计数有界、该画的层画出来了、中文不是方块」，但代替不了人工试玩与手感验收。

## 目录结构

```
main.py                    程序入口（--selftest 走自检分支）
run_game.pyw               Windows 无控制台启动器
启动游戏.bat               给玩家的双击入口（优先 dist，其次源码）
src/riftcore/
  app.py                   固定步长主循环、输入、战斗、HUD 与绘制（顶部集中放数值调参表）
  nav.py                   网格 A* 寻路（8px 一格、8 邻接、禁止贴角斜穿、路径拉直）
  route.py                 一局的路线与房间类型状态机
  shop.py                  商店规则（与界面解耦）
  profile.py               局外永久成长（60 点池、里程碑、免费重置）
  save.py                  存档（版本字段、校验和、原子写入与备份）
  events.py / followers.py / curses.py / special_art.py / element_terrain.py …
                           事件房、随从、诅咒、神装与场地元素
data/                      weapons / items / enemies / 图标映射（JSON，改数据不用改代码）
assets.zip                 美术与音频（近 4000 个文件，打成一个包）；解出后是 assets/
                            sprites / tiles / audio / fonts，全部由 tools/ 下的脚本生成
tests/                     无窗口回归、整局模拟、渲染像素校验
tools/
  build_exe.py             打包 + 自检
  demo_capture.py          逐帧录制游戏片段（GIF / WebP），供讲解与路演用
  make_pitch_deck.py       生成路演 PPT 的长版 / 短版
  make_readme_shots.py     生成本文件顶部的两张截图
  measure_nav.py           A\* 实测：单次耗时、A* 比 Dijkstra 少扩多少格
  pack_assets.py           把 assets/ 重新打成 assets.zip（改完美术后跑）
  make_*.py                美术资产生成脚本（角色、敌人、贴图、图标…）
  check_delivery.py        交付检查：文档里说过的东西是否真的存在
docs/                      策划案、数值总览、美术清单、工程与环境说明
```

## 技术要点

- **固定步长**：逻辑固定 60Hz（`1/60` 累加器），渲染与逻辑解耦，掉帧不影响判定。
- **像素对齐**：逻辑分辨率恒为 480×270，窗口按**整数倍**缩放并居中，不做小数倍拉伸。
- **A\* 寻路**：8px 一格（55×28），8 邻接、直走 1 / 斜走 √2、禁止贴角斜穿；障碍按
  「敌人半径 + 8px 余量」膨胀，所以怪不会贴着柱子磨；视线直通时直接走直线，只在被挡时才进
  A\*；每帧最多重算 2 条、同一条至少隔 0.40s 才重算，路径再做一次视线拉直。
- **存档**：带版本字段与校验和，写入走临时文件 + 原子替换，并保留上一份备份。
- **数据驱动**：武器、道具、敌人、房间规则都在 JSON 或独立模块里，`app.py` 只做表现与调度。
- **中文字体**：`pygame.font.Font(None, n)` 的默认字体不含汉字，程序依次找 `assets/fonts/`、
  系统常见中文字体，并用「两个不同汉字的渲染结果是否相同」校验字形真的存在。

## 文档

| 文件 | 内容 |
| --- | --- |
| `docs/裂界炉心_交接入口.md` | 交接总入口（建议先读这份） |
| `docs/裂界炉心_完整游戏策划案.md` | 完整设计案（规则、房间、首领、数值原则） |
| `docs/裂界炉心_数值与曲线总览.md` | 全部曲线与数值总览 |
| `docs/裂界炉心_数值平衡改进提案.md` | 数值问题的逐条诊断与提案 |
| `docs/裂界炉心_逐项美术资产清单.md` | 每个美术资产的规格与验收标准 |
| `docs/裂界炉心_Python工程实现与环境.md` | 环境、模块划分、实现细节 |
| `docs/裂界炉心_工程实施路线图.md` | 分阶段实施路线 |
| `docs/裂界炉心_开工顺序与测试迭代.md` | 开工顺序与测试迭代方式 |
| `docs/裂界炉心_敌人贴图对照表.md` | 敌人贴图与种类对照 |
| `docs/演讲发言稿_三分钟版.md` | 三分钟路演的逐页发言稿（含时间轴与删减顺序） |
| `docs/A星算法答疑手册.md` | A\* 寻路的实现细节、性能实测与现场答疑口径 |
| `docs/pitch_outline.md` / `docs/pitch_storyboard.md` | 路演材料的大纲与分镜 |

## 约定

- **美术全部由脚本生成**（`tools/make_*.py`：像素图、贴图、图标、动画帧），仓库里没有手画的
  像素；要改美术就改脚本再重跑，保证可复现。
- **不写假实现**：界面上的按钮、设置项、房间都必须真能点到、真能跑；`tools/check_delivery.py`
  会按文档逐条核对「说过的东西是否真的存在」。
- 路演用的 GIF / PPT 体积很大，不进仓库，用 `tools/demo_capture.py`、`tools/make_pitch_short.py`
  重新生成到 `demo/`（该目录已被 `.gitignore` 忽略）。
- 美术资源以 `assets.zip` 形式跟踪，`assets/` 解压即用（`.gitignore` 忽略它）；
  这样仓库只有一百来个文件，克隆和上传都不会被几千个小文件拖慢。

## 许可

仓库暂未选择开源许可证。**上传前请先确认**：代码、`assets/` 下的美术与音频、`docs/` 下的文档
各自的授权方式。`assets/audio/` 里已附音效来源说明（`assets/audio/LICENSE.md`）。
如果打算公开，通常做法是代码用 MIT / Apache-2.0，美术与音频另附 CC BY 4.0 之类的声明。
